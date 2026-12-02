"""Read and index Supreme Court bundles AS THEY DOWNLOAD, using every CPU core and the graphics card.

    python judgments_aws/stream.py

While fetch.py downloads, this:
  - sees each year's bundle the moment it is complete (its size matches AWS),
  - cuts it into slices so many CPU workers read the same year at once (process.py),
  - every few minutes adds the finished slices to the search index on the GPU (index.py build).
Stops when every bundle is downloaded, read and indexed. Safe to stop and start again.
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PY = "C:/RAG System/.venv/Scripts/python.exe"
WORKERS = max(2, (os.cpu_count() or 4) - 3)          # leave cores for the download and the indexer
SLICE_BYTES = 15_000_000                              # about one worker per 15 MB of a bundle


def main():
    if Path(sys.executable).resolve() != Path(PY).resolve():       # needs pymupdf and pyarrow
        sys.exit(subprocess.run([PY, __file__, *sys.argv[1:]]).returncode)
    sys.stdout.reconfigure(encoding="utf-8")
    import fetch
    import process

    process.PARTS.mkdir(parents=True, exist_ok=True)
    jobs = fetch.sc_pdf_jobs()                          # (bucket, key, target, upto, size)
    print(f"{len(jobs)} Supreme Court bundles, {WORKERS} reading workers", flush=True)
    submitted, futures, indexer = set(), [], None
    started, last_index = time.time(), 0.0
    with ProcessPoolExecutor(WORKERS) as pool:
        while True:
            for _, key, target, _, size in jobs:
                if target in submitted or not target.exists() or target.stat().st_size != size:
                    continue
                submitted.add(target)
                year = target.parent.name.split("=")[1]
                parts = max(1, min(WORKERS, size // SLICE_BYTES))
                for part in range(parts):
                    name = process.bundle_id(target) + (f".s{part}of{parts}" if parts > 1 else "")
                    if (process.PARTS / f"{name}.done.json").exists():
                        continue
                    task = {"kind": "sc", "tar": str(target), "year": year, "slice": (part, parts),
                            "meta": str(fetch.RAW / "sc" / "meta" / f"year={year}.parquet")}
                    futures.append(pool.submit(process.read_bundle, task))
                print(f"  downloaded {year}: reading it in {parts} slice(s)", flush=True)

            for f in [f for f in futures if f.done()]:
                futures.remove(f)
                try:
                    s = f.result()
                    print(f"    read {s['bundle']} {s['slice']}: {s['kept']} kept, {s['skipped']} skipped", flush=True)
                except Exception as error:
                    print(f"    SLICE FAILED: {error!r} (a rerun retries it)", flush=True)

            all_read = len(submitted) == len(jobs) and not futures
            if indexer is not None and indexer.poll() is not None:
                indexer = None
            if indexer is None and (time.time() - last_index > 240 or all_read):
                done = len(list(process.PARTS.glob("*.done.json")))
                if all_read and done == last_done_count(HERE):
                    break
                indexer = subprocess.Popen([PY, str(HERE / "index.py"), "build"], stdout=open(HERE / "index.log", "a"),
                                           stderr=subprocess.STDOUT)
                last_index = time.time()
                print(f"  indexing {done} finished slices ... ({(time.time() - started) / 60:.0f} min)", flush=True)
            time.sleep(15)
    subprocess.run([PY, str(HERE / "process.py"), "report"])
    subprocess.run([PY, str(HERE / "index.py"), "report"])
    print(f"\nall done in {(time.time() - started) / 60:.0f} min", flush=True)


def last_done_count(here):
    """How many finished slices the index already holds."""
    import sqlite3
    db = here.parent / "library" / "judgments" / "judgments.db"
    if not db.exists():
        return -1
    with sqlite3.connect(db) as c:
        try:
            return c.execute("SELECT COUNT(*) FROM bundles").fetchone()[0]
        except sqlite3.OperationalError:
            return -1


if __name__ == "__main__":
    main()
