"""eval_rag/agent_blame.py names the first agent where an expected source was lost. Offline: fake result entries."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval_rag"))
import agent_blame  # noqa: E402

ITEMS = {
    "T01": {"id": "T01", "q": "Does a daughter get a share in Hindu joint family property?",
            "law": [("Hindu Succession", ["6"])], "cases": [], "key": r"coparcener", "allow": []},
    "T02": {"id": "T02", "q": "Can the police arrest a woman at night?",
            "law": [("Bharatiya Nagarik Suraksha Sanhita", ["43"])], "cases": [], "key": r"sunset", "allow": []},
}

LOST_AT_LEXSCAN = {
    "id": "T01", "search_text": "daughter share Hindu joint family property (Hindu succession, coparcenary)",
    "law_found": False, "law_cited": False, "case_found": True, "case_cited": True, "key": False,
    "law_hits": ["The Hindu Marriage Act, 1955, section 13 [0.51]", "The Special Marriage Act, 1954, section 23 [0.40]"],
    "case_hits": [], "law_points": [], "case_points": [], "rejected": [], "objected": [],
    "written": "SHORT ANSWER\nI could not find the law.", "withheld": None, "evidence_dropped": 0,
}

REFUSED_BY_SCRIBE = {
    "id": "T02", "search_text": "arrest of woman at night", "law_found": True, "law_cited": True,
    "law_shown": True, "case_found": True, "case_cited": True, "key": False,
    "law_hits": ["The Bharatiya Nagarik Suraksha Sanhita, 2023, section 43 [0.93]"], "case_hits": [],
    "law_points": [{"source": "The Bharatiya Nagarik Suraksha Sanhita, 2023, section 43",
                    "summary": "No woman shall be arrested after sunset and before sunrise.", "quote": "after sunset"}],
    "case_points": [], "rejected": [], "objected": [],
    "written": "I cannot give a reliable answer.", "withheld": "the checked points do not answer the question",
    "evidence_dropped": 0,
}


def test_lost_at_lexscan_shows_what_came_back():
    agent, verdict, evidence = agent_blame.blame(LOST_AT_LEXSCAN, ITEMS["T01"])
    assert agent == "LexScan"
    assert verdict == "LexScan: right section not found"
    assert "Hindu Marriage Act, 1955, section 13" in evidence and "Special Marriage" in evidence


def test_wrong_search_words_blame_nexus_first():
    entry = dict(LOST_AT_LEXSCAN, search_text="family property share")
    assert agent_blame.blame(entry, ITEMS["T01"])[0] == "Nexus"


def test_refused_by_scribe_although_points_passed():
    agent, verdict, evidence = agent_blame.blame(REFUSED_BY_SCRIBE, ITEMS["T02"])
    assert agent == "Scribe"
    assert verdict.startswith("Scribe refused: the checked points do not answer")
    assert "1 point(s) had passed" in evidence


def test_report_writes_blame_file_with_summary(tmp_path):
    path = tmp_path / "holdout_test.json"
    path.write_text(json.dumps([LOST_AT_LEXSCAN, REFUSED_BY_SCRIBE]), encoding="utf-8")
    counts, rows, out = agent_blame.report(path, ITEMS, answer_key={})
    assert out == tmp_path / "holdout_test.blame.md"
    assert counts["LexScan"] == 1 and counts["Scribe"] == 1
    text = out.read_text(encoding="utf-8")
    assert "| T01 | LexScan: right section not found (LexScan) |" in text
    assert "| LexScan | 1 |" in text and "| Scribe | 1 |" in text
