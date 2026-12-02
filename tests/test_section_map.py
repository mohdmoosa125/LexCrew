"""Old IPC / CrPC / Evidence Act section numbers and what they are now (core/section_map.py), and where the
chatbot uses them: Nexus pins the new section, Scribe leads with it, the Sources view notes it. Offline."""
import sqlite3
import sys
import types

import pytest

import section_map
import answer_writer
import jallad_brain
import sources_view

ROWS = [
    ("act|code penal|1860", "420", "act|bharatiya nyaya sanhita|2023", "318", "close", 0.6931),
    ("act|code penal|1860", "302", "act|bharatiya nyaya sanhita|2023", "103", "near-identical", 0.9),
    ("act|code penal|1860", "34", "act|bharatiya nyaya sanhita|2023", "3", "close", 0.7),
    ("act|code penal|1860", "438", "act|bharatiya nyaya sanhita|2023", "327", "weak", 0.6064),
    ("act|code criminal procedure|1973", "438", "act|bharatiya nagarik sanhita suraksha|2023", "482",
     "near-identical", 0.9639),
    ("act|evidence|1872", "65B", "act|bharatiya sakshya|2023", "63", "near-identical", 0.95),
    ("act|evidence|1872", "27", "act|bharatiya sakshya|2023", "23", "weak", 0.6181),
    ("act|income tax|1961", "2", "act|income tax|2025", "2", "official", 0.0),
]


@pytest.fixture
def table(tmp_path, monkeypatch):
    db_file = tmp_path / "judgments.db"
    db = sqlite3.connect(db_file)
    db.execute("CREATE TABLE lexsentinel_section_map(old_key TEXT, old_section TEXT, new_key TEXT, new_section TEXT,"
               " relation TEXT, confidence REAL, source TEXT)")
    db.executemany("INSERT INTO lexsentinel_section_map VALUES (?,?,?,?,?,?,'test')", ROWS)
    db.commit()
    db.close()
    monkeypatch.setattr(section_map, "DB", db_file)
    section_map.reset()
    yield db_file
    section_map.reset()


# ------------------------------------------------------------------ the parser

@pytest.mark.parametrize("text, expected", [
    ("section 420 IPC", [("IPC", "420")]),
    ("IPC 420", [("IPC", "420")]),
    ("420 IPC", [("IPC", "420")]),
    ("S. 420 of the Indian Penal Code", [("IPC", "420")]),
    ("u/s 420 IPC", [("IPC", "420")]),
    ("Sec. 302/34 IPC", [("IPC", "302"), ("IPC", "34")]),
    ("sections 302 and 201 IPC", [("IPC", "302"), ("IPC", "201")]),
    ("302 r/w 34 IPC", [("IPC", "302"), ("IPC", "34")]),
    ("Section 438 CrPC", [("CrPC", "438")]),
    ("Cr.P.C. 438", [("CrPC", "438")]),
    ("Section 65B of the Evidence Act", [("IEA", "65B")]),
    ("धारा 420 आईपीसी", [("IPC", "420")]),
    ("dhara 420 IPC", [("IPC", "420")]),
    ("a 498A complaint", [("IPC", "498A")]),
    ("304B dowry death", [("IPC", "304B")]),
    ("65B certificate", [("IEA", "65B")]),
    ("bail u/s 438 Cr.P.C. in a 420 IPC case, again 420 IPC", [("CrPC", "438"), ("IPC", "420")]),
    # numbers of a new code, an Article or a length of time next to an old code's name (review, 2026-12-02)
    ("Section 302 IPC, 103 BNS", [("IPC", "302")]),
    ("charged under 420 IPC, 2 years ago", [("IPC", "420")]),
    ("BNS 318 and 420 IPC", [("IPC", "420")]),
    ("Is it BNS 103 or 302 IPC?", [("IPC", "302")]),
    ("Article 21 and section 302 IPC", [("IPC", "302")]),
    ("Bharatiya Nyaya Sanhita, 2023 section 318 and 420 IPC", [("IPC", "420")]),
    ("IPC 420 3 years", [("IPC", "420")]),
    ("IPC 2 years", []),
    ("IPC 302 and 103 BNS", [("IPC", "302")]),
    ("IPC, section 420", [("IPC", "420")]),
    ("BSA 65B", []),
    ("section 302", []),
    ("section 103 of the BNS", []),
    ("Article 21", []),
    ("Section 3 of the Dowry Prohibition Act", []),
    ("The Indian Penal Code, 1860", []),
    (None, []),
])
def test_old_sections_in(text, expected):
    assert section_map.old_sections_in(text) == expected


