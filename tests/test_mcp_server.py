"""The MCP server's tools (mcp_server/server.py) with a stand-in search object. Offline: no models, no Ollama, no
library, and the `mcp` package is not needed.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_mcp_server.py -q -p no:cacheprovider
"""
import contextlib
import importlib.util
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

SERVER = Path(__file__).resolve().parents[1] / "mcp_server" / "server.py"
_spec = importlib.util.spec_from_file_location("lexcrew_mcp_server", SERVER)
server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server)

LONG = "x" * 9000
BNS = "The Bharatiya Nyaya Sanhita, 2023"


def chunk(i, act, file, no, text, heading="h"):
    return SimpleNamespace(chunk_id=f"c{i}", act_title=act, source_file=file, section_no=no, section_heading=heading,
                           text=text, page_start=1, schedule=None, part=None, chapter_no=None)


class StubResearchers:
    def __init__(self):
        self.gpu = contextlib.nullcontext()
        self.calls = []
        pieces = [chunk(1, BNS, "bns.pdf", "103", "Whoever commits murder shall be punished. See section 101."),
                  chunk(2, BNS, "bns.pdf", "103", "(2) second part of 103."),
                  chunk(3, BNS, "bns.pdf", "101", "Culpable homicide is murder ...", heading="Murder"),
                  chunk(4, "The Indian Penal Code, 1860", "ipc.pdf", "302", LONG)]
        self.sections, self.by_number = {}, {}
        for c in pieces:
            self.sections.setdefault(self._section_key(c), []).append(c)
            self.by_number.setdefault((c.source_file, c.section_no), c)

    @staticmethod
    def _section_key(c):
        return (c.source_file, c.section_no)

    @staticmethod
    def grade(state):
        return {"hits": [h for h in state["hits"] if h["score"] >= 0.10], "notes": state["notes"]}

    def _search_law(self, original, question):
        self.calls.append(("law", original, question))
        hits = [{"act": BNS, "section": "103", "heading": "Punishment for murder", "text": LONG, "score": 0.9,
                 "file": "bns.pdf", "page": 1}] * 7 + [{"act": BNS, "section": "1", "heading": "", "text": "t",
                                                          "score": 0.01}]
        return hits, ["NOT IN THE LAW LIBRARY: x"]

    def _search_cases(self, original, question):
        self.calls.append(("cases", original, question))
        return [{"title": "A v. B", "citation": "2020 INSC 1", "date": "2020-01-01", "paragraph": 12, "text": LONG,
                 "role": "holding", "score": 0.7, "leading_for": "murder", "extra": 1}] * 6, []


@pytest.fixture
def stub(monkeypatch):
    s = StubResearchers()
    monkeypatch.setattr(server, "_researchers", s)
    monkeypatch.setattr(server, "_cross_ref", re.compile(r"\bsections?\s+(\d{1,3}[A-Z]?)\b", re.IGNORECASE))
    return s


def test_search_acts_shape_trim_and_k(stub):
    out = server.search_acts("what if I kill someone and hide", k=3)
    assert set(out) == {"sections", "notes"}
    assert len(out["sections"]) == 3
    for s in out["sections"]:
        assert {"act", "section", "heading", "text", "score"} <= set(s)
        assert len(s["text"]) <= server.ACT_TEXT_CHARS + 10 and s["trimmed"]
    assert "NOT IN THE LAW LIBRARY: x" in out["notes"]
    # Nexus's statute words were added to the search phrase, the person's words kept as the original
    _, original, phrase = stub.calls[0]
    assert original == "what if I kill someone and hide" and "murder" in phrase


def test_search_acts_drops_weak_hits_and_says_not_in_library(stub, monkeypatch):
    monkeypatch.setattr(stub, "_search_law", lambda o, q: ([{"act": "A", "section": "1", "heading": "",
                                                              "text": "t", "score": 0.01}], []))
    out = server.search_acts("anything")
    assert out["sections"] == [] and any("not in the library" in n for n in out["notes"])


def test_search_acts_flags_foreign_law(stub):
    assert any(n.startswith("FOREIGN LAW") for n in server.search_acts("divorce law in England")["notes"])


def test_search_judgments_shape_and_trim(stub):
    out = server.search_judgments("murder", k=5)
    assert len(out["judgments"]) == 5
    for j in out["judgments"]:
        assert {"title", "citation", "date", "paragraph", "text", "role", "score", "leading_for"} <= set(j)
        assert len(j["text"]) <= server.CASE_TEXT_CHARS + 10 and j["trimmed"]
        assert "extra" not in j


def test_get_section_joins_pieces_and_aliases(stub):
    out = server.get_section("BNS", "Section 103")
    assert out["found"] and out["act"] == BNS and out["section"] == "103"
    assert "Whoever commits murder" in out["text"] and "second part of 103" in out["text"]
    assert server.get_section("Bharatiya Nyaya Sanhita, 2023", "103")["found"]


def test_get_section_not_in_library(stub):
    assert server.get_section("BNS", "999")["found"] is False
    missing = server.get_section("Indian Evidence Act, 1872", "3")
    assert missing["found"] is False and "not in the library" in missing["note"]


def test_related_sections(stub):
    out = server.related_sections("BNS", "103")
    assert out["found"] and [r["section"] for r in out["related"]] == ["101"]
    assert {"act", "section", "heading", "text"} <= set(out["related"][0])
    assert server.related_sections("BNS", "999") == {"found": False, "note": server.get_section("BNS", "999")["note"],
                                                     "related": []}


def test_law_on_date():
    old = server.law_on_date("I was beaten on 5 March 2023")
    assert old["codes"] == "old" and old["date"] == "2023-03-05" and "Indian Penal Code" in old["note"]
    new = server.law_on_date("my phone was stolen on 10/08/2025")
    assert new["codes"] == "new" and "Bharatiya Nyaya Sanhita" in new["note"]
    none = server.law_on_date("what is the punishment for theft")
    assert none["date"] is None and none["codes"] == "new" and none["new_codes_from"] == "2024-07-01"


def test_answer_rules():
    rules = server.answer_rules()
    assert "1 July 2024" in rules and "not in the library" in rules
    assert "section" in rules.lower() and "citation" in rules.lower() and "not legal advice" in rules


def test_tools_list_and_lazy_load():
    assert [t.__name__ for t in server.TOOLS] == ["search_acts", "search_judgments", "get_section",
                                                  "related_sections", "law_on_date", "answer_rules"]
    assert server._researchers is None          # importing the server loads no model
