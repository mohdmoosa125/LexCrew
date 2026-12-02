"""Open the owner's big mixed store (data_derived/build_full) inside this Python process (2026-12-02).

The store's chunk records may lack page_start / page_end and may carry any document_type (rule, notification,
circular, judgment ...); legal_rag's own models allow only Acts and notifications with page numbers. Its Chroma
collection also lacks 'embedding_revision'. apply() relaxes exactly those points, in memory only:

1. Chunk, EvidenceItem, Citation and ActSummary accept a missing page number and any document_type.
2. check_index accepts a Chroma collection with NO embedding_revision (the expected value is filled in for the check).
   A revision that is present and different still fails; every other check is kept.

Nothing under C:/RAG System is edited and nothing in the store is written. The same steps as eval_rag/ab_store_big.py
(which may import this module later). apply() is safe to call twice.

open_store(folder, settings, config, embedder): the store's chunk set (the hash in its index_meta.json), its Chroma
index and its keyword index, checked with the relaxed check. It loads NO model: the caller's embedder is reused.
The chunk set is held in memory: about 10 GB for the 1.2 million chunks of build_full.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

from legal_rag import wiring
from legal_rag.adapters import jsonl_chunkstore
from legal_rag.adapters.bm25_keyword import Bm25KeywordRetriever
from legal_rag.adapters.chroma_dense import ChromaDenseRetriever
from legal_rag.core import citations
from legal_rag.shared import models

TOLERATED_COLLECTION_GAPS = ("embedding_revision",)            # filled only when ABSENT, never when different


class RelaxedChunk(models.Chunk):
    document_type: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class RelaxedEvidenceItem(models.EvidenceItem):
    document_type: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class RelaxedCitation(models.Citation):
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class RelaxedActSummary(models.ActSummary):
    document_type: str


class _FilledMetadata:
    """The dense index as check_index sees it: the missing collection fields filled, nothing else changed."""

    def __init__(self, dense, filled):
        self._dense, self._filled = dense, filled

    @property
    def metadata(self):
        return {**self._dense.metadata, **self._filled}

    def __getattr__(self, name):
        return getattr(self._dense, name)


_original_check_index = wiring.check_index


def relaxed_check_index(config, settings, chunk_store, dense, keyword):
    wanted = wiring._collection_metadata(config, chunk_store.chunker_hash)
    have = dense.metadata
    filled = {k: wanted[k] for k in TOLERATED_COLLECTION_GAPS if have.get(k) is None}
    if filled:
        print(f"[store_relax] Chroma collection lacks {sorted(filled)}; accepted", flush=True)
    return _original_check_index(config, settings, chunk_store,
                                 _FilledMetadata(dense, filled) if filled else dense, keyword)


_applied = False


def apply():
    """Relax the models and the index check in this process (idempotent)."""
    global _applied
    if _applied:
        return
    jsonl_chunkstore.Chunk = RelaxedChunk
    citations.EvidenceItem = RelaxedEvidenceItem
    citations.Citation = RelaxedCitation
    wiring.ActSummary = RelaxedActSummary
    wiring.check_index = relaxed_check_index
    _applied = True


def index_meta(folder):
    return json.loads((Path(folder) / "indexes" / "full" / "index_meta.json").read_text(encoding="utf-8"))


def chunk_file(folder):
    """The store's own chunk file (the chunk set named in its index_meta.json)."""
    return jsonl_chunkstore.chunk_file(Path(folder), index_meta(folder)["chunker_hash"])


def open_store(folder, settings, config, embedder):
    """chunk_store, dense and keyword of the store at `folder`, checked; no model is loaded here."""
    apply()
    folder = Path(folder)
    meta = index_meta(folder)
    store_settings = settings.model_copy(update={"data_dir": folder})
    chunk_store = jsonl_chunkstore.JsonlChunkStore.load(folder, meta["chunker_hash"])
    index = folder / "indexes" / "full"
    dense = ChromaDenseRetriever(index / "chroma", embedder)
    keyword = Bm25KeywordRetriever.load(index / "bm25") if config.retrievers.keyword.enabled else None
    relaxed_check_index(config, store_settings, chunk_store, dense, keyword)
    return SimpleNamespace(chunk_store=chunk_store, dense=dense, keyword=keyword, folder=folder)
