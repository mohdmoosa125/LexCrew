"""ab_store.py for a big mixed store (Acts + judgments + other papers), FOR A TEST ONLY (2026-12-02).

    python -B eval_rag/ab_store_big.py <store folder> <label> <script> [script args...]
    python -B eval_rag/ab_store_big.py <store folder> --check [--sample N]

It runs ab_store.py unchanged, after three changes made only inside this Python process (nothing under
C:/RAG System is edited, nothing in the store is written):
1. Chunk records may lack page_start / page_end (they become None) and may have any document_type
   (the search code normally allows only "act" and "notification"). The same is allowed in the evidence,
   citation and Act-summary records made from such chunks.
2. The index check accepts a Chroma collection whose metadata has NO embedding_revision: the value the
   variant config expects is filled in for the check. A revision that is present and different still fails,
   and every other check (chunk set hash, chunks.jsonl sha256, model, dim, vector count, keyword index) is kept.
3. Everything else is ab_store.py: the store's own chunk set, results moved to eval_rag/results_ab/<label>/.

--check: load the chunk store through the relaxed code, open the store's Chroma copy, print both counts and the
peak memory. No model is loaded, no GPU, no Ollama. --sample N keeps only the first N chunks in memory (every
record is still read and validated) and estimates the full store's memory from them.

Prepared store: c:/agentic AI/data_derived/build_full (junctions to data/build_full for documents and chunks,
its own copy of the Chroma index, an index_meta.json with the missing fields added).
"""
import os
import runpy
import sys
import time
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
store = Path(sys.argv[1]).resolve()
os.environ["LEGAL_RAG_DATA_DIR"] = str(store)
sys.dont_write_bytecode = True

from legal_rag import wiring                                    # noqa: E402
from legal_rag.adapters import jsonl_chunkstore                 # noqa: E402
from legal_rag.core import citations                            # noqa: E402
from legal_rag.shared import models                             # noqa: E402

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


jsonl_chunkstore.Chunk = RelaxedChunk
citations.EvidenceItem = RelaxedEvidenceItem
citations.Citation = RelaxedCitation
wiring.ActSummary = RelaxedActSummary


class _FilledMetadata:
    """The dense index as check_index sees it: the missing collection fields filled, nothing else changed."""

    def __init__(self, dense, filled):
        self._dense, self._filled = dense, filled

    @property
    def metadata(self):
        return {**self._dense.metadata, **self._filled}

    def __getattr__(self, name):
        return getattr(self._dense, name)


_check_index = wiring.check_index


def relaxed_check_index(config, settings, chunk_store, dense, keyword):
    wanted = wiring._collection_metadata(config, chunk_store.chunker_hash)
    have = dense.metadata
    filled = {k: wanted[k] for k in TOLERATED_COLLECTION_GAPS if have.get(k) is None}
    if filled:
        print(f"[ab_store_big] Chroma collection lacks {sorted(filled)}; accepted for this test", flush=True)
    return _check_index(config, settings, chunk_store, _FilledMetadata(dense, filled) if filled else dense, keyword)


wiring.check_index = relaxed_check_index

# 4. AB_ACTS_ONLY=1: the Acts search skips judgment chunks. In this store 349,000 of 1.2 million chunks are Supreme
# Court judgments; the chatbot searches judgments separately, so here they only pushed Act sections out of the
# results (first build_full run: law hit@10 0.37). Each search asks for three times as many and drops judgments.
SKIP_TYPES = {"judgment", "judgement", "sc_judgment", "hc_judgment"}
if os.environ.get("AB_ACTS_ONLY") == "1":
    _build_runtime = wiring.build_runtime

    def acts_only_runtime(*args, **kwargs):
        runtime = _build_runtime(*args, **kwargs)
        store_ = runtime.chunk_store

        def keep(hits, top_n):
            out = [h for h in hits if (store_.get(h.chunk_id).document_type or "").casefold() not in SKIP_TYPES]
            return out[:top_n]

        for name in ("dense", "keyword"):
            retriever = getattr(runtime, name, None)
            if retriever is None:
                continue
            original = retriever.search

            def filtered(query, allowed, top_n, *rest, _original=original):
                return keep(_original(query, allowed, top_n * 3, *rest), top_n)

            retriever.search = filtered
        print("[ab_store_big] Acts search skips judgment chunks (AB_ACTS_ONLY=1)", flush=True)
        return runtime

    wiring.build_runtime = acts_only_runtime


def check(sample=None):
    import json

    import psutil

    from legal_rag.adapters.chroma_dense import ChromaDenseRetriever

    proc = psutil.Process()
    base = proc.memory_info().rss
    meta = json.loads((store / "indexes" / "full" / "index_meta.json").read_text(encoding="utf-8"))
    chunker_hash = meta["chunker_hash"]
    started = time.time()
    if sample is None:
        chunk_store = jsonl_chunkstore.JsonlChunkStore.load(store, chunker_hash)
        count, kept = len(chunk_store), len(chunk_store)
    else:                                   # read and validate all, keep the first N (same checks as the store)
        path = jsonl_chunkstore.chunk_file(store, chunker_hash)
        kept_chunks, ids, count, types, no_page = [], set(), 0, {}, 0
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                chunk = RelaxedChunk.model_validate_json(line)
                if chunk.chunker_hash != chunker_hash or chunk.chunk_id in ids:
                    raise SystemExit(f"bad record {chunk.chunk_id}: hash {chunk.chunker_hash} or duplicate id")
                ids.add(chunk.chunk_id)
                types[chunk.document_type] = types.get(chunk.document_type, 0) + 1
                no_page += chunk.page_start is None
                if count < sample:
                    kept_chunks.append(chunk)
                count += 1
        kept = len(kept_chunks)
        ids_bytes = sys.getsizeof(ids) + sum(sys.getsizeof(i) for i in ids)
        print(f"[check] document types: {dict(sorted(types.items(), key=lambda t: -t[1]))}")
        print(f"[check] chunks without page numbers: {no_page}")
    rss = proc.memory_info().rss
    print(f"[check] chunk set {chunker_hash}: {count} chunks read and validated in {time.time() - started:.0f} s; "
          f"index_meta says {meta['chunk_count']}")
    if sample is None:
        print(f"[check] chunk store in memory: {(rss - base) / 2**30:.2f} GB")
    else:
        per = (rss - base - ids_bytes) / kept
        print(f"[check] {kept} chunks kept: {(rss - base - ids_bytes) / 2**30:.2f} GB, {per / 1024:.1f} KB each; "
              f"estimated full store: {per * count / 2**30:.1f} GB")
    dense = ChromaDenseRetriever(store / "indexes" / "full" / "chroma", None)
    print(f"[check] Chroma vectors: {dense.count()}; collection metadata: {dense.metadata}")
    print(f"[check] peak working set of this process: {proc.memory_info().peak_wset / 2**30:.2f} GB")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "--check":
        n = int(sys.argv[sys.argv.index("--sample") + 1]) if "--sample" in sys.argv else None
        check(n)
    else:
        sys.argv = [str(HERE / "ab_store.py")] + sys.argv[1:]
        runpy.run_path(str(HERE / "ab_store.py"), run_name="__main__")
