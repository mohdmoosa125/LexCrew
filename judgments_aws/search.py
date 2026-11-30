"""Search the AWS judgments (Supreme Court 1950-2026 + High Court sample 2021-2025) from disk.

Works like step3_judgment_search.JudgmentSearch: meaning search + keyword search, merged,
then re-ordered by the reranker, and returns the same fields, plus "court".

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/search.py "bail in NDPS commercial quantity"
    ... search.py --hc "..."       only High Courts
    ... search.py --sc "..."       only the Supreme Court
"""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np                                                          # noqa: E402

import step3_judgment_search as step3                                       # noqa: E402

sys.path.insert(0, str(HERE))
import leading                                                              # noqa: E402

INDEX = HERE / "index"
DB = INDEX / "judgments.db"
VECTORS = INDEX / "vectors.f16"
DIM = 768
BLOCK = 400_000             # rows compared at a time, so memory stays small
CANDIDATES = 60


def ready():
    return DB.exists() and VECTORS.exists() and VECTORS.stat().st_size > 0


class BigJudgmentSearch:
    def __init__(self, embed_query=None, rerank=None):
        self.db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, check_same_thread=False)
        rows = VECTORS.stat().st_size // (DIM * 2)
        self.vectors = np.memmap(VECTORS, dtype="float16", mode="r", shape=(rows, DIM))
        self.level = np.zeros(rows, dtype=np.int8)        # 1 = Supreme Court, 2 = High Court
        for i, level in self.db.execute("SELECT c.id, k.court_level FROM chunks c JOIN cases k USING(case_id)"):
            if i < rows:
                self.level[i] = 1 if level == "Supreme Court" else 2
        self.embed_query = embed_query or step3.JudgmentSearch._own_embedder()
        self.rerank = rerank or step3.JudgmentSearch._own_reranker()
        cases = []
        for case_id, data in self.db.execute("SELECT case_id, data FROM cases"):
            c = json.loads(data)
            cases.append((case_id, c.get("title"), (c.get("date") or "")[:4] or c.get("year"), c.get("report_citation")))
        self.leading = leading.LeadingCases(cases)
        self.span = {case_id: (lo, hi) for case_id, lo, hi in                 # a judgment's pieces are in one run
                     self.db.execute("SELECT case_id, MIN(id), MAX(id) FROM chunks GROUP BY case_id")}
        found = INDEX / "overruled.json"                   # made by overruled.py: never rely on these
        self.overruled = set(json.loads(found.read_text(encoding="utf-8"))) if found.exists() else set()

    def _best_in_case(self, case_id, vector, howmany=2):
        """The pieces of ONE judgment that are closest in meaning to the question (court's own words only)."""
        lo, hi = self.span[case_id]
        scores = np.asarray(self.vectors[lo:hi + 1], dtype=np.float32) @ vector
        order = [int(lo + i) for i in np.argsort(scores)[::-1][:howmany * 4]]
        found = []
        for i, court_text, data in self.db.execute(
                f"SELECT id, court_text, data FROM chunks WHERE id IN ({','.join('?' * len(order))})", order):
            chunk = json.loads(data)
            if court_text and not leading.citation_heavy(chunk["text"]):
                found.append((order.index(i), i, chunk))
        return [(i, chunk) for _, i, chunk in sorted(found)[:howmany]]

    def _by_meaning(self, vector, only):
        best_ids, best_scores = [], []
        for start in range(0, len(self.vectors), BLOCK):
            scores = np.asarray(self.vectors[start:start + BLOCK], dtype=np.float32) @ vector
            if only:
                scores[self.level[start:start + BLOCK] != only] = -9
            top = np.argpartition(scores, -CANDIDATES)[-CANDIDATES:] if len(scores) > CANDIDATES else np.arange(len(scores))
            best_ids += list(top + start)
            best_scores += list(scores[top])
        order = np.argsort(best_scores)[::-1][:CANDIDATES]
        return [int(best_ids[i]) for i in order if best_scores[i] > -9]

    def _by_words(self, query, only):
        words = list(dict.fromkeys(step3.words_for_keywords(query)))[:30]
        if not words:
            return []
        match = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
        found = [r[0] for r in self.db.execute(
            "SELECT rowid FROM words WHERE words MATCH ? ORDER BY rank LIMIT ?", (match, CANDIDATES * 3))]
        if only:
            found = [i for i in found if i < len(self.level) and self.level[i] == only]
        return found[:CANDIDATES]

    def search(self, query, k=5, per_case=2, include_annexures=False, court=None):
        """court: None for all, "sc" for the Supreme Court only, "hc" for High Courts only."""
        only = {"sc": 1, "hc": 2}.get(court)
        query = self.last_query = step3.in_english(query)
        vector = np.asarray(self.embed_query(query), dtype="float32")
        fused = {}
        for ranking in (self._by_meaning(vector, only), self._by_words(query, only)):
            for rank, index in enumerate(ranking):
                fused[index] = fused.get(index, 0) + 1 / (60 + rank)
        ids = sorted(fused, key=fused.get, reverse=True)
        chunks = {}
        for i, court_text, data in self.db.execute(
                f"SELECT id, court_text, data FROM chunks WHERE id IN ({','.join('?' * len(ids))})", ids):
            if include_annexures or court_text:
                chunk = json.loads(data)
                if chunk["case_id"] in self.overruled:                               # later overruled
                    continue
                if include_annexures or not leading.citation_heavy(chunk["text"]):     # a bare list of citations
                    chunks[i] = chunk
        candidates = [i for i in ids if i in chunks][:40]
        if not candidates:
            return []
        # the judgments that the found judgments keep citing: offer their own best words as well
        present = {chunks[i]["case_id"] for i in candidates}
        cited = self.leading.most_cited([(chunks[i]["case_id"], chunks[i]["text"]) for i in candidates[:25]],
                                        already=present)
        self.last_leading = []
        for case_id, citing in cited:
            if case_id not in self.span:
                continue
            for i, chunk in self._best_in_case(case_id, vector):
                chunks[i] = {**chunk, "cited_by": citing}
                candidates.append(i)
            self.last_leading.append((case_id, citing))
        scores = self.rerank(query, [f"{step3.heading_of(chunks[i])}\n{chunks[i]['text']}" for i in candidates])
        results, seen = [], {}
        for score, i in sorted(zip(scores, candidates), reverse=True):
            chunk = chunks[i]
            if seen.get(chunk["case_id"], 0) >= per_case:
                continue
            seen[chunk["case_id"]] = seen.get(chunk["case_id"], 0) + 1
            results.append({**chunk, "score": float(score), "looks_like_argument": step3.looks_like_argument(chunk)})
            if len(results) == k:
                break
        return results


