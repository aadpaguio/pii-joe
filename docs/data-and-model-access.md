# Data and model access register

Checked October 20, 2026. The initial bootstrap performed no credential discovery or downloads. Subsequently, the user provided a Git-ignored `.env`; only credential variable names/availability were inspected, and OpenRouter was probed with authored text. No weights or datasets were downloaded. “Not checked” is not evidence of missing access. Never record credential values here.

| Resource | Access | Terms / hosted use | Next action |
| --- | --- | --- | --- |
| Authored synthetic probes | Local authored fixtures | Authored for this repository; no third-party dataset text | Validate spans; use development probes first; reserve hard cases |
| Jev / direct TypeSafe | Not checked | Not reviewed | Confirm configured credentials/endpoint without exposing secrets; inspect official SDK |
| OpenRouter | Key available in ignored `.env`; three Jev requests succeeded | Authored synthetic text only; terms for third-party dataset upload remain unreviewed | Decision transport verified separately; see backend-probes.md |
| Clairic / Cloudflare | Replacement token available; account listing and three Clairic inference requests succeeded | Not reviewed | Initial authored probe complete; billing dashboard and external dataset upload terms remain unverified |
| d1 | Not checked | Not reviewed | Verify only after primary path |
| BU SCC | Not checked | GPU availability unknown | Confirm allocation/hardware before selecting weights |
| Privacy Filter | Not downloaded | Model card lists Apache-2.0; no local license snapshot captured | Pin revision and capture license before baseline installation |
| PII-Masking-300k | Not downloaded | Plan records academic/non-commercial restrictions; hosted processing and redistribution unresolved | Review [license](https://huggingface.co/datasets/ai4privacy/pii-masking-300k/blob/main/LICENSE.md) before download/use |
| TAB, SPY, Gretel | Not downloaded | Not reviewed | Record revisions, licenses, hosted permissions and mappings before use |

The proposal PDF is retained privately as project planning material. No repository-wide license has been selected; model/dataset terms do not license this project's code.
