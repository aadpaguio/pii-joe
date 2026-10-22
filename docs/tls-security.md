# TLS certificate incident: repo assessment

Checked October 22, 2026 against the [Python security notice](https://discuss.python.org/t/information-for-python-users-regarding-emudhra-emsign-ca-certificate-security-incident/109576), including post 6 about `ensurepip`, and the [uv 0.13.4 release](https://github.com/astral-sh/uv/releases/tag/0.13.4).

A compromised certificate authority can let an attacker impersonate an HTTPS
server if they can intercept the connection. HTTPS being enabled is not enough:
the client must stop trusting the affected authority. This can affect both API
calls and package downloads. The notice alone is not evidence that this repo,
its downloaded packages, or its API keys were compromised.

## What was found

| Component | Local finding before changes | Meaning |
|---|---|---|
| Locked and installed `certifi` | `2026.10.19` | Already at the recommended fixed version |
| Application CA bundle | Affected `emSign ECC Root CA - G3` absent | HTTPX's normal certifi bundle has the removal |
| Local Homebrew `uv` | `0.6.16` | Older than fixed `0.13.4`; needs a machine-level update |
| CI `uv` pin | `0.6.17` | Older than fixed `0.13.4`; updated in this change |
| Current `.venv` | No `pip` or `sigstore` installed | Nothing to update for those packages in this environment |
| Python `ensurepip` | Bundles `pip 25.0.1` | Creating a environment with pip installed can reintroduce old pip |
| Standard-library default CA bundle | Affected root present | Machine-level certificate update still needed |

Both provider adapters use HTTPX with certificate verification enabled. No
`verify=False` setting was found in the repository. HTTPX normally uses certifi;
its documented `SSL_CERT_FILE` / `SSL_CERT_DIR` overrides can select another
bundle. Neither override was set in the process or the project's `.env`.
This does not audit other environments, the macOS Keychain, browsers, or every
TLS client on the machine. No container definition was found in this repo.

## Repo safeguards added

- CI uses `uv 0.13.4`.
- `pyproject.toml` requires `uv>=0.13.4` for project commands. The old local uv
  was checked offline and correctly refused to sync this project.
- The `openrouter`, `clairic`, and `notebook` extras require
  `certifi>=2026.10.19`. This protects installations made without this lockfile,
  too. The dependency-free core still has no runtime dependencies.
- The lockfile was regenerated with patched uv. Existing third-party package
  versions and artifact hashes were preserved. Its larger diff comes from the
  newer uv lockfile format.

Validation used a repo-local uv binary in ignored `results/security-tools/`.
It was downloaded through the already-patched certifi bundle and checked against
its SHA-256 digest before execution. This did not update Homebrew's uv or the
system CA bundle.

## What you still need to do on this Mac

1. Install applicable macOS and system CA certificate updates. Check the actual
   default bundle afterward: `/private/etc/ssl/cert.pem` was the file selected
   by this Python. An OS update is not proof that every separate CA bundle was
   updated. Do not switch this repo to the system store as a workaround while
   that bundle still contains the affected root.
2. Update the Homebrew-installed uv, then sync the project:

   ```sh
   brew update
   brew upgrade uv
   uv --version
   uv sync --locked --all-extras
   ```

   The reported uv version must be at least `0.13.4`. Use a patched download
   path or independently verified release hash when bootstrapping; do not use
   an affected uv to fetch its own replacement.
3. Restart running notebooks and long-lived Python processes after certificate
   updates. An existing TLS context can retain the old roots in memory.

The Python notice also recommends `pip>=26.2.2` and `sigstore>=4.5.1` wherever
those tools are used. They are not installed in this project's current `.venv`.
Other environments on the machine need their own checks.

## The `ensurepip` trap in post 6

Updating pip inside one environment does not replace the pip wheel shipped in
Python's `ensurepip`. This Python is pinned to 3.12.10 and bundles pip 25.0.1.
A later `python -m venv` can therefore create another environment with old pip.
The normal uv setup here does not need pip; do not add it just for this fix.

If you do create a environment with pip installed, update its pip before installing
anything else. The Python notice gives this command that verifies the downloaded pip wheel by its SHA-256 hash:

```sh
python -m pip install "pip @ https://files.pythonhosted.org/packages/3f/06/3e4420302363fbb71be3c7f35ce042f54bfca330e3e66b3a2e3c4cca579f/pip-26.2.2-py3-none-any.whl#sha256=fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70"
```

Run it with that new environment's Python. The expected hash must come from a
trusted copy of the notice. Afterward, update that environment's certifi if it
uses it. Updating only external certifi or only the OS store does not repair
old pip's separate bundled trust store. A future Python upgrade should also
check the bundled ensurepip version; changing the language version alone is
not the certificate fix.

## Checking the bundles without contacting a server

From an environment that has the provider extras installed:

```python
import ssl
import certifi

for label, context in (
    ("application certifi", ssl.create_default_context(cafile=certifi.where())),
    ("stdlib default", ssl.create_default_context()),
):
    present = any(
        "emSign ECC Root CA - G3" in str(cert["subject"])
        for cert in context.get_ca_certs()
    )
    print(label, "affected root present:", present)
```

This checks this specific root in those two bundles. It is not a full security
audit or a check of every trust store on the machine. Keep TLS verification
enabled; do not work around certificate errors with `verify=False`, insecure
host flags, or an unreviewed replacement CA file.
