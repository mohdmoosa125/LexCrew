"""The two real researchers Jallad sends out. Everything runs on this computer.

Legal Researcher: the Acts in data_v2/ (search parts of the earlier project in C:/RAG System).
Case Researcher : the Supreme Court judgments in judgments_index/ and, once built, the AWS library in
                  judgments_aws/index/ (Supreme Court 1950-2026 + a High Court sample 2021-2025).
"""
import os
import re
import sys
import threading
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]      # agents/lexscan/ -> project
LAW_PROJECT = Path("C:/RAG System")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("LEGAL_RAG_PROJECT_ROOT", str(LAW_PROJECT))
os.environ.setdefault("LEGAL_RAG_DATA_DIR", str(ROOT / "library" / "acts"))
os.environ.setdefault("LEGAL_RAG_CORPUS_DIR", str(ROOT / "library" / "acts_pdfs"))
sys.dont_write_bytecode = True                  # leave the earlier project's folder untouched

from legal_rag import wiring                                    # noqa: E402
from legal_rag.core import fusion                               # noqa: E402
from legal_rag.shared.patterns import PHRASE_KINDS, merge_references   # noqa: E402

from step3_judgment_search import JudgmentSearch, passage_roles   # noqa: E402
from jallad_brain import NEW_CODES_FROM, OLD_CODES, find_date      # noqa: E402
import judgment_text                                            # noqa: E402

sys.path.insert(0, str(ROOT / "judgments_aws"))
import search as aws_judgments                                  # noqa: E402

KEEP_SCORE = 0.10       # a passage below this is dropped
GOOD_SCORE = 0.30       # with nothing this good, what remains is labelled weak (both values untuned)
WEAK = "Only weak matches were found; they may not fit your question."
# tried 8 on 2026-12-02 and reverted the same day: the judgment text budget is fixed, so 8 passages got ~875
# characters each instead of ~1,400 and judgment points fell from 51 to 31 (benchmark run 20, eval_rag/loop/REVIEW.md)
LAW_HITS, CASE_HITS = 6, 5
MAX_SECTION_CHARS = 6000
# "section 103", "sections 63 and 64" (first one), "sub-section (2) of section 187": the section numbers a text points to
CROSS_REF = re.compile(r"\bsections?\s+(\d{1,3}[A-Z]?)\b", re.IGNORECASE)
NO_WEB = "Web search is not connected yet."