def test_now_is_and_mapped_in(table):
    m = section_map.now_is("Indian Penal Code", "420")
    assert m == {"old_act": "The Indian Penal Code, 1860", "old_short": "IPC", "old_section": "420",
                 "new_act": "The Bharatiya Nyaya Sanhita, 2023", "new_short": "BNS", "new_section": "318",
                 "relation": "close", "confidence": 0.6931,
                 "note": "Section 420 of the Indian Penal Code, 1860 is now Section 318 of the Bharatiya Nyaya "
                         "Sanhita, 2023 (IPC–BNS comparison table: close match)."}
    for title in ("The Indian Penal Code, 1860", "IPC", "I.P.C."):
        assert section_map.now_is(title, "302")["new_section"] == "103"
    for title in ("Code of Criminal Procedure, 1973", "CrPC", "Cr.P.C."):
        assert section_map.now_is(title, "438")["new_short"] == "BNSS"
    for title in ("Indian Evidence Act", "Evidence Act", "The Indian Evidence Act, 1872"):
        assert section_map.now_is(title, "65-B")["new_section"] == "63"
    assert section_map.now_is("Bharatiya Nyaya Sanhita", "103") is None
    assert section_map.now_is("IPC", "377") is None                          # no row: say nothing
    assert section_map.now_is("Income-tax Act, 1961", "2") is None           # not held: not used
    assert [m["new_section"] for m in section_map.mapped_in("302/34 IPC and 377 IPC")] == ["103", "3"]


def test_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(section_map, "DB", tmp_path / "missing.db")
    section_map.reset()
    assert section_map.now_is("IPC", "420") is None and section_map.mapped_in("420 IPC") == []
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database at all" * 100)
    monkeypatch.setattr(section_map, "DB", broken)
    section_map.reset()
    assert section_map.now_is("IPC", "420") is None
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    monkeypatch.setattr(section_map, "DB", empty)
    section_map.reset()
    assert section_map.mapped_in("420 IPC") == [] and section_map.now_is(None, object()) is None
    section_map.reset()


REAL = [("IPC", "302", "103"), ("IPC", "420", "318"), ("IPC", "498A", "85"), ("IPC", "304B", "80"),
        ("IPC", "34", "3"), ("IPC", "120B", "61"), ("CrPC", "438", "482"), ("CrPC", "125", "144"),
        ("CrPC", "154", "173"), ("CrPC", "482", "528"), ("IEA", "65B", "63"), ("IEA", "27", "23")]


@pytest.mark.skipif(not section_map.DB.is_file(), reason="the real judgment database is not here")
def test_spot_checks_on_the_real_table():
    section_map.reset()
    if not section_map._load():
        pytest.skip("the real database has no section map")
    for code, old, new in REAL:
        assert section_map.now_is(code, old)["new_section"] == new, (code, old)
    assert section_map.now_is("IEA", "27")["relation"] == "weak"
    for code, old in (("IPC", "124A"), ("IPC", "377"), ("IPC", "497"), ("CrPC", "41A"), ("CrPC", "436A")):
        assert section_map.now_is(code, old) is None
    section_map.reset()


# ------------------------------------------------------------------ Nexus: the pinned search phrase

def test_nexus_pins_strong_rows_only(table):
    assert jallad_brain.new_section_pins("What is the punishment under section 420 IPC now?") == ["Section 318 BNS"]
    assert jallad_brain.new_section_pins("302/34 IPC, 438 CrPC") == ["Section 103 BNS", "Section 3 BNS",
                                                                    "Section 482 BNSS"]
    assert jallad_brain.new_section_pins("Section 27 of the Evidence Act") == []          # weak: not pinned
    assert jallad_brain.new_section_pins("420 IPC", "... Section 318 BNS") == []         # already there


def test_understand_keeps_the_old_section_and_adds_the_new(table, monkeypatch):
    monkeypatch.setattr(jallad_brain, "ask_model", lambda *a, **k: None)      # no model: searched as typed
    out = jallad_brain.understand({"facts": ["What is the punishment under section 420 IPC now?"]}, [])
    assert "section 420 IPC" in out["question"] and out["question"].endswith("(Section 318 BNS)")


# ------------------------------------------------------------------ Scribe

