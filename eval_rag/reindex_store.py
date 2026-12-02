"""Rebuild a chunk store's search indexes (vectors + keyword) for its OWN chunk set (2026-12-02).

    python -B eval_rag/reindex_store.py <store folder> <store chunker hash>

Uses legal_rag's own build_index, told to use the store's chunk set instead of the one the current settings would
make. Updates <store>/indexes/full and <store>/embeddings. Back the store up first.
"""
import os
import sys
from pathlib import Path

store, chunker_hash = Path(sys.argv[1]).resolve(), sys.argv[2]
os.environ["LEGAL_RAG_DATA_DIR"] = str(store)
os.environ.setdefault("LEGAL_RAG_PROJECT_ROOT", "C:/RAG System")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
from legal_rag import wiring  # noqa: E402

wiring.active_chunker_hash = lambda settings: chunker_hash
meta = wiring.build_index("full")
print({k: meta.get(k) for k in ("chunker_hash", "chunk_count", "dense", "seconds")})
