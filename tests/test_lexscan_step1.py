"""LexScan step 1 fixes (2026-12-02): at most MAX_PER_ACT sections of one Act, a section window centred on the
matched piece with the heading kept, trims around the match, and no "NOT IN THE LAW LIBRARY" note for an Act the
library holds. Offline: no model is loaded; the search parts are stand-ins.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_lexscan_step1.py -q -p no:cacheprovider
"""
from types import SimpleNamespace

import pytest

researchers = pytest.importorskip("researchers")        # needs legal_rag from C:\RAG System (no model is loaded)

BIG = "The Big Act, 2000"
SMALL = "The Small Act, 2001"


def chunk(cid, act, no, text, heading="Heading", file=None):
    return SimpleNamespace(chunk_id=cid, act_title=act, source_file=file or f"{act}.pdf", section_no=no,
                           section_heading=heading, text=text, page_start=1, provision_path=f"{act}/{no}",
                           schedule=None, part=None, chapter_no=None, heading_context="")


class Store(dict):
    def __iter__(self):
        return iter(self.values())


def team_with(chunks, scores, references=()):
    """A Researchers object whose search returns `chunks` in order, scored by `scores` (chunk_id -> score)."""
    r = object.__new__(researchers.Researchers)
    store = Store({c.chunk_id: c for c in chunks})
    ranked = [SimpleNamespace(chunk_id=c.chunk_id, score=1.0) for c in chunks]
    knob = SimpleNamespace(top_n=50, weight=1.0, pin_max=4)
    r.law = SimpleNamespace(
        chunk_store=store,
        pattern_library=SimpleNamespace(extract=lambda text: list(references)),
        dense=SimpleNamespace(search=lambda *a: ranked),
        keyword=SimpleNamespace(search=lambda *a: ranked),
        pattern=SimpleNamespace(search=lambda *a: SimpleNamespace(hits=[], exact_ids=[], resolutions=[])),
        reranker=SimpleNamespace(rerank=lambda q, texts: [scores[c.chunk_id] for c in
                                                          [store[i] for i in order(texts, chunks)]]),
        config=SimpleNamespace(retrievers=SimpleNamespace(dense=knob, keyword=knob,
                                                          pattern=SimpleNamespace(top_n=50, weight=1.0, pin_max=10)),
                               fusion=SimpleNamespace(rrf_k=60, top_n=50)))
    r.meta = SimpleNamespace(active=lambda: False)
    r.state_store = None
    r.sections, r.by_number = {}, {}
    for c in chunks:
        r.sections.setdefault(r._section_key(c), []).append(c)
        r.by_number.setdefault((c.source_file, str(c.section_no)), c)
    return r


def order(texts, chunks):
    """The chunk ids in the order the reranker was given their texts."""
    by_text = {f"\n{c.text}": c.chunk_id for c in chunks}
    return [by_text[t] for t in texts]


def test_at_most_four_sections_of_one_act():
    chunks = [chunk(f"b{i}", BIG, str(i), f"{i}. big section {i}") for i in range(1, 8)] + \
             [chunk("s1", SMALL, "1", "1. small one"), chunk("s2", SMALL, "2", "2. small two")]
    scores = {**{f"b{i}": 0.9 - i / 100 for i in range(1, 8)}, "s1": 0.2, "s2": 0.1}
    hits, _ = team_with(chunks, scores)._search_law("q", "q")
    acts = [h["act"] for h in hits]
    assert acts.count(BIG) == researchers.MAX_PER_ACT == 4
    assert acts.count(SMALL) == 2 and len(hits) == researchers.LAW_HITS
    assert [h["section"] for h in hits if h["act"] == BIG] == ["1", "2", "3", "4"]      # the best four kept


def test_cap_never_drops_a_named_section():
    hits = [{"act": BIG, "exact_reference": True}] * 4
    assert researchers.cap_per_act(hits, BIG)
    assert not researchers.cap_per_act(hits, SMALL)
    assert not researchers.cap_per_act(hits, BIG, keep=0)          # the hit being replaced does not count