def _fact(notes):
    return {"summary": "x", "quote": "x", "source": "The Bharatiya Nyaya Sanhita, 2023, section 318",
            "heading": "", "type": "law", "notes": notes}


def test_cautions_with_both_prefixes():
    checked = {"conditions": False, "may_not_answer": False}
    used = [_fact([f"NOW: Section {n} note." for n in (1, 2, 3, 4)] + ["NOW: Section 1 note."]),
            _fact(["LATER JUDGMENTS: A v B was overruled.", "LATER JUDGMENTS: C v D was doubted.",
                   "LATER JUDGMENTS: E v F was overruled.", "other note"])]
    out = answer_writer.cautions({"warnings": []}, checked, used)
    old = [c for c in out if c.startswith("Old section numbers: ")]
    assert old == ["Old section numbers: Section 1 note.", "Old section numbers: Section 2 note.",
                   "Old section numbers: Section 3 note."]
    later = [c for c in out if c.startswith("A judgment used here was later ")]
    assert later == ["A judgment used here was later overruled or changed: A v B was overruled. Check it before "
                     "relying on it.", "A judgment used here was later questioned by the Supreme Court or sent to a "
                     "larger bench: C v D was doubted. Check it before relying on it."]
    assert out[-1] == answer_writer.DISCLAIMER


def test_later_judgment_wording_follows_the_standing_list(monkeypatch):
    standing = types.ModuleType("judgment_standing")
    standing.case_id_of = lambda f: "sc:" + f[:-4]
    standing.standing_of = lambda cid: {"said": "doubted"} if cid == "sc:2001_1_1_1_EN" else {"said": "overruled"}
    monkeypatch.setitem(sys.modules, "judgment_standing", standing)
    fact = {**_fact(["LATER JUDGMENTS: Machhi Singh: its correctness was considered later."]),
            "source": "2001_1_1_1_EN.pdf (Machhi Singh v State of Punjab)", "type": "judgment"}
    out = answer_writer.cautions({"warnings": []}, {"conditions": False, "may_not_answer": False}, [fact])
    assert any(c.startswith("A judgment used here was later questioned by the Supreme Court or sent to a larger bench: "
                            "Machhi Singh") for c in out)
    fact["source"] = "2002_1_1_1_EN.pdf (X v Y)"
    out = answer_writer.cautions({"warnings": []}, {"conditions": False, "may_not_answer": False}, [fact])
    assert any(c.startswith("A judgment used here was later overruled or changed: Machhi Singh") for c in out)


def test_short_answer_leads_with_the_table_sentence(table, monkeypatch):
    point = {"title": "Cheating", "text": "Cheating is punished with prison of up to three years.",
             "source": "Bharatiya Nyaya Sanhita, 2023 — Section 318", "quote": "q"}
    fact = _fact([])
    monkeypatch.setattr(answer_writer, "view", lambda s: {"points": [], "figures": [], "conditions": False,
                                                          "may_not_answer": False})
    monkeypatch.setattr(answer_writer, "facts_of", lambda c, *_: [fact])
    monkeypatch.setattr(answer_writer, "one_point", lambda f: (point["title"], point["text"], False))
    monkeypatch.setattr(answer_writer, "short_answer", lambda *a: (point["text"], False, "model"))
    monkeypatch.setattr(answer_writer, "answers_question", lambda *a: True)
    case = {"facts": ["What is section 420 IPC now?"], "question": "What is section 420 IPC now? (Section 318 BNS)",
            "understood": "What is section 420 IPC now?"}
    written = answer_writer.rewrite({"case_file": case, "warnings": []})
    assert written["short"].startswith("Section 420 of the Indian Penal Code, 1860 is now Section 318 of the "
                                       "Bharatiya Nyaya Sanhita, 2023. Cheating is punished")
    assert "The section is" not in written["short"]
    assert written["important"].count("Old section numbers: Section 420 of the Indian Penal Code, 1860 is now Section "
                                      "318 of the Bharatiya Nyaya Sanhita, 2023 (IPC–BNS comparison table: close "
                                      "match).") == 1             # the leading sentence names its source
    point["source"] = "Indian Penal Code, 1860 — Section 420"        # the old section named: not repeated either
    written = answer_writer.rewrite({"case_file": case, "warnings": []})
    assert written["short"].startswith("Section 420 of the Indian Penal Code") and "The section is" not in written["short"]
    case = {**case, "facts": ["Which section deals with cheating?"], "understood": "Which section deals with cheating?",
            "question": "Which section deals with cheating?"}
    point["source"] = "Bharatiya Nyaya Sanhita, 2023 — Section 318"   # no old section named: the existing lead stays
    written = answer_writer.rewrite({"case_file": case, "warnings": []})
    assert written["short"].startswith("The section is Bharatiya Nyaya Sanhita, 2023 — Section 318.")