class AllJudgments:
    """The new AWS library and the earlier 1,017 judgments of 2026 together, best first.
    A judgment that is in both (same neutral citation) is shown once."""

    def __init__(self, embed_query=None, rerank=None):
        embed_query = embed_query or step3.JudgmentSearch._own_embedder()
        rerank = rerank or step3.JudgmentSearch._own_reranker()
        self.big = BigJudgmentSearch(embed_query, rerank)
        self.small = step3.JudgmentSearch(embed_query, rerank)

    def search(self, query, k=5, per_case=2, include_annexures=False):
        english = step3.in_english(query)            # translate once, not twice
        found = self.big.search(english, k, per_case, include_annexures)
        found += [{**r, "court": "Supreme Court of India"} for r in self.small.search(english, k, per_case, include_annexures)]
        self.last_query = english
        results, seen = [], set()
        for r in sorted(found, key=lambda r: -r["score"]):
            key = (r.get("citation") or r["case_id"], r["paragraph"], r["page_start"], r["text"][:80])
            if key in seen:
                continue
            seen.add(key)
            results.append(r)
        per = {}
        kept = []
        for r in results:
            name = r.get("citation") or r["case_id"]
            if per.get(name, 0) < per_case:
                per[name] = per.get(name, 0) + 1
                kept.append(r)
        return kept[:k]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    court = None
    if args and args[0] in ("--sc", "--hc"):
        court = args.pop(0)[2:]
    if not args:
        raise SystemExit(__doc__)
    searcher = BigJudgmentSearch()
    started = time.time()
    results = searcher.search(" ".join(args), court=court)
    print(f"({time.time() - started:.1f} s)")
    for r in results:
        step3.show(r)
        print(f"       {r['court']} | {r['source_file']}")


if __name__ == "__main__":
    main()
