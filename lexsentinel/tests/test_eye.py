"""The Eye on India Code: discovery only. Real pages captured 2026-12-01 (fixtures/indiacode) and simulated responses."""
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from lexsentinel import config, eye, store
from lexsentinel.sources import base
from lexsentinel.sources.base import LiveTransport, NotPermitted, RetrievalFailed

FIXTURES = Path(__file__).parent / "fixtures" / "indiacode"


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "saved_pages"
    shutil.copytree(FIXTURES, folder)
    return folder


def items(paths):
    db = store.open_db(paths)
    rows = {r["title"] or r["item_id"]: dict(r) for r in db.execute("SELECT * FROM lexsentinel_source_items")}
    db.close()
    return rows


def library_state(paths):
    digest = hashlib.sha256()
    for f in sorted(Path(paths.acts_dir).rglob("*")) + sorted(Path(paths.old_judgments).rglob("*")):
        if f.is_file() and not f.name.startswith(".lock"):   # the library's own lock file
            digest.update(f.name.encode() + f.read_bytes())
    db = sqlite3.connect(paths.judgments_db)
    for table in ("cases", "chunks", "bundles"):
        digest.update(repr(db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()).encode())
    db.close()
    return digest.hexdigest()


@pytest.fixture(autouse=True)
def test_library_copy_date(monkeypatch):
    """The test library's Act copies were taken on 2026-06-01 (the real library's date is in source_policy.json)."""
    real = config.policy()
    monkeypatch.setattr(eye.config, "policy", lambda: {**real, "library": {"acts_obtained": "2026-06-01"}})


def test_discovery_from_real_india_code_pages(paths, pages):
    result = eye.scan(paths, "indiacode", pages)
    assert result["outcome"] == "finished"
    found = items(paths)
    bankers = found["The Bankers' Books Evidence Act, 2026"]
    assert bankers["classification"] == "new"                                  # the library holds only the 1891 Act
    assert "1891" in bankers["evidence"]
    assert bankers["url"].startswith("https://indiacode.gov.in/") and bankers["url"].endswith("3dbdd310-11a1-44e3-861e-84e3487a4385")
    assert (bankers["act_number"], bankers["enacted"], bankers["published"]) == ("15", "13-08-2026", "13-08-2026")
    assert (bankers["file_name"], bankers["file_size"]) == ("A2026-15.pdf", "356.21 KB")
    assert "Ministry of Finance" in bankers["evidence"]
    motor = found["The Motor Vehicles Act, 1988"]                              # held; India Code changed it after our copy
    assert motor["classification"] == "potential_amendment" and motor["library_doc"] == "act:The_Motor_Vehicles_Act,_1988_EN.pdf"
    assert "2026-08-20" in motor["evidence"]                                    # title comes before its date on the page
    kerala = found["The Kerala (Alteration of Name) Act, 2026"]
    assert kerala["classification"] == "new" and kerala["url"].endswith("/act/4d3bfe6b-a872-47d8-a0d5-1b3d437b81be")
    tribunals = [r for r in found.values() if r["title"] == "The Tribunals Reforms Act, 2026"]
    assert len(tribunals) == 1 and tribunals[0]["updated"] == "Sep 1, 2026" and tribunals[0]["act_number"] == "17"  # two pages, one Act
    assert result["observed"] == len(found) and result["observed"] >= 25


def test_nothing_reaches_the_library(paths, pages):
    before = library_state(paths)
    eye.scan(paths, "indiacode", pages)
    eye.scan(paths, "indiacode", pages)
    assert library_state(paths) == before
    db = store.open_db(paths)
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_collection").fetchone()[0] == 0     # nothing is collected by itself
    db.close()
    source = Path(eye.__file__).read_text(encoding="utf-8")
    assert "import ingest" not in source and "from . import ingest" not in source and "legal-rag" not in source


def test_repeated_scans_add_nothing(paths, pages):
    eye.scan(paths, "indiacode", pages)
    first = items(paths)
    db = store.open_db(paths)
    history = db.execute("SELECT COUNT(*) FROM lexsentinel_history WHERE entity='source_item'").fetchone()[0]
    db.close()
    eye.scan(paths, "indiacode", pages)
    again = items(paths)
    assert {k: (v["classification"], v["first_seen"], v["last_changed"]) for k, v in again.items()} == \
           {k: (v["classification"], v["first_seen"], v["last_changed"]) for k, v in first.items()}
    db = store.open_db(paths)
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_history WHERE entity='source_item'").fetchone()[0] == history
    db.close()


