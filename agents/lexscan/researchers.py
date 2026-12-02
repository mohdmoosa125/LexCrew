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
from jallad_brain import NEW_CODES_FROM, OLD_CODES, find_date, personal_law_misfit      # noqa: E402
import judgment_text                                            # noqa: E402
from metadata_filters import MetadataFilter, heading_overlap, place_rules   # noqa: E402

sys.path.insert(0, str(ROOT / "judgments_aws"))
import search as aws_judgments                                  # noqa: E402

KEEP_SCORE = 0.10       # a passage below this is dropped
GOOD_SCORE = 0.30       # with nothing this good, what remains is labelled weak (both values untuned)
WEAK = "Only weak matches were found; they may not fit your question."
# tried 8 on 2026-12-02 and reverted the same day: the judgment text budget is fixed, so 8 passages got ~875
# characters each instead of ~1,400 and judgment points fell from 51 to 31 (benchmark run 20, eval_rag/loop/REVIEW.md)
LAW_HITS, CASE_HITS = 6, 5
MAX_SECTION_CHARS = 6000
# 2026-12-02 step 1: at most this many sections of one Act among the LAW_HITS (a section the person named always
# stays). Six sections of one Act (Delhi Rent Control, BNSS 173-176) left no room for the Act the question needed.
MAX_PER_ACT = 4
# "section 103", "sections 63 and 64" (first one), "sub-section (2) of section 187": the section numbers a text points to
CROSS_REF = re.compile(r"\bsections?\s+(\d{1,3}[A-Z]?)\b", re.IGNORECASE)
NO_WEB = "Web search is not connected yet."
STATE_HITS = 2          # at most this many sections from the owner's store, after the library's own
# Owner's v4 design (2026-12-02): a judgment passage must reach this legal score (the plain score when there is
# none) to reach Insight. At ~0.3 a weak judgment was put into statute-only answers ("is phone theft a crime").
# A checked leading case and a judgment the person named are kept whatever their score.
CASE_GATE = 0.65
# words of a case title that do not name a party
NOT_A_PARTY = {"state", "states", "union", "india", "the", "and", "anr", "ors", "others", "another", "of", "vs",
               "versus", "through", "government", "govt", "commissioner", "officer", "secretary", "ltd", "limited",
               "pvt", "private", "company", "corporation", "bank", "public", "prosecutor", "director", "collector",
               "kerala", "maharashtra", "punjab", "delhi", "bihar", "haryana", "gujarat", "rajasthan", "assam",
               "karnataka", "tamil", "nadu", "uttar", "pradesh", "madhya", "andhra", "west", "bengal", "orissa",
               "odisha", "mr", "mrs", "smt", "shri", "sri", "dr", "m/s", "etc", "accused", "appellant", "respondent",
               "police", "municipal", "council", "board", "authority", "district", "tribunal", "court", "central",
               "national", "insurance", "railway", "railways", "election", "income", "customs", "excise", "revenue",
               "workers", "employees", "union", "association", "society", "trust", "committee", "property",
               "estate", "development", "electricity", "transport", "industries", "mills", "investigation",
               "bureau", "enforcement", "directorate", "manager", "managing", "chairman", "registrar", "general",
               "deputy", "assistant", "senior", "superintendent", "inspector", "station", "house", "master",
               "minister", "chief", "health", "education", "university", "school", "college", "hospital"}


def named_in(asked, title):
    """Does the question name this judgment? A word of a party's name (5+ letters, not "State", "Union" ...) in
    the question: "what did the Supreme Court hold in Kesavananda" names Kesavananda Bharati v. State of Kerala."""
    words = set(re.findall(r"[a-z]+", (asked or "").lower()))
    parties = re.findall(r"[a-z]+", (title or "").lower())
    return any(len(w) >= 5 and w not in NOT_A_PARTY and w in words for w in parties)


def case_passes_gate(hit, asked):
    score = hit.get("legal_score") if hit.get("legal_score") is not None else hit.get("score", 0)
    return float(score or 0) >= CASE_GATE or bool(hit.get("leading_for")) or named_in(asked, hit.get("title"))


