"""Build the missing keyword (bm25) index for a chunk store, into a SEPARATE folder (2026-12-02).

    python -B eval_rag/build_bm25_for_store.py <chunks.jsonl> <chunker_hash> <output folder>

Same tokenizer and on-disk format as legal_rag's Bm25KeywordRetriever.build, so Bm25KeywordRetriever.load reads it.
Differences: the chunks are streamed and words are kept as numbers while reading, so 1.2 million chunks fit in
memory. Nothing in the store itself is written.
"""
import json
import sys
import time
from pathlib import Path

import bm25s
from bm25s.tokenization import Tokenized
from legal_rag.adapters.bm25_keyword import IDS_FILE, META_FILE, TOKENIZER_VERSION, tokenize

src, chunker_hash, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
if (out / META_FILE).exists():
    sys.exit(f"{out} already holds an index; not overwriting")
started = time.time()
vocab, ids, docs = {}, [], []
with open(src, encoding="utf-8") as f:
    for n, line in enumerate(f, 1):
        c = json.loads(line)
        text = f"{c['heading_context']}\n{c['text']}" if c.get("heading_context") else c["text"]
        docs.append([vocab.setdefault(t, len(vocab)) for t in tokenize(text)])
        ids.append(c["chunk_id"])
        if n % 100000 == 0:
            print(f"{n} chunks read, {len(vocab)} words, {time.time() - started:.0f} s", flush=True)
print(f"read {len(ids)} chunks, {len(vocab)} words in {time.time() - started:.0f} s; indexing", flush=True)
model = bm25s.BM25()
model.index(Tokenized(ids=docs, vocab=vocab), show_progress=False)
del docs
out.mkdir(parents=True, exist_ok=True)
model.save(str(out), show_progress=False)
(out / IDS_FILE).write_text(json.dumps(ids), encoding="utf-8")
(out / META_FILE).write_text(json.dumps({"chunker_hash": chunker_hash, "tokenizer_version": TOKENIZER_VERSION,
                                         "doc_count": len(ids), "method": "lucene", "k1": 1.5, "b": 0.75,
                                         "built_from": str(src)}, indent=2), encoding="utf-8")
print(f"done in {time.time() - started:.0f} s -> {out}", flush=True)
