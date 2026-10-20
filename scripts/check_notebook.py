#!/usr/bin/env python3
"""Execute the demo with HTTP blocked; optionally save verified offline outputs."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import nbformat
from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "notebooks/pii_joe_demo.ipynb"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Save the verified offline outputs")
    args = parser.parse_args()
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    nbformat.validate(notebook)
    guard = nbformat.v4.new_code_cell("""import httpx
async def _deny_async_http(*args, **kwargs):
    raise AssertionError("HTTP is disabled during notebook verification")
def _deny_http(*args, **kwargs):
    raise AssertionError("HTTP is disabled during notebook verification")
httpx.AsyncClient.send = _deny_async_http
httpx.Client.send = _deny_http
""")
    final = nbformat.v4.new_code_cell("""assert detector.backend.calls == 1
before = detector.backend.calls
for value in (0.0, 1.0, 0.5):
    slider.children[0].value = value
for threshold in (0.0, 0.5, 0.95, 1.0):
    for mode in ("placeholder", "mask"):
        redact(detection, threshold=threshold, mode=mode)
assert detector.backend.calls == before
assert restored_reply == "I will contact mira@example.test."
assert restore(redaction.text, redaction) == text
assert redact(detection, threshold=0.95).text == text
assert "mira@example.test" not in redaction.text
print("Notebook verification passed: detect/redact/restore and zero-call threshold changes")
""")
    notebook.cells.insert(0, guard)
    notebook.cells.append(final)
    with tempfile.TemporaryDirectory(prefix="pii-joe-kernel-") as temporary:
        kernel = Path(temporary) / "pii-joe-check"
        kernel.mkdir()
        (kernel / "kernel.json").write_text(
            json.dumps(
                {
                    "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
                    "display_name": "PII-Joe verification",
                    "language": "python",
                }
            )
        )
        manager = KernelManager(
            kernel_name="pii-joe-check",
            kernel_spec_manager=KernelSpecManager(kernel_dirs=[temporary]),
        )
        try:
            NotebookClient(
                notebook,
                km=manager,
                timeout=60,
                store_widget_state=True,
                resources={"metadata": {"path": str(ROOT / "notebooks")}},
            ).execute()
        finally:
            if manager.has_kernel:
                manager.shutdown_kernel(now=True)
    notebook.cells = notebook.cells[1:-1]
    execution_count = 0
    for cell in notebook.cells:
        if cell.cell_type == "code":
            execution_count += 1
            cell.execution_count = execution_count
            for output in cell.get("outputs", []):
                if output.get("output_type") == "error":
                    raise RuntimeError("Notebook execution produced an error")
    if args.write:
        nbformat.write(notebook, NOTEBOOK)
    print(f"Verified {execution_count} beginner code cells with HTTP blocked")


if __name__ == "__main__":
    main()