class StateStore:
    """The owner's big store (data_derived/build_full), searched ONLY for questions that name a State/UT (2026-12-02).

    Off unless LEXCREW_STATE_STORE names the store folder; then nothing is loaded until the first question that
    names a State/UT. Loading takes the chunk set into memory (about 10 GB for build_full) with the relaxed chunk
    model of store_relax.py, and reads the store's chunk metadata (jurisdiction, status, document type) once.
    No model is loaded: the library's embedder and reranker are reused. Central-law questions never touch it
    (CENTRAL_DEFAULT semantics); its hits are that State's documents only, narrowed to the asked document types.
    If it cannot be opened, the feature switches itself off and the library search goes on as before.
    """

    def __init__(self, folder=None, law=None):
        folder = folder or os.environ.get("LEXCREW_STATE_STORE")
        self.folder = Path(folder) if folder else None
        self.law = law
        self.failed = None
        self._opened = None
        self._filter = None
        self._allowed = {}
        self._lock = threading.Lock()

    def enabled(self):
        return self.folder is not None and self.failed is None

    def route(self, text, old_codes_apply=False):
        """The rules for the owner's store, or None when it is not searched (off, or no State/UT named)."""
        if not self.enabled():
            return None
        rules = place_rules(text, old_codes_apply)
        return rules if rules["states"] else None

    def _open(self):
        with self._lock:
            if self._opened is None:
                import store_relax
                opened = store_relax.open_store(self.folder, self.law.settings, self.law.config, self.law.embedder)
                meta_file = os.environ.get("LEXCREW_STATE_STORE_META") or store_relax.chunk_file(self.folder)
                self._filter = MetadataFilter(meta_file)
                self._filter.central_default = True
                self._opened = opened
        return self._opened

    def allowed(self, rules):
        """Chunk ids of the named States' documents that pass the owner's filters (types first, then without)."""
        key = (frozenset(rules["states"]), frozenset(rules["types"]), rules["old_ok"])
        if key not in self._allowed:
            f, states = self._filter, rules["states"]
            mine = [i for i, (j, _, _) in f.table.items() if j in states]          # that State's documents only
            ids = {i for i in mine if f.keep(i, rules)}
            if not ids and rules["types"]:
                ids = {i for i in mine if f.keep(i, rules, use_types=False)}
            self._allowed[key] = ids
        return self._allowed[key]

    def search(self, question, rules):
        """Up to STATE_HITS law hits from the owner's store, best first; [] when nothing fits."""
        opened, law = self._open(), self.law
        allowed = self.allowed(rules)
        if not allowed:
            return []
        r = law.config.retrievers
        lists = {"dense": opened.dense.search(question, allowed, r.dense.top_n, None)}
        if opened.keyword is not None:
            lists["keyword"] = opened.keyword.search(question, allowed, r.keyword.top_n)
        weights = {name: getattr(r, name).weight for name in lists}
        fused = fusion.weighted_rrf(lists, weights, law.config.fusion.rrf_k, law.config.fusion.top_n)
        chunks = [c for c in (opened.chunk_store.get(h.chunk_id) for h in fused) if c is not None]
        if not chunks:
            return []
        scores = law.reranker.rerank(question, [f"{c.heading_context}\n{c.text}" for c in chunks])
        hits, seen = [], set()
        for chunk, score in sorted(zip(chunks, scores), key=lambda p: -p[1]):
            key = (chunk.source_file, chunk.section_no) if chunk.section_no is not None else chunk.chunk_id
            if score < KEEP_SCORE or key in seen:
                continue
            seen.add(key)
            jurisdiction, _, doc_type = self._filter.table.get(chunk.chunk_id, (None, None, None))
            hits.append({"origin": "state_store", "act": chunk.act_title, "section": chunk.section_no,
                         "heading": chunk.section_heading, "path": chunk.provision_path, "page": chunk.page_start,
                         "file": chunk.source_file, "score": round(float(score), 3), "exact_reference": False,
                         "text": chunk.text, "cut": True,   # one piece: the store's other pieces are not joined
                         "named_act": False, "jurisdiction": jurisdiction, "document_type": doc_type})
            if len(hits) == STATE_HITS:
                break
        return hits


