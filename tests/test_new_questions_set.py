"""The NEW benchmark set (eval_rag/questions.py, read from library/incoming_2026-12-02/9_new_test_questions).

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_new_questions_set.py -q -p no:cacheprovider

Offline: reads only the question file. No Ollama, no model, no library search.
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval_rag"))
sys.dont_write_bytecode = True

import questions                 # noqa: E402

pytestmark = pytest.mark.skipif(not questions.NEW_FILE.is_file(), reason="new_questions.jsonl not on this computer")


def records():
    return [json.loads(l) for l in questions.NEW_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_loads_enough_questions_with_unique_ids():
    new = questions.NEW
    assert len(new) >= 60
    ids = [q["id"] for q in new]
    assert len(ids) == len(set(ids))
    others = {q["id"] for q in questions.DEV + questions.HOLDOUT + questions.LAY + questions.AREAS + questions.OLDSEC}
    assert not set(ids) & others
    assert all(re.fullmatch(r"N\d{2}", i) for i in ids)


def test_every_record_is_loaded_or_excluded_with_a_reason():
    loaded = {q["source_id"] for q in questions.NEW}
    for rec in records():
        assert (rec["id"] in loaded) != (rec["id"] in questions.NEW_EXCLUDED), rec["id"]
    assert all(reason.strip() for reason in questions.NEW_EXCLUDED.values())


def test_fields_and_regexes():
    for q in questions.NEW:
        assert q["q"].strip() and isinstance(q["allow"], list)
        for act, sections in q["law"]:
            assert act and sections and all(re.fullmatch(r"\d+[A-Z]*", s) for s in sections), (q["id"], act)
        for rx in q["cases"] + [q["key"]]:
            re.compile(rx, re.IGNORECASE)


def test_no_key_matches_its_own_question():
    for q in questions.NEW:
        assert not re.search(q["key"], q["q"], re.IGNORECASE), q["id"]


def test_case_regexes_match_the_library_titles():
    by_id = {r["id"]: r for r in records()}
    for q in questions.NEW:
        rec = by_id[q["source_id"]]
        titles = questions._new_judgment_titles(rec)
        if rec.get("cases"):
            assert q["cases"], q["id"]
        for title in titles:
            assert any(re.search(rx, title, re.IGNORECASE) for rx in q["cases"]), (q["id"], title)


def test_provision_parsing():
    assert questions._new_acts("BNS 2023 ss.115, 117, 118") == [(questions.BNS, ["115", "117", "118"])]
    assert questions._new_acts("Constitution of India Arts. 12, 226") == [(questions.CONST, ["12", "226"])]
    assert questions._new_acts("IPC s.304B / Evidence Act s.113B for pre-1 July 2024 deaths") == [
        ("Indian Penal Code", ["304B"]), ("Indian Evidence Act", ["113B"])]
    assert questions._new_acts("Limitation Act 1963 s.27, Schedule Art. 65") == [("Limitation Act, 1963", ["27"])]
    assert questions._new_acts("Registration Act 1908 ss.17(1A), 49") == [("Registration Act, 1908", ["17", "49"])]
    assert questions._new_acts("Noise Pollution (Regulation and Control) Rules 2000")[0][1] == []
