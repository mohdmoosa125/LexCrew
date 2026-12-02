"""Run a benchmark script against another Acts store, for an A/B comparison (2026-12-02).

    python -B eval_rag/ab_store.py <store folder> <label> <script> [script args...]

Example:
    python -B eval_rag/ab_store.py "c:/agentic AI/data" data eval_rag/retrieval_bench.py <result files>
    python -B eval_rag/ab_store.py "c:/agentic AI/data" data eval_rag/run_eval.py holdout

- The store must hold documents/, chunks/<hash>/chunks.jsonl and indexes/full/ (index_meta.json, chroma/, bm25/).
- The search normally opens only the chunk set made with the CURRENT chunking settings. Here it is told to open the
  store's own chunk set (the hash in its index_meta.json). Nothing in the store is written or changed.
- Judgments still come from library/judgments (the stores hold Acts only), so only the Acts side differs.
- Result files are moved to eval_rag/results_ab/<label>/ so the benchmark loop never mistakes them for its own.
"""
import json
import os
import runpy
import shutil
import sys
import time
from pathlib import Path

store, label, script, rest = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], sys.argv[4:]
meta = json.loads((store / "indexes" / "full" / "index_meta.json").read_text(encoding="utf-8"))
os.environ["LEGAL_RAG_DATA_DIR"] = str(store)              # researchers.py only sets it if unset

from legal_rag import wiring                                   # noqa: E402

wiring.active_chunker_hash = lambda settings: meta["chunker_hash"]
print(f"[ab_store] {label}: {store} chunk set {meta['chunker_hash']} ({meta.get('chunk_count')} chunks)", flush=True)

root = Path(__file__).resolve().parents[1]
results = root / "eval_rag" / "results"
before = set(results.glob("*.json"))
started = time.time()
sys.argv = [script] + rest
try:
    runpy.run_path(script, run_name="__main__")
finally:
    out = root / "eval_rag" / "results_ab" / label
    out.mkdir(parents=True, exist_ok=True)
    for f in set(results.glob("*.json")) - before:
        if f.stat().st_mtime >= started - 5:
            shutil.move(str(f), out / f.name)
            print(f"[ab_store] result moved to {out / f.name}", flush=True)