def test_named_section_kept_beyond_the_cap(monkeypatch):
    chunks = [chunk(f"b{i}", BIG, str(i), f"{i}. big section {i}") for i in range(1, 7)]
    scores = {f"b{i}": 0.9 - i / 100 for i in range(1, 7)}
    r = team_with(chunks, scores, references=[SimpleNamespace(kind="section", act_titles=[BIG], act_hint=None)])
    r.law.pattern = SimpleNamespace(search=lambda *a: SimpleNamespace(hits=[], exact_ids=["b6"], resolutions=[]))
    hits, _ = r._search_law("section 6 of the Big Act", "section 6 of the Big Act")
    sections = [h["section"] for h in hits]
    assert sections == ["6", "1", "2", "3"] and hits[0]["exact_reference"]     # the named one counts in the four
    # five sections named: all five stay, nothing else of that Act is added
    r.law.pattern = SimpleNamespace(search=lambda *a: SimpleNamespace(hits=[], exact_ids=["b2", "b3", "b4", "b5", "b6"],
                                                                      resolutions=[]))
    hits, _ = r._search_law("sections 2 to 6 of the Big Act", "sections 2 to 6 of the Big Act")
    assert sorted(h["section"] for h in hits) == ["2", "3", "4", "5", "6"]


def test_window_is_centred_on_the_match_and_keeps_the_heading(monkeypatch):
    monkeypatch.setattr(researchers, "MAX_SECTION_CHARS", 1000)
    pieces = [chunk(f"p{i}", BIG, "3", ("3. Punishments for offences.—(1) Whoever " if i == 0 else f"({i}) ")
                    + "x" * 280, heading="Punishments for offences") for i in range(12)]
    r = team_with(pieces, {p.chunk_id: 0.5 for p in pieces})
    where = {}
    text, cut = r._whole_section(pieces[10], where)
    assert cut and len(text) <= 1000 + 60
    assert text.startswith("3. Punishments for offences.— [...]")
    assert "(10) " in text and "(11) " in text and "(9) " in text
    assert text[where["match_at"]:].startswith("(10) ")
    # a match in the first piece: the window starts at the start, no heading added
    where = {}
    text, _ = r._whole_section(pieces[0], where)
    assert text.startswith("3. Punishments for offences.—(1)") and where["match_at"] == 0


def test_trim_around_keeps_heading_and_match():
    text = "3. Punishments.—(1) start " + "a" * 5000 + " (s) abuses by caste name " + "b" * 5000
    at = text.index("(s) abuses")
    out, trimmed = researchers.trim_around(text, 3000, at)
    assert trimmed and len(out) <= 3010
    assert out.startswith("3. Punishments.—") and "(s) abuses by caste name" in out
    # near the start: the plain cut
    out, _ = researchers.trim_around(text, 3000, 0)
    assert out.startswith("3. Punishments.—(1) start") and out.endswith("[...]")
    assert researchers.trim_around("short", 3000, 0) == ("short", False)


def test_mcp_trim_matches_researchers_trim():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "lexcrew_mcp_server_step1", Path(__file__).resolve().parents[1] / "mcp_server" / "server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    text = "3. Punishments.—(1) start " + "a" * 5000 + " (s) abuses by caste name " + "b" * 5000
    at = text.index("(s) abuses")
    assert server._trim(text, 3000, at) == researchers.trim_around(text, 3000, at)


def test_no_false_not_in_library_note():
    held = [chunk("s1", "The Specific Relief Act, 1963", "10", "10. Specific performance.—")]
    r = team_with(held, {"s1": 0.5})
    assert r._names_held_act("amendment to the Specific Relief Act", "amendment to the Specific Relief")
    assert r._names_held_act("Specific Relief Act, 1963")
    assert not r._names_held_act("Indian Evidence Act", "The Indian Evidence Act, 1872")
    assert not r._names_held_act("Relief Act")                  # one word of a title is not enough

    def search(*a):
        unresolved = [SimpleNamespace(resolved=False, reference=SimpleNamespace(
            raw=raw, act_titles=[], act_hint=hint, section=section))
            for raw, hint, section in [("amendment to the Specific Relief Act", "amendment to the Specific Relief", None),
                                       ("Indian Evidence Act", "Indian Evidence", None),
                                       ("section 99 of the Specific Relief Act", "Specific Relief", "99")]]
        return SimpleNamespace(hits=[], exact_ids=[], resolutions=unresolved)
    r.law.pattern = SimpleNamespace(search=search)
    r.law.pattern_library = SimpleNamespace(extract=lambda t: [SimpleNamespace(kind="act", act_titles=[],
                                                                               act_hint="Specific Relief")])
    _, notes = r._search_law("q", "q")
    missing = [n for n in notes if n.startswith("NOT IN THE LAW LIBRARY")]
    assert not any("amendment to the Specific Relief" in n for n in missing)
    assert any("Indian Evidence Act" in n for n in missing)
    assert any("section 99" in n for n in missing)                # a missing section of a held Act is still said