def test_table_only_answer_when_no_point_passed(table, monkeypatch):
    monkeypatch.setattr(answer_writer, "view", lambda s: {"points": [], "figures": []})
    monkeypatch.setattr(answer_writer, "facts_of", lambda c, *_: [])
    monkeypatch.setattr(answer_writer, "checking_was_down", lambda s: False)
    ask = {"facts": ["Which section of the BNS is 420 IPC now?"], "question": "Which section of the BNS is 420 IPC now?"}
    written = answer_writer.rewrite({"case_file": ask})
    assert written["short"] == ("Section 420 of the Indian Penal Code, 1860 is now Section 318 of the Bharatiya "
                                "Nyaya Sanhita, 2023.")
    assert written["important"][0] == answer_writer.TABLE_ONLY and written["table_only"] == "no checked point"
    assert "withheld" not in written
    weak = {"facts": ["Which section is section 27 of the Evidence Act now?"], "question": "x"}
    assert answer_writer.rewrite({"case_file": weak})["short"] == answer_writer.NOTHING       # weak: still refused
    for asked in ("What is the punishment for 420 IPC?", "What is the punishment under section 420 IPC now?"):
        other = {"facts": [asked], "question": asked}
        assert answer_writer.rewrite({"case_file": other})["short"] == answer_writer.NOTHING  # asks more than the number


# ------------------------------------------------------------------ the Sources view

def test_sources_notes(table, monkeypatch):
    standing = types.ModuleType("judgment_standing")
    standing.case_id_of = lambda source_file: source_file
    standing.standing_of = lambda case_id: {"note": "Overruled by X v Y (2020)."} if case_id == "old.pdf" else None
    monkeypatch.setitem(sys.modules, "judgment_standing", standing)
    state = {"legal_result": {"hits": [
        {"origin": "pdf", "act": "The Indian Penal Code, 1860", "section": "420", "text": "Whoever cheats ...",
         "exact_reference": True, "score": 1},
        {"origin": "pdf", "act": "The Indian Penal Code, 1860", "section": "377", "text": "Whoever has ...", "score": 0.5},
        {"origin": "pdf", "act": "The Indian Evidence Act, 1872", "section": "27", "text": "Provided that ...", "score": 0.4},
        {"origin": "pdf", "act": "The Bharatiya Nyaya Sanhita, 2023", "section": "318", "text": "Cheating.", "score": 0.9}]},
        "case_result": {"hits": [
            {"origin": "pdf", "title": "A v B", "text": "held ...", "source_file": "old.pdf", "score": 1},
            {"origin": "pdf", "title": "C v D", "text": "held ...", "source_file": "new.pdf", "score": 0.5}]}}
    view = sources_view.build(state)
    notes = {law["name"]: law["note"] for law in view["laws"]}
    assert notes["The Indian Penal Code, 1860, Section 420"] == (
        sources_view.REPLACED_NOTE + " Now: The Bharatiya Nyaya Sanhita, 2023, Section 318.")
    assert notes["The Indian Penal Code, 1860, Section 377"] == sources_view.REPLACED_NOTE      # no row: no claim
    assert notes["The Indian Evidence Act, 1872, Section 27"].endswith(
        "Now: The Bharatiya Sakshya Adhiniyam, 2023, Section 23 (only a weak match in the comparison table: check it).")
    assert notes["The Bharatiya Nyaya Sanhita, 2023, Section 318"] == ""
    cases = {c["name"]: c["note"] for c in view["cases"]}
    assert cases["A v B"] == "Later change: Overruled by X v Y (2020)." and cases["C v D"] == ""

    def broken(case_id):
        raise RuntimeError("standing list broken")
    standing.standing_of = broken
    assert all(c["note"] == "" for c in sources_view.build(state)["cases"])    # never fails the view


def test_chatbot_does_not_import_lexsentinel():
    import ast
    tree = ast.parse(open(section_map.__file__, encoding="utf-8").read())
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not any(name.split(".")[0] == "lexsentinel" for name in names)