def test_incremental_scan_skips_pages_already_read(paths, pages):
    eye.scan(paths, "indiacode", pages)
    second = eye.scan(paths, "indiacode", pages, incremental=True)
    assert second["pages_skipped_unchanged"] == 3 and second.get("observed", 0) == 0
    (pages / "central_laws_newest.txt").write_text((pages / "central_laws_newest.txt").read_text(encoding="utf-8")
                                                   .replace("14-08-2026", "15-08-2026"), encoding="utf-8")
    third = eye.scan(paths, "indiacode", pages, incremental=True)
    assert third["pages_skipped_unchanged"] == 2 and third["observed"] == 10


def test_a_changed_official_file_is_a_potential_amendment(paths, pages):
    eye.scan(paths, "indiacode", pages)
    item = pages / "item_bankers_books_2026.txt"
    item.write_text(item.read_text(encoding="utf-8").replace("356.21 KB", "361.80 KB"), encoding="utf-8")
    eye.scan(paths, "indiacode", pages)
    bankers = items(paths)["The Bankers' Books Evidence Act, 2026"]
    assert bankers["file_size"] == "361.80 KB" and bankers["last_changed"] >= bankers["first_seen"]
    db = store.open_db(paths)
    line = db.execute("SELECT old, new FROM lexsentinel_history WHERE entity='source_item' AND field='file_size'").fetchone()
    assert tuple(line) == ("356.21 KB", "361.80 KB")
    db.close()


def test_file_hash_decides_unchanged_or_changed(paths, tmp_path):
    folder = tmp_path / "saved_pdf"
    folder.mkdir()
    pdf = folder / "A1988-59.pdf"
    pdf.write_bytes(b"%PDF the same bytes as the library copy")
    (folder / "item.txt").write_text(
        "Captured 2026-12-01 13:00 from https://indiacode.gov.in/items/11111111-1111-1111-1111-111111111111\n"
        "The Motor Vehicles Act, 1988 Section View Document A1988-59.pdf 2.1 MB View Item Metadata Field Value Act Year 1988 "
        "Enact Date 14-10-1988 Act Number 59 Ministry Name Ministry of Road Transport Jurisdiction CENTRAL "
        "Title: The Motor Vehicles Act, 1988 Long Title An Act to consolidate", encoding="utf-8")
    docs = Path(paths.acts_dir) / "documents" / "documents.jsonl"           # the library copy has these very bytes
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    docs.write_text(docs.read_text(encoding="utf-8").replace("sha-The_Motor_Vehicles_Act,_1988_EN.pdf", digest), encoding="utf-8")
    eye.scan(paths, "indiacode", folder)
    assert items(paths)["The Motor Vehicles Act, 1988"]["classification"] == "unchanged"
    pdf.write_bytes(b"%PDF amended text")
    eye.scan(paths, "indiacode", folder)
    row = items(paths)["The Motor Vehicles Act, 1988"]
    assert row["classification"] == "potential_amendment" and "differs" in row["evidence"]


def test_duplicates_unclear_identity_and_unreadable_pages(paths, tmp_path):
    folder = tmp_path / "odd"
    folder.mkdir()
    (folder / "list.txt").write_text(
        "Act Number Act Enactment Date 5 The Example Act, 2026 01-01-2026 6 The Example Act, 2026 02-01-2026\n"
        "LINKS /act/aaaaaaaa-0000-0000-0000-000000000001 The Example Act, 2026\n", encoding="utf-8")
    (folder / "item.txt").write_text("Item Metadata Field Value Act Number 9 Title: Long Title An Act", encoding="utf-8")
    (folder / "garbage.txt").write_text("Service unavailable. Please try again later.", encoding="utf-8")
    (folder / "list2.txt").write_text("Act Number Act Enactment Date 7 The Example Act, 2026 03-01-2026\n"
                                      "LINKS /act/bbbbbbbb-0000-0000-0000-000000000002 The Example Act, 2026\n", encoding="utf-8")
    result = eye.scan(paths, "indiacode", folder)
    assert result["possible_duplicate"] == 2                                    # two ids, one title and year
    assert result["uncertain_identity"] == 1
    assert result["source_retrieval_failure"] == 1
    assert "garbage.txt" in json.dumps([r["evidence"] for r in items(paths).values()])


