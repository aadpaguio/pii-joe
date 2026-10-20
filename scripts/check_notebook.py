#!/usr/bin/env python3
"""Execute the demo with HTTP blocked; optionally save verified offline outputs."""

import argparse
import base64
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
    final = nbformat.v4.new_code_cell("""assert RUN_LIVE is False
before = (scripted.calls, replay.calls)
for value in (0.0, 1.0, 0.5):
    slider.value = value
for value in ("mask", "placeholder"):
    mode_picker.value = value
assert before == (scripted.calls, replay.calls)
assert summary["paired_successful_documents"] == 30
print("Notebook verification passed: offline execution and zero-call widget interactions")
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
                resources={"metadata": {"path": str(ROOT)}},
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
                if "image/png" in output.get("data", {}):
                    image = ROOT / "results/notebook-demo-plot.png"
                    image.parent.mkdir(exist_ok=True)
                    image.write_bytes(base64.b64decode(output["data"]["image/png"]))
    if args.write:
        nbformat.write(notebook, NOTEBOOK)
    print(f"Verified {execution_count} code cells with HTTP blocked and live mode disabled")


if __name__ == "__main__":
    main()
