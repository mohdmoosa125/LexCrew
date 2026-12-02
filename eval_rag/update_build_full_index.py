"""Bring the TEST index of data_derived/build_full up to date after chunks were appended (2026-12-02).

    python -B eval_rag/update_build_full_index.py

The chunk file (a junction to data/build_full) got 1,847 chunks appended after its first 1,203,724 lines.
This script, writing ONLY inside data_derived/build_full/indexes/full:
1. reads the new chunks (the lines after ORIGINAL_LINES) and checks them against the staged copy
   (data_derived/fill_build_full_staging/chunks_add.jsonl without the Port Act lines);
2. embeds them with the search's own e5 embedder (wiring.build_embedder, variant "full", which adds "passage: ")
   and adds them to the Chroma COPY exactly as build_index would (id, vector of passage_text, chunk_metadata
   with row_sha); ids already present are skipped, so a rerun is safe;
3. rebuilds bm25 for the whole chunk file into bm25.new (build_bm25_for_store.py), then renames
   bm25 -> bm25.prev and bm25.new -> bm25;
4. updates chunk_count and chunks_sha256 (streamed) in index_meta.json;
5. prints chunk lines, Chroma vectors and bm25 doc_count, which must be equal.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
STORE = Path(r"c:\agentic AI\data_derived\build_full")
CHUNKER_HASH = "215006d42b58"
CHUNKS = STORE / "chunks" / CHUNKER_HASH / "chunks.jsonl"
STAGED = Path(r"c:\agentic AI\data_derived\fill_build_full_staging\chunks_add.jsonl")
EXCLUDED_SOURCE = "The_Indian_Port_Act_1908_EN.pdf"
ORIGINAL_LINES = 1203724
INDEX = STORE / "indexes" / "full"
CHROMA = INDEX / "chroma"
BM25, BM25_NEW, BM25_PREV = INDEX / "bm25", INDEX / "bm25.new", INDEX / "bm25.prev"
META = INDEX / "index_meta.json"

os.environ["LEGAL_RAG_DATA_DIR"] = str(STORE)
sys.dont_write_bytecode = True

from legal_rag import wiring                                        # noqa: E402
from legal_rag.adapters.chroma_dense import ChromaDenseRetriever, chunk_metadata  # noqa: E402
from legal_rag.shared import models                                 # noqa: E402
from legal_rag.shared.config import load_settings, load_variant     # noqa: E402


class RelaxedChunk(models.Chunk):          # same relaxation as ab_store_big.py (mixed store)
    document_type: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None


def guard(path: Path) -> None:
    """Every write must land inside data_derived/build_full/indexes/full (no junction on the way)."""
    real = Path(os.path.realpath(path))
    if not str(real).lower().startswith(str(Path(os.path.realpath(INDEX))).lower()) or "data_derived" not in str(real):
        sys.exit(f"refusing to write outside the test index: {path} -> {real}")


def main() -> None:
    started = time.time()
    for p in (CHROMA, BM25, META):
        guard(p)
    if BM25_PREV.exists():
        sys.exit(f"{BM25_PREV} already exists; move it away first (nothing was changed)")
    if BM25_NEW.exists():
        sys.exit(f"{BM25_NEW} already exists (a half-finished earlier run?); remove it first (nothing was changed)")

    # 1. stream the chunk file: count lines, hash, keep the appended records
    digest, lines, new_lines = hashlib.sha256(), 0, []
    with open(CHUNKS, "rb") as handle:
        for raw in handle:
            digest.update(raw)
            if raw.strip():
                lines += 1
                if lines > ORIGINAL_LINES:
                    new_lines.append(raw.decode("utf-8"))
    sha = digest.hexdigest()
    new = [RelaxedChunk.model_validate_json(line) for line in new_lines]
    print(f"[1] chunk file: {lines} lines, {len(new)} new; sha256 {sha} ({time.time() - started:.0f} s)", flush=True)
    staged = []
    with open(STAGED, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rec = json.loads(line)
                if rec.get("source_file") != EXCLUDED_SOURCE:
                    staged.append(rec["chunk_id"])
    if [c.chunk_id for c in new] != staged and set(c.chunk_id for c in new) != set(staged):
        sys.exit(f"the file's tail ({len(new)} chunks) does not match the staged copy ({len(staged)}); stopping")
    if any(c.chunker_hash != CHUNKER_HASH for c in new) or len({c.chunk_id for c in new}) != len(new):
        sys.exit("a new chunk has another chunker_hash or a duplicate id; stopping")
    print(f"[1] tail matches the staged copy ({len(staged)} chunks, Port Act lines excluded)", flush=True)

    # 2. Chroma copy: add the vectors build_index would add
    settings = load_settings()
    config = load_variant("full", settings.config_dir)
    meta = json.loads(META.read_text(encoding="utf-8"))
    if (config.embedding.model, config.embedding.revision, config.embedding.dim) != (
            meta["embedding_model"], meta["embedding_revision"], meta["dim"]):
        sys.exit("the variant's embedding config differs from the index's; stopping")
    dense = ChromaDenseRetriever(CHROMA, None)
    before = dense.count()
    present = set()
    for start in range(0, len(new), 1000):
        present.update(dense._collection.get(ids=[c.chunk_id for c in new[start:start + 1000]], include=[])["ids"])
    todo = [c for c in new if c.chunk_id not in present]
    print(f"[2] Chroma holds {before}; {len(present)} new ids already there, {len(todo)} to embed", flush=True)
    if todo:
        wiring.set_offline()
        embedder = wiring.build_embedder(config.embedding, local_files_only=True)
        t0 = time.time()
        for start in range(0, len(todo), 256):
            part = todo[start:start + 256]
            vectors = embedder.embed_passages([wiring.passage_text(c) for c in part])
            dense._collection.upsert(
                ids=[c.chunk_id for c in part],
                embeddings=[list(map(float, v)) for v in vectors],
                metadatas=[chunk_metadata(c, wiring.row_sha(c)) for c in part],
            )
            print(f"[2] embedded and added {min(start + 256, len(todo))}/{len(todo)} ({time.time() - t0:.0f} s)",
                  flush=True)
        embedder.unload()
    chroma_count = dense.count()
    print(f"[2] Chroma now holds {chroma_count} (device {getattr(locals().get('embedder'), 'device', '-')})",
          flush=True)
    del dense

    # 3. bm25: full rebuild into bm25.new, then swap
    t0 = time.time()
    subprocess.run([sys.executable, "-B", str(HERE / "build_bm25_for_store.py"), str(CHUNKS), CHUNKER_HASH,
                    str(BM25_NEW)], check=True)
    bm25_meta = json.loads((BM25_NEW / "bm25_meta.json").read_text(encoding="utf-8"))
    if bm25_meta["doc_count"] != lines:
        sys.exit(f"bm25.new holds {bm25_meta['doc_count']} documents, the chunk file {lines}; not swapped")
    os.replace(BM25, BM25_PREV)
    os.replace(BM25_NEW, BM25)
    print(f"[3] bm25 rebuilt in {time.time() - t0:.0f} s; old one kept as {BM25_PREV.name}", flush=True)

    # 4. index_meta.json
    meta["chunk_count"] = lines
    meta["chunks_sha256"] = sha
    meta["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    meta["update_note"] = (f"{len(new)} appended chunks added by eval_rag/update_build_full_index.py "
                           "(Chroma vectors added, bm25 rebuilt in full)")
    tmp = META.with_name(META.name + ".tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, META)

    # 5. final counts
    bm25_ids = len(json.loads((BM25 / "chunk_ids.json").read_text(encoding="utf-8")))
    bm25_doc = json.loads((BM25 / "bm25_meta.json").read_text(encoding="utf-8"))["doc_count"]
    print(f"[5] chunk lines {lines} | Chroma vectors {chroma_count} | bm25 doc_count {bm25_doc} "
          f"(ids file {bm25_ids}) | index_meta chunk_count {meta['chunk_count']}")
    ok = lines == chroma_count == bm25_doc == bm25_ids
    print("ALL EQUAL" if ok else "MISMATCH", f"- total {time.time() - started:.0f} s")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