def test_live_access_is_refused_without_permission(paths):
    assert config.policy()["sources"]["indiacode"]["automated_access_permitted"] is False
    with pytest.raises(NotPermitted, match="Terms of Use|not permitted"):
        LiveTransport("indiacode", fetch=lambda url, timeout: "")
    result = eye.scan(paths, "indiacode", snapshots=None, live_fetch=lambda url, timeout: "")
    assert result["outcome"] == "refused"
    assert items(paths)["source:indiacode"]["classification"] == "source_retrieval_failure"


@pytest.fixture
def permitted(monkeypatch):
    rules = {"sources": {"indiacode": {"hosts": ["indiacode.gov.in"], "automated_access_permitted": True,
                                       "permission_reference": "test only", "min_seconds_between_requests": 10,
                                       "timeout_seconds": 7, "retries": 2, "max_pages_per_scan": 4}}}
    monkeypatch.setattr(base.config, "policy", lambda: rules)


def test_near_title_is_uncertain_not_new(paths, tmp_path):
    folder = tmp_path / "near"
    folder.mkdir()
    (folder / "list.txt").write_text("Act Number Act Enactment Date 59 The Motor Vehicle Act, 1988 14-10-1988\n", encoding="utf-8")
    eye.scan(paths, "indiacode", folder)
    row = items(paths)["The Motor Vehicle Act, 1988"]
    assert row["classification"] == "uncertain_identity" and row["library_doc"] == "act:The_Motor_Vehicles_Act,_1988_EN.pdf"


def test_live_rules_rate_limit_retry_timeout_and_official_host(permitted):
    now, waits, calls = [0.0], [], []

    def sleep(seconds):
        waits.append(round(seconds, 1))
        now[0] += seconds

    def flaky(url, timeout):
        calls.append(timeout)
        now[0] += 1
        if len(calls) < 3:
            raise TimeoutError("timed out")
        return "page"

    live = LiveTransport("indiacode", flaky, clock=lambda: now[0], sleep=sleep)
    assert live.get("https://indiacode.gov.in/home") == "page"                  # two failures, then it worked
    assert calls == [7, 7, 7]                                                    # every request has the timeout
    assert waits == [19.0, 39.0]                                                 # 10 s gap, doubled on each retry (minus time spent)
    with pytest.raises(NotPermitted, match="not an official host"):
        live.get("https://indiacode.example.com/home")
    live.get("https://indiacode.gov.in/a")
    with pytest.raises(NotPermitted, match="page limit"):
        live.get("https://indiacode.gov.in/b")


def test_live_failure_after_retries_is_reported(permitted):
    live = LiveTransport("indiacode", lambda url, timeout: (_ for _ in ()).throw(ConnectionError("down")),
                         clock=lambda: 0.0, sleep=lambda s: None)
    with pytest.raises(RetrievalFailed, match="down"):
        live.get("https://indiacode.gov.in/home")
    assert live.requests == 3


def test_a_person_reviews_a_finding_and_a_model_cannot(paths, pages, capsys):
    from lexsentinel import cli
    eye.scan(paths, "indiacode", pages)
    item = "3dbdd310-11a1-44e3-861e-84e3487a4385"
    assert cli.main(["eye", "review", item, "confirmed", "--by", "ai:qwen"], paths=paths) == 2
    assert cli.main(["eye", "review", item, "confirmed", "--by", "Asha"], paths=paths) == 0
    db = store.open_db(paths)
    assert db.execute("SELECT review FROM lexsentinel_source_items WHERE item_id=?", (item,)).fetchone()[0] == "confirmed"
    assert db.execute("SELECT actor FROM lexsentinel_history WHERE field='review'").fetchone()[0] == "Asha"
    db.close()


def test_scan_only_when_due(paths, pages, capsys):
    from lexsentinel import cli
    assert eye.due(paths, "indiacode")                                          # never scanned
    eye.scan(paths, "indiacode", pages)
    assert not eye.due(paths, "indiacode")                                      # 7 days not yet passed
    assert cli.main(["eye", "scan", "--snapshots", str(pages), "--if-due"], paths=paths) == 0
    assert '"not due"' in capsys.readouterr().out
