"""Insight's reading budget is an even split: short sources in full, the long ones share what is left equally.
(A score-priority split was tried on 2026-12-02 and reverted: blind grading showed it harmed answers.)
Offline: no model, no library.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_fair_shares_priority.py -q -p no:cacheprovider
"""
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in [ROOT, ROOT / "core", *(d for d in (ROOT / "agents").iterdir() if d.is_dir())]:
    sys.path.insert(0, str(p))
sys.dont_write_bytecode = True

import analysis            # noqa: E402


def test_no_priority_path():
    assert list(inspect.signature(analysis.fair_shares).parameters) == ["lengths", "budget", "most"]


def test_long_sources_share_evenly():
    assert analysis.fair_shares([3000, 3000], 4000, 6000) == [2000, 2000]


def test_short_sources_are_never_cut():
    rooms = analysis.fair_shares([200, 5000, 150], 2000, 1600)
    assert rooms[0] == 200 and rooms[2] == 150 and rooms[1] == 1600


def test_each_source_capped_and_budget_kept():
    rooms = analysis.fair_shares([9000] * 8, 7000, 1600)
    assert rooms == [875] * 8 and sum(rooms) <= 7000