def plain_title(name):
    """"The Negotiable Instruments Act, 1881" -> "negotiable instruments"."""
    return re.sub(r"^the |,? ?(act|code|sanhita)?,? *(1[789]|20)\d\d$| act$", "",
                  (name or "").casefold().strip()).strip()


def section_head(text, most=200):
    """The section's number and heading at the start of its text ("173. Information in cognizable cases.—")."""
    m = re.match(r"\s*\[?\d+[A-Z]*\.\s.{0,%d}?(—|–|―|\.-|:-)" % most, text or "")
    return m.group(0) if m else ""


def trim_around(text, most, at=0):
    """At most `most` characters of a section, kept around character `at` (where the matched piece starts),
    with the section's number and heading kept at the start. Returns (text, trimmed)."""
    text = text or ""
    if len(text) <= most:
        return text, False
    head = section_head(text)
    if at <= max(len(head), most // 3):          # the match is near the start: a plain cut keeps both
        return text[:most].rstrip() + " [...]", True
    room = max(0, most - len(head) - 12)
    start = max(len(head), min(at - room // 3, len(text) - room))
    return (head + " [...] " + text[start:start + room].strip() + " [...]").strip(), True


def cap_per_act(hits, act, most=None, keep=None):
    """True when `hits` already hold `most` sections of this Act (MAX_PER_ACT), not counting hits[keep]."""
    most = MAX_PER_ACT if most is None else most
    return sum(1 for i, h in enumerate(hits) if i != keep and h.get("act") == act) >= most


def merge_state_hits(hits, state_hits):
    """The library's hits first, then up to STATE_HITS State hits; the total stays LAW_HITS. Room is made by
    dropping the library's weakest hits, never a section the person named."""
    hits, extra = list(hits), list(state_hits)[:STATE_HITS]
    while extra and len(hits) + len(extra) > LAW_HITS:
        free = [i for i in range(len(hits)) if not hits[i].get("exact_reference")]
        if not free:
            extra = extra[: max(0, LAW_HITS - len(hits))]
            break
        hits.pop(min(free, key=lambda i: (hits[i].get("score") or 0, -i)))
    return hits + extra


class Researchers:
    """Loads the models once; the two researchers share them."""

    def __init__(self):
        self.law = wiring.build_runtime("full", wiring.load_settings())
        import npu_search                   # question vectors on the NPU when present; off: LEXCREW_NPU_SEARCH=0
        npu_search.apply(self.law)          # before the judgment search copies embed_query
        library =aws_judgments.AllJudgments if aws_judgments.ready() else JudgmentSearch
        self.judgments = library(embed_query=self.law.embedder.embed_query, rerank=self.law.reranker.rerank)
        self.gpu = threading.Lock()         # both researchers run together but share one graphics card
        self.meta = MetadataFilter()        # inactive unless LEXCREW_STORE_META names the store's chunk file
        self.state_store = StateStore(law=self.law)     # off unless LEXCREW_STATE_STORE names the owner's store
        self.sections = defaultdict(list)
        self.by_number = {}                 # (Act file, section number) -> first piece: for cross-references
        for chunk in self.law.chunk_store:
            self.sections[self._section_key(chunk)].append(chunk)
            if chunk.section_no is not None:
                self.by_number.setdefault((chunk.source_file, str(chunk.section_no)), chunk)

    # ------------------------------------------------------------- Legal Researcher

    def _held_titles(self):
        """The plain titles of every Act in the library (built once)."""
        held = getattr(self, "_held", None)
        if held is None:
            store = getattr(getattr(self, "law", None), "chunk_store", None) or []
            held = self._held = {plain_title(c.act_title) for c in store if plain_title(c.act_title)}
        return held

    def _names_held_act(self, raw, act=""):
        """Does this reference ("amendment to the Specific Relief Act") name an Act the library holds? Its own
        title words must match a held title, or a held title of two or more words must stand in it whole."""
        held = self._held_titles()
        if any(plain_title(x) in held for x in (act, raw) if x):
            return True
        text = re.sub(r"\s+", " ", (raw or "").casefold())
        return any(len(h.split()) >= 2 and re.search(rf"\b{re.escape(h)}\b", text) for h in held)

    @staticmethod
    def _section_key(c):
        if c.section_no is None:
            return c.chunk_id
        return (c.source_file, c.schedule, c.part, c.chapter_no, c.section_no)

    def _whole_section(self, chunk, where=None):
        """A section is often cut into pieces; the condition that matters may be in another piece.

        A section longer than MAX_SECTION_CHARS is cut to a window CENTRED on the matched piece (2026-12-02 step 1:
        the window used to grow backwards first, so a match deep in a long section, such as SC/ST Act 3(1)(s), sat at
        the very end and a later trim cut it off). When the window does not start at the first piece, the section's
        number and heading are put in front. `where`, when given a dict, receives "match_at": the character offset
        of the matched piece in the returned text, so a later trim can keep it."""
        pieces = self.sections[self._section_key(chunk)]
        at = next(i for i, p in enumerate(pieces) if p.chunk_id == chunk.chunk_id)
        first, last, size = at, at, len(chunk.text)
        grew = True
        while grew:                                 # one piece after, one piece before, in turn
            grew = False
            if last + 1 < len(pieces) and size + len(pieces[last + 1].text) <= MAX_SECTION_CHARS:
                last += 1
                size += len(pieces[last].text)
                grew = True
            if first > 0 and size + len(pieces[first - 1].text) <= MAX_SECTION_CHARS:
                first -= 1
                size += len(pieces[first].text)
                grew = True
        head = ""
        if first > 0:
            number, heading = chunk.section_no, (getattr(chunk, "section_heading", None) or "").strip()
            head = f"{number}. {heading}.— [...]\n" if number is not None and heading else ""
        before = pieces[first:at]
        match_at = len(head) + sum(len(p.text) + 1 for p in before)
        if isinstance(where, dict):
            where["match_at"] = match_at
        text = head + "\n".join(p.text for p in pieces[first:last + 1])
        return text, first > 0 or last + 1 < len(pieces)

    def _search_law(self, original, question):
        law, config = self.law, self.law.config
        references = law.pattern_library.extract(original)
        if question != original:
            references = merge_references(references, law.pattern_library.extract(question))
        statutes = [r for r in references if r.kind not in PHRASE_KINDS]
        phrases = [r for r in references if r.kind in PHRASE_KINDS]
        r = config.retrievers
        when, _ = find_date(original)
        lists = {"dense": law.dense.search(question, None, r.dense.top_n * (5 if self.meta.active() else 1), None),
                 "keyword": law.keyword.search(question, None, r.keyword.top_n * (5 if self.meta.active() else 1))}
        if self.meta.active():
            # the owner's metadata filters, applied to EACH list before fusion and each list cut back to its usual
            # size (filtering after fusion over 5x deeper lists reshuffled the candidates: 5 sections lost, run A)
            rules = self.meta.rules(original, bool(when) and when < NEW_CODES_FROM)
            sizes = {"dense": r.dense.top_n, "keyword": r.keyword.top_n}
            filtered = {k: [h for h in v if self.meta.keep(h.chunk_id, rules)][: sizes[k]] for k, v in lists.items()}
            if not any(filtered.values()) and rules["types"]:      # owner's retry: State and repeal filters only
                filtered = {k: [h for h in v if self.meta.keep(h.chunk_id, rules, use_types=False)][: sizes[k]]
                            for k, v in lists.items()}
            lists = filtered
        exact, notes = [], []
        if statutes or phrases:
            found = law.pattern.search(statutes, phrases, None, r.pattern.top_n)
            lists["pattern"] = found.hits
            exact = list(dict.fromkeys(found.exact_ids))[: r.pattern.pin_max]
            for x in found.resolutions:
                if not x.resolved:                  # never swap in a different law for the one named
                    ref = x.reference
                    act = ref.act_titles[0] if ref.act_titles else ref.act_hint or ""
                    # 2026-12-02 step 1: "the 2018 amendment to the Specific Relief Act" did not resolve, and the
                    # person was told the Act is not in the library although it is. A reference to a whole Act
                    # that names an Act the library holds is not reported; a missing SECTION still is.
                    if ref.section is None and self._names_held_act(ref.raw, act):
                        continue
                    name = ref.raw if not act or act.casefold() in ref.raw.casefold() else f"{ref.raw} ({act})"
                    notes.append(f"NOT IN THE LAW LIBRARY: {name}")
        weights = {name: getattr(r, name).weight for name in lists}
        fused = fusion.weighted_rrf(lists, weights, config.fusion.rrf_k, config.fusion.top_n)
        ids = list(dict.fromkeys(exact + [h.chunk_id for h in fused]))
        chunks = [law.chunk_store.get(i) for i in ids]
        scores = law.reranker.rerank(question, [f"{c.heading_context}\n{c.text}" for c in chunks])
        if self.meta.active() and os.environ.get("NO_HEADING_BOOST") != "1":   # owner's scoring: overlap, +0.15 at most
            scores = [s + 0.15 * heading_overlap(original, c.section_heading, c.act_title) for c, s in zip(chunks, scores)]
        ranked = sorted(zip(chunks, scores), key=lambda p: (p[0].chunk_id not in exact, -p[1]))

        plain = plain_title
        named = {plain(n) for ref in statutes for n in [*ref.act_titles, ref.act_hint] if plain(n)}
        old_codes_apply = bool(when) and when < NEW_CODES_FROM
        hits, seen, skipped_old, skipped_personal = [], set(), 0, 0
        asked = {"question": f"{original} {question}"}
        for chunk, score in ranked:
            key = self._section_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            # A family law of one religion (Christian Divorce Act, Parsi Act, Muslim Acts) is set aside by Nexus
            # unless the question shows that religion. Taking its places here left custody and divorce questions
            # with four Divorce Act 1869 sections and no Guardians and Wards Act / Hindu Acts (2026-12-02). Hindu
            # family law is kept (with a caution, in jallad_brain.validate), as is an Act the person named.
            misfit = personal_law_misfit((chunk.act_title or "").casefold(), asked)
            if misfit and not misfit.startswith("applies only to Hindus") and chunk.chunk_id not in exact \
                    and plain(chunk.act_title) not in named:
                skipped_personal += 1
                continue
            # The IPC / CrPC 1973 / Evidence Act repeat most sections of the new codes, so they took half of the
            # six places and were then set aside by Jallad: "kill someone and hide" never reached BNS 103. They are
            # searched only for events before 1 July 2024, or when the person names the old section.
            if OLD_CODES.search(chunk.act_title or "") and not old_codes_apply and chunk.chunk_id not in exact \
                    and plain(chunk.act_title) not in named:
                skipped_old += 1
                continue
            if chunk.chunk_id not in exact and cap_per_act(hits, chunk.act_title):
                continue                      # MAX_PER_ACT: leave room for another Act (a named section stays)
            where = {}
            text, cut = self._whole_section(chunk, where)
            same = (plain(chunk.act_title), chunk.section_no, re.sub(r"\W+", "", text.casefold())[:400])
            if same in seen:                  # the library holds six Acts twice (two files, one text)
                continue
            seen.add(same)
            hits.append({"origin": "pdf", "act": chunk.act_title, "section": chunk.section_no,
                         "heading": chunk.section_heading, "path": chunk.provision_path,
                         "page": chunk.page_start, "file": chunk.source_file, "score": round(float(score), 3),
                         "exact_reference": chunk.chunk_id in exact, "text": text, "cut": cut,
                         "match_at": where.get("match_at", 0), "named_act": plain(chunk.act_title) in named})
            if len(hits) == LAW_HITS:
                break
        hits = self._with_cross_references(question, hits)
        hits = self._with_state_store(original, question, hits, notes, old_codes_apply)
        if skipped_old:
            notes.append("Sections of the old codes (IPC, CrPC 1973) were not used: they apply only to events "
                         "before 1 July 2024.")
        if skipped_personal:
            notes.append("Family laws of one religion (Christian, Parsi or Muslim) were not used: your question "
                         "does not say they apply to you.")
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
            where = {}
            text, cut = self._whole_section(chunk, where)
            found.append((chunk, text, cut, parent, where.get("match_at", 0)))
        if not found:
            return hits
        scores = self.law.reranker.rerank(question, [f"{c.heading_context}\n{t}" for c, t, _, _, _ in found])
        for (chunk, text, cut, parent, match_at), score in sorted(zip(found, scores), key=lambda p: -p[1]):
            # a section the person named is never replaced
            free = [i for i in range(len(hits)) if not hits[i]["exact_reference"]] or [len(hits) - 1]
            weakest = min(free, key=lambda i: hits[i]["score"])
            if score < KEEP_SCORE or (len(hits) == LAW_HITS and score <= hits[weakest]["score"]):
                continue
            # MAX_PER_ACT: the cross-reference may not make its Act exceed the cap (counting the hit it replaces)
            if cap_per_act(hits, chunk.act_title, keep=weakest if len(hits) == LAW_HITS else None):
                continue
            entry = {"origin": "pdf", "act": chunk.act_title, "section": chunk.section_no,
                     "heading": chunk.section_heading, "path": chunk.provision_path, "page": chunk.page_start,
                     "file": chunk.source_file, "score": round(float(score), 3), "exact_reference": False,
                     "text": text, "cut": cut, "match_at": match_at, "named_act": parent.get("named_act", False),
                     "cross_reference_of": f"{parent['act']}, section {parent['section']}"}
            if len(hits) < LAW_HITS:
                hits.append(entry)
            else:
                hits[weakest] = entry
        return hits

    def _with_state_store(self, original, question, hits, notes, old_codes_apply=False):
        """A question that names a State/UT also searches the owner's store (only when LEXCREW_STATE_STORE is set):
        up to STATE_HITS of that State's sections are added after the library's, the total staying LAW_HITS."""
        store = getattr(self, "state_store", None)
        rules = store.route(f"{original} {question}", old_codes_apply) if store is not None else None
        if rules is None:
            return hits
        try:
            found = store.search(question, rules)
        except Exception as error:          # the library's answer goes on; the feature switches itself off
            store.failed = repr(error)
            print(f"State store search failed, switched off: {error!r}", file=sys.stderr)
            return hits
        if found:
            places = ", ".join(sorted(rules["states"]))
            notes.append(f"Also searched the State-law store for {places}: {len(found)} section(s) added.")
        return merge_state_hits(hits, found)

    # ------------------------------------------------------------- Case Researcher

    def _search_cases(self, original, question):
        keep = ("title", "citation", "date", "paragraph", "page_start", "source_file", "text",
                "quoted_share", "looks_like_argument", "paragraph_reliable", "segments")
        found = self.judgments.search(question, k=CASE_HITS)
        asked = f"{original or ''} {question or ''}"
        gated = [h for h in found if case_passes_gate(h, asked)][:CASE_HITS]
        notes = [] if len(gated) == len(found) else \
            [f"{len(found) - len(gated)} judgment passage(s) scored below {CASE_GATE} and were left out."]
        hits = []
        for h in gated:
            # scanned law-report text: page headers, margin letters ("the B Court") and line-end hyphens out,
            # so Insight copies and CiteProof checks the same words (nothing stored is changed)
            h = judgment_text.clean_chunk(h)
            roles = passage_roles(h)        # facts / argument / reasoning / holding / order, whole passage
            hits.append({"origin": "pdf", "score": round(h["score"], 3), "court": h.get("court", "Supreme Court of India"),
                         "cited_by": h.get("cited_by", 0), "leading_for": h.get("leading_for", ""),
                         **{k: h[k] for k in keep}, "role": roles["role"],
                         "has_holding": roles["has_holding"], "argument_share": roles["argument_share"],
                         "looks_like_argument": roles["argument_share"] >= 0.5,
                         "legal_score": round(h["legal_score"], 3) if h.get("legal_score") is not None else None})
        return hits, notes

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
