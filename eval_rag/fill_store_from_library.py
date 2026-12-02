"""Add to a chunk store the documents it lacks, taken from library/acts (2026-12-02, owner's request).

    python -B eval_rag/fill_store_from_library.py <store folder> <store chunker hash> [--apply]

Without --apply it only lists what would be added. A document counts as missing when the store has no record of
it (by doc_id) or has the record but no chunks for it. Its library record and chunks are appended; a store record
with no chunks is replaced by the library's record. Nothing else is changed. Back the store up first.
After this, the store's indexes no longer match its chunks: rebuild them (see eval_rag/reindex_store.py).
"""
import json
import sys
from collections import Counter
from pathlib import Path

LIB = Path(r"c:\agentic AI\library\acts")
LIB_HASH = "39bd57c1a15c"
store, store_hash, apply = Path(sys.argv[1]), sys.argv[2], "--apply" in sys.argv


def records(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


s_docs_path = store / "documents" / "documents.jsonl"
s_chunks_path = store / "chunks" / store_hash / "chunks.jsonl"
l_docs = records(LIB / "documents" / "documents.jsonl")
s_docs = records(s_docs_path)
id_key = "source_file"                       # documents and chunks are joined on the PDF's file name
s_counts = Counter()
with open(s_chunks_path, encoding="utf-8") as f:
    for line in f:
        s_counts[json.loads(line)[id_key]] += 1
s_ids = {d[id_key] for d in s_docs}
missing = [d for d in l_docs if d[id_key] not in s_ids or s_counts[d[id_key]] == 0]
l_counts = Counter()
add_chunks = []
want = {d[id_key] for d in missing}
with open(LIB / "chunks" / LIB_HASH / "chunks.jsonl", encoding="utf-8") as f:
    for line in f:
        c = json.loads(line)
        if c[id_key] in want:
            l_counts[c[id_key]] += 1
            c["chunker_hash"] = store_hash     # each chunk names its chunk set; it now belongs to the store's
            add_chunks.append(json.dumps(c, ensure_ascii=False) + "\n")
for d in missing:
    title = d.get("act_title") or d.get("title") or d.get("source_file")
    print(f"missing: {title} | {d[id_key]} | in store: {'record, 0 chunks' if d[id_key] in s_ids else 'absent'} "
          f"| library chunks {l_counts[d[id_key]]}")
print(f"{len(missing)} documents, {len(add_chunks)} chunks to add")
if apply and missing:
    kept = [d for d in s_docs if d[id_key] not in want]
    with open(s_docs_path, "w", encoding="utf-8") as f:
        for d in kept + missing:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    with open(s_chunks_path, "a", encoding="utf-8") as f:
        f.writelines(add_chunks)
    print(f"applied: documents {len(s_docs)} -> {len(kept) + len(missing)}; chunks +{len(add_chunks)}")