class Researchers:
    """Loads the models once; the two researchers share them."""

    def __init__(self):
        self.law = wiring.build_runtime("full", wiring.load_settings())
        library = aws_judgments.AllJudgments if aws_judgments.ready() else JudgmentSearch
        self.judgments = library(embed_query=self.law.embedder.embed_query, rerank=self.law.reranker.rerank)
        self.gpu = threading.Lock()         # both researchers run together but share one graphics card
        self.sections = defaultdict(list)
        self.by_number = {}                 # (Act file, section number) -> first piece: for cross-references
        for chunk in self.law.chunk_store:
            self.sections[self._section_key(chunk)].append(chunk)
            if chunk.section_no is not None:
                self.by_number.setdefault((chunk.source_file, str(chunk.section_no)), chunk)

    # ------------------------------------------------------------- Legal Researcher

    @staticmethod
    def _section_key(c):
        if c.section_no is None:
            return c.chunk_id
        return (c.source_file, c.schedule, c.part, c.chapter_no, c.section_no)

    def _whole_section(self, chunk):
        """A section is often cut into pieces; the condition that matters may be in another piece."""
        pieces = self.sections[self._section_key(chunk)]
        at = next(i for i, p in enumerate(pieces) if p.chunk_id == chunk.chunk_id)
        first, last, size = at, at, len(chunk.text)
        while True:
            if first > 0 and size + len(pieces[first - 1].text) <= MAX_SECTION_CHARS:
                first -= 1
                size += len(pieces[first].text)
            elif last + 1 < len(pieces) and size + len(pieces[last + 1].text) <= MAX_SECTION_CHARS:
                last += 1
                size += len(pieces[last].text)
            else:
                break
        text = "\n".join(p.text for p in pieces[first:last + 1])
        return text, first > 0 or last + 1 < len(pieces)

    def _search_law(self, original, question):
        law, config = self.law, self.law.config
        references = law.pattern_library.extract(original)
        if question != original:
            references = merge_references(references, law.pattern_library.extract(question))
        statutes = [r for r in references if r.kind not in PHRASE_KINDS]
        phrases = [r for r in references if r.kind in PHRASE_KINDS]
        r = config.retrievers
        lists = {"dense": law.dense.search(question, None, r.dense.top_n, None),
                 "keyword": law.keyword.search(question, None, r.keyword.top_n)}
        exact, notes = [], []
        if statutes or phrases:
            found = law.pattern.search(statutes, phrases, None, r.pattern.top_n)
            lists["pattern"] = found.hits
            exact = list(dict.fromkeys(found.exact_ids))[: r.pattern.pin_max]
            for x in found.resolutions:
                if not x.resolved:                  # never swap in a different law for the one named
                    ref = x.reference
                    act = ref.act_titles[0] if ref.act_titles else ref.act_hint or ""
                    name = ref.raw if not act or act.casefold() in ref.raw.casefold() else f"{ref.raw} ({act})"
                    notes.append(f"NOT IN THE LAW LIBRARY: {name}")
        weights = {name: getattr(r, name).weight for name in lists}
        fused = fusion.weighted_rrf(lists, weights, config.fusion.rrf_k, config.fusion.top_n)
        ids = list(dict.fromkeys(exact + [h.chunk_id for h in fused]))
        chunks = [law.chunk_store.get(i) for i in ids]
        scores = law.reranker.rerank(question, [f"{c.heading_context}\n{c.text}" for c in chunks])
        ranked = sorted(zip(chunks, scores), key=lambda p: (p[0].chunk_id not in exact, -p[1]))

        def plain(name):                      # "The Negotiable Instruments Act, 1881" -> "negotiable instruments"
            return re.sub(r"^the |,? ?(act|code|sanhita)?,? *(1[789]|20)\d\d$| act$", "", (name or "").casefold().strip()).strip()

        named = {plain(n) for ref in statutes for n in [*ref.act_titles, ref.act_hint] if plain(n)}
        when, _ = find_date(original)
        old_codes_apply = bool(when) and when < NEW_CODES_FROM
        hits, seen, skipped_old = [], set(), 0
        for chunk, score in ranked:
            key = self._section_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            # The IPC / CrPC 1973 / Evidence Act repeat most sections of the new codes, so they took half of the
            # six places and were then set aside by Jallad: "kill someone and hide" never reached BNS 103. They are
            # searched only for events before 1 July 2024, or when the person names the old section.
            if OLD_CODES.search(chunk.act_title or "") and not old_codes_apply and chunk.chunk_id not in exact \
                    and plain(chunk.act_title) not in named:
                skipped_old += 1
                continue
            text, cut = self._whole_section(chunk)
            same = (plain(chunk.act_title), chunk.section_no, re.sub(r"\W+", "", text.casefold())[:400])
            if same in seen:                  # the library holds six Acts twice (two files, one text)
                continue
            seen.add(same)
            hits.append({"origin": "pdf", "act": chunk.act_title, "section": chunk.section_no,
                         "heading": chunk.section_heading, "path": chunk.provision_path,
                         "page": chunk.page_start, "file": chunk.source_file, "score": round(float(score), 3),
                         "exact_reference": chunk.chunk_id in exact, "text": text, "cut": cut,
                         "named_act": plain(chunk.act_title) in named})
            if len(hits) == LAW_HITS:
                break
        hits = self._with_cross_references(question, hits)
        if skipped_old:
            notes.append("Sections of the old codes (IPC, CrPC 1973) were not used: they apply only to events "
                         "before 1 July 2024.")
        return hits, notes

    def _with_cross_references(self, question, hits):
        """A section often says what it means by pointing to another section of the same Act ("punishable under
        section 103", "the period referred to in sub-section (2) of section 187"). The sections named by the two
        best hits are fetched and scored against the question; one that scores at least KEEP_SCORE and better than
        the weakest hit takes that hit's place. The number of sections passed on stays LAW_HITS (2026-12-02: more
        passages each got less room, and answers got worse)."""
        if not hits:
            return hits
        have = {(h["file"], str(h["section"])) for h in hits}
        wanted = []
        for parent in hits[:2]:
            for number in dict.fromkeys(CROSS_REF.findall(parent["text"])):
                key = (parent["file"], number)
                if key not in have and key in self.by_number and key not in [w[0] for w in wanted]:
                    wanted.append((key, parent))
        wanted = wanted[:4]
        if not wanted:
            return hits
        found = []
        for (key, parent) in wanted:
            chunk = self.by_number[key]
            if OLD_CODES.search(chunk.act_title or "") and not OLD_CODES.search(parent["act"] or ""):
                continue
            text, cut = self._whole_section(chunk)
            found.append((chunk, text, cut, parent))
        if not found:
            return hits
        scores = self.law.reranker.rerank(question, [f"{c.heading_context}\n{t}" for c, t, _, _ in found])
        for (chunk, text, cut, parent), score in sorted(zip(found, scores), key=lambda p: -p[1]):
            # a section the person named is never replaced
            free = [i for i in range(len(hits)) if not hits[i]["exact_reference"]] or [len(hits) - 1]
            weakest = min(free, key=lambda i: hits[i]["score"])
            if score < KEEP_SCORE or (len(hits) == LAW_HITS and score <= hits[weakest]["score"]):
                continue
            entry = {"origin": "pdf", "act": chunk.act_title, "section": chunk.section_no,
                     "heading": chunk.section_heading, "path": chunk.provision_path, "page": chunk.page_start,
                     "file": chunk.source_file, "score": round(float(score), 3), "exact_reference": False,
                     "text": text, "cut": cut, "named_act": parent.get("named_act", False),
                     "cross_reference_of": f"{parent['act']}, section {parent['section']}"}
            if len(hits) < LAW_HITS:
                hits.append(entry)
            else:
                hits[weakest] = entry
        return hits

    # ------------------------------------------------------------- Case Researcher

    def _search_cases(self, original, question):
        keep = ("title", "citation", "date", "paragraph", "page_start", "source_file", "text",
                "quoted_share", "looks_like_argument", "paragraph_reliable", "segments")
        found = self.judgments.search(question, k=CASE_HITS)
        hits = []
        for h in found:
            # scanned law-report text: page headers, margin letters ("the B Court") and line-end hyphens out,
            # so Insight copies and CiteProof checks the same words (nothing stored is changed)
            h = judgment_text.clean_chunk(h)
            roles = passage_roles(h)        # facts / argument / reasoning / holding / order, whole passage
            hits.append({"origin": "pdf", "score": round(h["score"], 3), "court": h.get("court", "Supreme Court of India"),
                         "cited_by": h.get("cited_by", 0), "leading_for": h.get("leading_for", ""),
                         **{k: h[k] for k in keep}, "role": roles["role"],
                         "has_holding": roles["has_holding"], "argument_share": roles["argument_share"],
                         "looks_like_argument": roles["argument_share"] >= 0.5})
        return hits, []

    # ------------------------------------------------------------- the nodes of each subgraph

    def _node(self, search):
        def pdf_search(state):
            case_file = state["case_file"]
            try:
                with self.gpu:
                    hits, notes = search(" ".join(case_file["facts"]), case_file["question"])
            except Exception as error:          # reported to Jallad, never hidden
                print(f"search failed: {error!r}", file=sys.stderr)
                return {"hits": [], "errors": ["pdf"], "notes": []}
            return {"hits": hits, "notes": notes}
        return pdf_search

    @staticmethod
    def grade(state):
        """Drop irrelevant passages. A section the person named exactly is always kept.

        Scores swing with wording ("my brother was arrested in 2025" scores far below "the police
        arrested me"), so weak results are labelled rather than thrown away.
        """
        hits = [h for h in state.get("hits", []) if h["score"] >= KEEP_SCORE or h.get("exact_reference")]
        weak = hits and not any(h["score"] >= GOOD_SCORE or h.get("exact_reference") for h in hits)
        return {"hits": hits, "notes": state.get("notes", []) + ([WEAK] if weak else [])}

    @staticmethod
    def web(state):
        return {"hits": [], "notes": state.get("notes", []) + [NO_WEB]}

    def legal(self):
        return {"search": self._node(self._search_law), "grade": self.grade, "web": self.web}

    def case(self):
        return {"search": self._node(self._search_cases), "grade": self.grade, "web": self.web}
