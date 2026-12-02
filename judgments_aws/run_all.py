"""Run the whole ingestion in order, waiting for each download to finish first.

    python judgments_aws/run_all.py

1. waits for the Supreme Court download, reads its PDFs, adds them to the index
2. waits for the High Court download, reads its PDFs, adds them to the index
Every step can be stopped and started again; finished work is not redone.
The download itself is fetch.py (python judgments_aws/fetch.py all).
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = "C:/RAG System/.venv/Scripts/python.exe"      # has the models, pymupdf and pyarrow


def step(*args):
    print(f"\n=== {' '.join(args)}  ({time.strftime('%H:%M')})", flush=True)
    subprocess.run([PY, str(HERE / args[0]), *args[1:]], check=True)


def wait_for(name):
    target = HERE.parent / "library" / "judgments_raw" / name
    while not target.exists():
        time.sleep(60)


def main():
    for kind in sys.argv[1:] or ("sc",):          # High Courts only when asked: run_all.py sc hc
        print(f"waiting for the {kind.upper()} download ...", flush=True)
        wait_for(f"manifest_{kind}-pdf.json")
        step("process.py", kind)
        step("index.py", "build")
    print(f"\nall done ({time.strftime('%H:%M')})", flush=True)


if __name__ == "__main__":
    main()
