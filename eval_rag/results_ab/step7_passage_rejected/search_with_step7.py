"""Search the AWS judgments (Supreme Court 1950-2026 + High Court sample 2021-2025) from disk.

Works like step3_judgment_search.JudgmentSearch: meaning search + keyword search, merged,
then re-ordered by the reranker, and returns the same fields, plus "court".

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/search.py "bail in NDPS commercial quantity"
    ... search.py --hc "..."       only High Courts
    ... search.py --sc "..."       only the Supreme Court
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import math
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

try:                                                     # judgments a person or the library marked "never rely on"
    import judgment_standing                                                # noqa: E402
except Exception:                                        # pragma: no cover - search works without it
    judgment_standing = None


def never_rely_on(overruled):
    """overruled.json plus the judgments that judgment_standing hides (a person's decision is re-read each minute)."""
    try:
        return set(overruled) | (judgment_standing.hidden() if judgment_standing else set())
    except Exception:
        return set(overruled)

INDEX = HERE.parent / "library" / "judgments"
DB = INDEX / "judgments.db"
VECTORS = INDEX / "vectors.f16"
DIM = 768
BLOCK = 400_000             # rows compared at a time, so memory stays small
CANDIDATES = 60
CURATED = INDEX / "leading_judgments.jsonl"     # the checked list of the leading case per area of law (2026-12-02)
_STOP = {"and", "the", "of", "in", "to", "for", "on", "by", "with", "under", "act", "law", "vs", "art", "s"}


RULING_POOL = 12            # step 7: the nearest court pieces of a leading case that the reranker reads
GARBLE_WEIGHT = 2.0         # a piece with 10% unreadable words loses 0.2 of reranker score
_GARBLED = None


def garbled_share(text):
    """Share of words a reader cannot read: scanned law-report noise ("specificaUy", "circumst~r:tces", "dec1~1on",
    "accusatiqns"). 0 for clean text."""
    import re
    global _GARBLED
    if _GARBLED is None:
        _GARBLED = re.compile(r"[~�{}|\\^]|[a-z][A-Z]|[a-z][0-9][a-z]|[a-z]q[ns]\b")
    words = text.split()
    return sum(1 for w in words if _GARBLED.search(w)) / len(words) if words else 1.0


def _stems(text):
    import re
    return {w[:6] for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOP}


def load_curated():
    """case_id -> {"sub_area", "holding", "status", "stems", "rank", "names"} for the leading cases on the checked
    list (none if absent). A judgment may be listed more than once under other area names, in the words a person
    would use (2026-12-02): "names" keeps every (stems, rank, area name); the first line gives the holding and note.
    Before, a second line for the same judgment was silently ignored."""
    curated, rank = {}, {}
    if CURATED.exists():
        for line in CURATED.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if not (r.get("in_db") and r.get("case_id")):
                continue
            rank[r["sub_area"]] = rank.get(r["sub_area"], -1) + 1            # 0 = the list's main case for the area
            name = (_stems(r["sub_area"]), rank[r["sub_area"]], r["sub_area"])
            if r["case_id"] in curated:
                curated[r["case_id"]]["names"].append(name)
                continue
            curated[r["case_id"]] = {"sub_area": r["sub_area"], "holding": r.get("holding_one_line", ""),
                                     "status": r.get("status_note", ""), "stems": name[0], "rank": name[1],
                                     "names": [name]}
    return curated


def distinct_first(items, k, per_case=None, key=lambda r: r["case_id"]):
    """The first k items with at most per_case passages from one judgment. per_case None (the default): one per
    judgment when a leading case from the checked list is among the items, so that more distinct judgments come
    through (2026-12-02: two passages of one judgment took 2 of the 5 places); otherwise two."""
    if per_case is None:
        per_case = 1 if any(r.get("leading_for") for r in items) else 2
    kept, seen = [], {}
    for r in items:
        name = key(r)
        if seen.get(name, 0) >= per_case:
            continue
        seen[name] = seen.get(name, 0) + 1
        kept.append(r)
        if len(kept) == k:
            break
    return kept


def keep_curated(items, k, per_case, wanted, key=lambda r: r["case_id"]):
    """distinct_first, then the checked list's leading case(s) for the area asked about (wanted: case ids in the
    order curated_for gave them) keep a place: one that was offered but ranked below the first k takes the place of
    the lowest-ranked judgment that is not itself one of them. 2026-12-02 step 2: the general-purpose reranker scores
    the scanned law-report text of old leading cases low (D.K. Basu 0.72, Lily Thomas 0.03, V.P. Shantha 0.16 against
    0.98 for recent restatements), so the +0.15 of legal_score was not enough and the area's leading case was lost
    even when every word of its area name was in the question (eval_rag/results_ab/casetrace_diagnosis.md)."""
    best = distinct_first(items, k, per_case, key)
    wanted = [w for w in wanted if w]
    for case_id in wanted:
        if any(r.get("case_id") == case_id for r in best):
            continue
        offered = next((r for r in items if r.get("case_id") == case_id), None)
        if offered is None:
            continue
        if len(best) < k:
            best.append(offered)
            continue
        free = [i for i, r in enumerate(best) if r.get("case_id") not in wanted]
        if free:
            best[free[-1]] = offered
    return sorted(best, key=lambda r: -r.get("legal_score", r.get("score", 0)))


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
        self.curated = {k: v for k, v in load_curated().items() if k in self.span}
        self._holding_vectors = {}

    def curated_for(self, query, most=3):
        """Leading cases on the checked list whose area words appear in the question (all of them, or all but one
        for a long area name); more words matched first, then the list's main case for that area.
        most was 2 until 2026-12-02 step 2: statute words can add a longer area name that also matches ("murder vs
        culpable homicide" for a death-penalty question), which pushed the asked area's case to 3rd and out."""
        asked = _stems(query)
        hits = []
        for case_id, c in self.curated.items():
            best = None
            for need, rank, _ in c.get("names") or [(c["stems"], c["rank"], c["sub_area"])]:
                matched = len(need & asked)
                if need and matched >= (len(need) if len(need) <= 2 else len(need) - 1):
                    fit = (-matched, rank)
                    best = fit if best is None else min(best, fit)          # the area name that fits best
            if best is not None:
                hits.append((*best, case_id))
        return [case_id for _, _, case_id in sorted(hits)[:most]]

    def _best_in_case(self, case_id, vector, howmany=2):
        """The pieces of ONE judgment that are closest in meaning to the question (court's own words only)."""
        lo, hi = self.span[case_id]
        scores = np.asarray(self.vectors[lo:hi + 1], dtype=np.float32) @ vector
        # 2026-12-02 step 2: was the nearest howmany*4 (8) pieces only; when all 8 were headnote, counsel's
        # arguments or citation lists, the judgment got no passage at all (Gaurav Nagpal: 13 court pieces of 42)
        order = [int(lo + i) for i in np.argsort(scores)[::-1][:max(howmany * 4, 200)]]
        found = []
        for i, court_text, data in self.db.execute(
                f"SELECT id, court_text, data FROM chunks WHERE id IN ({','.join('?' * len(order))})", order):
            chunk = json.loads(data)
            if court_text and not leading.citation_heavy(chunk["text"]):
                found.append((order.index(i), i, chunk))
        return [(i, chunk) for _, i, chunk in sorted(found)[:howmany]]

    def _ruling_passage(self, case_id, vector, also=()):
        """2026-12-02 step 7: the passage of a checked leading case that states its rule. Before, the leading case
        came with whichever piece matched the question's words: for Maneka Gandhi (passport hearing) a scanned
        paragraph on when a hearing may be skipped; for Bhajan Lal (quashing an FIR) older cases it quoted; for
        Pranay Sethi a quote of an earlier judgment. Insight then drafted from a lesser judgment (benchmark blame
        "found, not used": H08, D04, D12, D13, D21, D24, D26). The piece is now chosen by closeness to the question
        AND to the list's one-line holding, among the court's own words, readable text first. Only the choice of
        the court's own paragraph changes: the holding line itself is never shown or quoted."""
        holding = (self.curated.get(case_id) or {}).get("holding") or ""
        target = vector
        if holding:
            if case_id not in self._holding_vectors:
                self._holding_vectors[case_id] = np.asarray(self.embed_query(holding), dtype="float32")
            target = vector + self._holding_vectors[case_id]
            target = target / (float(np.linalg.norm(target)) or 1.0)
        near = self._best_in_case(case_id, target, howmany=RULING_POOL)
        have = {i for i, _ in near}
        near += [(i, chunk) for i, chunk in also if i not in have]      # the pieces search found compete as well
        near = [(i, chunk) for i, chunk in near if not step3.looks_like_argument(chunk)] or near
        if not near:
            return []
        # the reranker reads each piece against the holding and the question together ("does this paragraph say
        # this rule?"); scanned-report noise counts against a piece
        asked = f"{holding} {self.last_query}" if holding else self.last_query
        scores = self.rerank(asked, [chunk["text"] for _, chunk in near])
        best = max(range(len(near)), key=lambda n: float(scores[n]) - GARBLE_WEIGHT * garbled_share(near[n][1]["text"]))
        return [near[best]]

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

    def search(self, query, k=5, per_case=None, include_annexures=False, court=None):
        """court: None for all, "sc" for the Supreme Court only, "hc" for High Courts only.
        per_case: passages allowed from one judgment; None = 1 when a checked leading case is found, else 2."""
        only = {"sc": 1, "hc": 2}.get(court)
        self.last_curated = []
        query = self.last_query = step3.in_english(query)
        vector = np.asarray(self.embed_query(query), dtype="float32")
        fused = {}
        for ranking in (self._by_meaning(vector, only), self._by_words(query, only)):
            for rank, index in enumerate(ranking):
                fused[index] = fused.get(index, 0) + 1 / (60 + rank)
        ids = sorted(fused, key=fused.get, reverse=True)
        never = never_rely_on(self.overruled)
        chunks = {}
        for i, court_text, data in self.db.execute(
                f"SELECT id, court_text, data FROM chunks WHERE id IN ({','.join('?' * len(ids))})", ids):
            if include_annexures or court_text:
                chunk = json.loads(data)
                if chunk["case_id"] in never:                                        # later overruled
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
            if case_id not in self.span or case_id in never:
                continue
            for i, chunk in self._best_in_case(case_id, vector):
                chunks[i] = {**chunk, "cited_by": citing}
                candidates.append(i)
            self.last_leading.append((case_id, citing))
        # the checked list's leading case for the area asked about: offered too, and it keeps a place (keep_curated)
        self.last_curated = [c for c in self.curated_for(query) if c not in never]
        for case_id in self.last_curated:
            # step 7: the leading case is represented by its ruling passage, not by whatever piece matched words
            found_here = [(i, chunks[i]) for i in candidates if chunks[i]["case_id"] == case_id]
            candidates = [i for i in candidates if chunks[i]["case_id"] != case_id]
            for i, chunk in self._ruling_passage(case_id, vector, found_here):
                chunks[i] = chunk
                candidates.append(i)
        for i in candidates:
            c = self.curated.get(chunks[i]["case_id"])
            if c:
                chunks[i] = {**chunks[i], "leading_for": c["sub_area"]}
        scores = self.rerank(query, [f"{step3.heading_of(chunks[i])}\n{chunks[i]['text']}" for i in candidates])
        ranked = sorted(((legal_score(float(s), chunks[i]), float(s), i) for s, i in zip(scores, candidates)), reverse=True)
        best = keep_curated([{**chunks[i], "score": score, "legal_score": legal} for legal, score, i in ranked],
                            k, per_case, self.last_curated)
        return [{**r, "looks_like_argument": step3.looks_like_argument(r)} for r in best]


def legal_score(score, chunk):
    """The reranker's score adjusted with what a lawyer would weigh (2026-12-02). The general-purpose reranker
    preferred recent judgments that restate a rule over the leading case that laid it down: Kesavananda, Indra
    Sawhney, Umadevi and Mithu were held but lost their places (benchmark audit, eval_rag/loop/REVIEW.md).
    - the checked leading case for the area asked about: +0.15
    - a judgment the found judgments keep citing: up to +0.10 (more citing judgments, more weight)
    - a passage that reads as a party's argument, not the court's view: -0.10
    Only the order changes; the number of judgments passed on stays the same."""
    bonus = 0.15 if chunk.get("leading_for") else 0.0
    citing = chunk.get("cited_by") or 0
    if citing:
        bonus += min(0.10, 0.04 * math.log1p(citing))
    if step3.looks_like_argument(chunk):
        bonus -= 0.10
    return score + bonus


class AllJudgments:
    """The new AWS library and the earlier 1,017 judgments of 2026 together, best first.
    A judgment that is in both (same neutral citation) is shown once."""

    def __init__(self, embed_query=None, rerank=None):
        embed_query = embed_query or step3.JudgmentSearch._own_embedder()
        rerank = rerank or step3.JudgmentSearch._own_reranker()
        self.big = BigJudgmentSearch(embed_query, rerank)
        self.small = step3.JudgmentSearch(embed_query, rerank)

    def search(self, query, k=5, per_case=None, include_annexures=False):
        english = step3.in_english(query)            # translate once, not twice
        found = self.big.search(english, k, per_case, include_annexures)
        found += [{**r, "court": "Supreme Court of India"}
                  for r in self.small.search(english, k, 2 if per_case is None else per_case, include_annexures)]
        self.last_query = english
        results, seen = [], set()
        for r in sorted(found, key=lambda r: -r.get("legal_score", r["score"])):
            key = (r.get("citation") or r["case_id"], r["paragraph"], r["page_start"], r["text"][:80])
            if key in seen:
                continue
            seen.add(key)
            results.append(r)
        return keep_curated(results, k, per_case, getattr(self.big, "last_curated", []),
                            key=lambda r: r.get("citation") or r["case_id"])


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
