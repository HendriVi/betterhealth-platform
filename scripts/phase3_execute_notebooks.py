"""Execute existing notebooks in real ipykernel processes, preserving Phase 2 audit copies."""

import json
import os
import sys
import time
from pathlib import Path

import nbformat
from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager
from nbclient import NotebookClient

if __name__ == "__main__":
    root = Path.cwd().resolve()
    os.environ.setdefault("XDG_CACHE_HOME", "/tmp/bh3-cache")
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/bh3-mpl")
    os.environ.setdefault("PYTENSOR_FLAGS", "base_compiledir=/tmp/bh3-pytensor")
    # A private kernelspec points at this exact locked virtual environment.
    kernels = Path("/tmp/bh3-kernels")
    spec = kernels / "betterhealth"
    spec.mkdir(parents=True, exist_ok=True)
    (spec / "kernel.json").write_text(
        json.dumps(
            {
                "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
                "display_name": "BetterHealth locked Python",
                "language": "python",
            }
        )
    )
    manager = KernelSpecManager(kernel_dirs=[str(kernels)])
    outcomes: list[dict] = []
    for path in sorted((root / "research/notebooks").glob("*.ipynb")):
        start = time.time()
        book = nbformat.read(path, as_version=4)
        client = NotebookClient(
            book,
            timeout=900,
            kernel_name="betterhealth",
            resources={"metadata": {"path": str(root)}},
            km=KernelManager(kernel_name="betterhealth", kernel_spec_manager=manager),
        )
        try:
            client.execute()
            status = "executed"
        except Exception as error:
            status = "failed"
            outcomes.append(
                {"notebook": path.name, "status": status, "error_type": type(error).__name__}
            )
            nbformat.write(book, root / "research/phase3/notebooks" / path.name)
            raise
        nbformat.write(book, root / "research/phase3/notebooks" / path.name)
        outcomes.append(
            {
                "notebook": path.name,
                "status": status,
                "code_cells": sum(c.cell_type == "code" for c in book.cells),
                "seconds": round(time.time() - start, 2),
            }
        )
        (root / "research/phase3/reports/notebook-execution.json").write_text(
            json.dumps(outcomes, indent=2)
        )
        print(path.name, status, flush=True)
