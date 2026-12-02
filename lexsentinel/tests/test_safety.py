"""The rules that keep the chatbot and the library safe: review, ingestion, the model, signals, isolation."""
import json
import re
import sqlite3
import types
from pathlib import Path

import pytest

from lexsentinel import assist, collection, config, ingest, signals, store, team, verify
from lexsentinel.collection import NotAllowed

ROOT = Path(config.ROOT)
OFFICIAL = "https://www.indiacode.nic.in/handle/123/act.pdf"


@pytest.fixture
def ready(paths):
    team.run(paths, workers=1)
    db = store.open_db(paths)
    yield db, paths
    db.close()


@pytest.fixture
def lawyer_queue(tmp_path, monkeypatch):
    """The chatbot's real review_queue module, pointed at a temp folder so no real ticket is touched."""
    queue = collection.review_queue()
    monkeypatch.setattr(queue, "QUEUE", tmp_path / "review_queue")
    return queue


JUDGMENT_TEXT = ("REPORTABLE IN THE SUPREME COURT OF INDIA CRIMINAL APPELLATE JURISDICTION KALYAN CHANDRA SARKAR ... Appellant "
                 "VERSUS RAJESH RANJAN ALIAS PAPPU YADAV AND ANR. ... Respondents JUDGMENT " + "The application for bail is considered. " * 40)
IPC_TEXT = ("THE INDIAN PENAL CODE ACT NO. 45 OF 1860 [6th October, 1860.] WHEREAS it is expedient to provide a general Penal Code "
            "for India; It is enacted as follows: 1. Title and extent of operation of the Code. This Act shall be called the "
            "Indian Penal Code. BE it enacted by Parliament as follows. " + "Every person shall be liable to punishment. " * 40)


def make_pdf(path, text):
    """A small real PDF with a text layer, as an official copy would have."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(36, 36, 560, 800), text, fontsize=8)
    doc.save(path)
    doc.close()
    return path


def gap_of(db, authority):
    return db.execute("SELECT gap_id FROM lexsentinel_gaps WHERE authority_id=?", (authority,)).fetchone()[0]


def staged_item(db, tmp_path):
    file = make_pdf(tmp_path / "judgment.pdf", JUDGMENT_TEXT)
    item = collection.add_source(db, gap_of(db, "scc|2004|7||528"), OFFICIAL, "Asha")
    collection.advance(db, item, "retrieved", "Asha", file=file)
    assert verify.check(db, item)["outcome"] == "pass"
    collection.advance(db, item, "verified", "Asha", note="same text as the court's site; fingerprint recorded")
    collection.advance(db, item, "staged", "Asha", file=file)
    return item, file


def test_only_official_sources_and_real_gaps_can_be_collected(ready, tmp_path):
    db, _ = ready
    assert collection.classify("https://indiankanoon.org/doc/1/") == ("indiankanoon.org", "discovery_only")
    assert collection.classify("http://example.com/a.pdf")[1] == "unknown"
    assert collection.classify(OFFICIAL)[1] == "official" and collection.classify("https://main.sci.gov.in/x")[1] == "official"
    hint = collection.add_source(db, gap_of(db, "scc|2004|7||528"), "https://indiankanoon.org/doc/1/", "Asha")
    file = tmp_path / "copy.pdf"
    file.write_bytes(b"unofficial copy")
    with pytest.raises(NotAllowed, match="not an official source"):                        # stays a hint for ever
        collection.advance(db, hint, "retrieved", "Asha", file=file)
    with pytest.raises(NotAllowed, match="potentially missing"):                           # an unclear reference is not a gap to fill
        collection.add_source(db, gap_of(db, "scc|1999|5||77"), OFFICIAL, "Asha")
    with pytest.raises(NotAllowed):
        collection.classify("ftp://indiacode.nic.in/a.pdf")


def test_no_stage_can_be_skipped_and_a_model_cannot_certify(ready, tmp_path):
    db, _ = ready
    file = make_pdf(tmp_path / "judgment.pdf", JUDGMENT_TEXT)
    item = collection.add_source(db, gap_of(db, "scc|2004|7||528"), OFFICIAL, "Asha")
    for jump in ("verified", "staged", "approved", "ingested"):
        with pytest.raises(NotAllowed, match="can only move to 'retrieved'"):
            collection.advance(db, item, jump, "Asha", file=file, note="x")
    collection.advance(db, item, "retrieved", "fetcher", file=file)
    assert db.execute("SELECT sha256 FROM lexsentinel_collection WHERE item_id=?", (item,)).fetchone()[0] == collection.sha256(file)
    with pytest.raises(NotAllowed, match="must be done by a person"):
        collection.advance(db, item, "verified", "ai:qwen2.5:7b", note="looks official")
    with pytest.raises(NotAllowed, match="run the Verifier first"):
        collection.advance(db, item, "verified", "Asha", note="checked")
    verify.check(db, item)
    with pytest.raises(NotAllowed, match="needs the name"):
        collection.advance(db, item, "verified", "", note="checked")
    file.write_bytes(b"%PDF something else")                                               # the file changed after download
    with pytest.raises(NotAllowed, match="changed or gone"):
        collection.advance(db, item, "verified", "Asha", note="checked")
    assert db.execute("SELECT stage FROM lexsentinel_collection WHERE item_id=?", (item,)).fetchone()[0] == "retrieved"


def test_approval_is_the_chatbots_own_lawyer_queue(ready, tmp_path, lawyer_queue):
    db, _ = ready
    item, _ = staged_item(db, tmp_path)
    with pytest.raises(NotAllowed, match="review queue first"):
        collection.advance(db, item, "approved", "Asha", queue=lawyer_queue)
    ticket_id = collection.request_approval(db, item, "Asha", queue=lawyer_queue)
    ticket = lawyer_queue.load(ticket_id)
    assert ticket in lawyer_queue.waiting()                                                # it is on the lawyer page
    assert {"question", "understood", "reasons", "warnings", "answer", "created"} <= set(ticket)   # what the page shows
    with pytest.raises(NotAllowed, match="still waiting"):
        collection.advance(db, item, "approved", None, queue=lawyer_queue)
    decided = lawyer_queue.decide(ticket_id, True, "Checked against the court's copy.")    # the lawyer's own button
    assert decided["saved_for_reuse"] is False                                             # it is not a reusable answer
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    row = db.execute("SELECT stage, approved_by FROM lexsentinel_collection WHERE item_id=?", (item,)).fetchone()
    assert tuple(row) == ("approved", f"lawyer review ticket {ticket_id}")
    with pytest.raises(NotAllowed, match="does not hold this document yet"):               # approved is not ingested
        collection.advance(db, item, "ingested", "Asha")
    trail = [r[0] for r in db.execute("SELECT new FROM lexsentinel_history WHERE entity='collection' AND entity_id=? ORDER BY id", (str(item),))]
    assert trail == ["source_found", "retrieved", "pass", "verified", "staged", ticket_id, "approved", "post-ingestion fail"]


def test_a_rejected_ticket_rejects_the_document(ready, tmp_path, lawyer_queue):
    db, _ = ready
    item, _ = staged_item(db, tmp_path)
    ticket_id = collection.request_approval(db, item, "Asha", queue=lawyer_queue)
    lawyer_queue.decide(ticket_id, False, "Wrong judgment.")
    with pytest.raises(NotAllowed, match="did not approve"):
        collection.advance(db, item, "approved", None, queue=lawyer_queue)
    assert db.execute("SELECT stage FROM lexsentinel_collection WHERE item_id=?", (item,)).fetchone()[0] == "rejected"
    with pytest.raises(NotAllowed, match="only an approved item"):
        ingest.plan(db, item)


def test_approved_documents_enter_only_through_the_librarys_own_ingestion(ready, tmp_path, lawyer_queue):
    db, paths = ready
    item, file = staged_item(db, tmp_path)
    with pytest.raises(NotAllowed, match="only an approved item"):                         # unverified or unapproved: no way in
        ingest.plan(db, item, paths)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    steps = ingest.plan(db, item, paths)
    assert [c[-2:] for c in steps["commands"]] == [["judgments_aws/step2_judgments.py", "--all"], ["agents/casetrace/step3_judgment_search.py", "build"]]
    assert Path(steps["copy_to"]) == paths.judgment_pdfs / "judgment.pdf"                  # where step2_judgments.py reads from
    ran = []
    with pytest.raises(NotAllowed, match="stop the LexCrew app first"):
        ingest.run(db, item, paths, runner=lambda *a, **k: ran.append(a), running=lambda: True)
    assert not ran and not Path(steps["copy_to"]).exists()
    ingest.run(db, item, paths, runner=lambda command, **k: ran.append(command) or types.SimpleNamespace(returncode=0),
               running=lambda: False)
    assert ran == steps["commands"] and Path(steps["copy_to"]).read_bytes() == file.read_bytes()
    with pytest.raises(NotAllowed, match="does not hold this document yet"):               # running a command proves nothing:
        collection.advance(db, item, "ingested", "Asha")                                   # the library must be seen to hold it


def test_acts_go_through_legal_rag_ingest_and_index(ready, tmp_path, lawyer_queue):
    db, paths = ready
    file = make_pdf(tmp_path / "ipc.pdf", IPC_TEXT)
    item = collection.add_source(db, gap_of(db, "act|code penal|1860"), OFFICIAL, "Asha")
    collection.advance(db, item, "retrieved", "Asha", file=file)
    record = verify.check(db, item)
    assert record["outcome"] == "pass", record
    assert record["checks"]["identity"]["found"]["act_number"] == "45 of 1860"
    assert record["checks"]["dates"]["found"]["assent"] == "6 October 1860"
    assert record["checks"]["jurisdiction"]["found"].startswith("central")
    collection.advance(db, item, "verified", "Asha", note="India Code copy")
    collection.advance(db, item, "staged", "Asha", file=file)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    steps = ingest.plan(db, item, paths)
    assert [c[1:] for c in steps["commands"]] == [["ingest"], ["index", "--variant", "full"]]
    assert steps["commands"][0][0].endswith("legal-rag.exe") and Path(steps["copy_to"]).parent == paths.corpus_dir
    assert steps["environment"]["LEGAL_RAG_DATA_DIR"] == str(paths.acts_dir)
    # the file enters the library under the library's own naming, not its download name ("ipc.pdf")
    title = db.execute("SELECT title FROM lexsentinel_gaps WHERE gap_id=?", (gap_of(db, "act|code penal|1860"),)).fetchone()[0]
    assert Path(steps["copy_to"]).name == ingest.library_name(title) and Path(steps["copy_to"]).name.startswith("The_")
    assert ingest.library_name("Industrial Disputes Act, 1947") == "The_Industrial_Disputes_Act,_1947_EN.pdf"
    assert ingest.library_name("The Employees' State Insurance Act, 1948") == "The_Employees__State_Insurance_Act,_1948_EN.pdf"


def test_a_persons_no_stays_no(ready):
    db, paths = ready
    gap = gap_of(db, "scc|2004|7||528")
    with pytest.raises(NotAllowed):
        collection.dismiss(db, gap, "ai:helper", "not real")
    collection.dismiss(db, gap, "Asha", "a misprint for another case")
    db.close()
    team.run(paths, workers=1, force=True)
    db = store.open_db(paths)
    assert db.execute("SELECT state FROM lexsentinel_gaps WHERE gap_id=?", (gap,)).fetchone()[0] == "dismissed"
    db.close()


def test_the_model_only_suggests_and_its_absence_loses_nothing(ready):
    db, paths = ready
    before = db.execute("SELECT gap_id, status, state FROM lexsentinel_gaps ORDER BY 1").fetchall()
    asked = []
    down = assist.suggest(paths, ask=lambda *a: None)                                      # Ollama is not running
    assert down["suggested"] == 0 and down["model_unavailable"] >= 1
    waiting = db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE retries=1 AND next_retry_at IS NOT NULL AND suggestion IS NULL").fetchone()[0]
    assert waiting == down["model_unavailable"]
    db.execute("UPDATE lexsentinel_gaps SET next_retry_at=NULL")
    db.commit()
    up = assist.suggest(paths, ask=lambda agent, system, user, schema: asked.append((agent, user)) or {"choice": 1, "reason": "same parties"})
    assert up["suggested"] >= 1 and asked[0][0] == "SENTINEL" and "Candidates:" in asked[0][1]
    assert db.execute("SELECT gap_id, status, state FROM lexsentinel_gaps ORDER BY 1").fetchall() == before     # nothing was decided
    by = db.execute("SELECT actor FROM lexsentinel_history WHERE field='suggestion' LIMIT 1").fetchone()[0]
    assert by == "ai:test-model"


def test_the_chatbot_signal_keeps_only_the_name_of_a_law_and_never_fails(ready, tmp_path):
    db, paths = ready
    assert signals.record("NOT IN THE LAW LIBRARY: Section 302 (Indian Penal Code)", paths=paths)
    assert signals.record("Section 302 (Indian Penal Code)", paths=paths)
    assert not signals.record("my husband beats me, my phone is 9876543210, what do I do", paths=paths)
    assert not signals.record("x" * 500 + " Act", paths=paths)
    assert [tuple(r) for r in db.execute("SELECT reference, times FROM lexsentinel_signals")] == [("Section 302 (Indian Penal Code)", 2)]
    assert not signals.record("Section 1 of the Act", paths=config.Paths(judgments_db=tmp_path / "nothing.db"))
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"this is not a database")
    assert signals.record("Section 1 of the Act", paths=config.Paths(judgments_db=broken)) is False


def test_the_chatbot_does_not_depend_on_lexsentinel_and_no_second_store_is_used():
    chatbot = [p for p in list(ROOT.glob("*.py")) + list((ROOT / "core").glob("*.py")) + list((ROOT / "agents").glob("*/*.py"))
               + list((ROOT / "judgments_aws").glob("*.py")) + list((ROOT / "eval_rag").glob("*.py"))]
    assert len(chatbot) > 15
    for file in chatbot:
        assert not re.search(r"^\s*(from|import)\s+lexsentinel", file.read_text(encoding="utf-8", errors="ignore"), re.M), file.name
    banned = r"^\s*(from|import)\s+(chromadb|faiss|qdrant_client|sentence_transformers|torch|numpy|bm25s|lancedb)\b"
    for file in (ROOT / "lexsentinel").glob("*.py"):
        source = file.read_text(encoding="utf-8")
        assert not re.search(banned, source, re.M), f"{file.name} must not use a vector store or embedding model"
        assert "embed" not in source.replace("embedding", "").lower() or file.name in ("ingest.py", "store.py"), file.name
        for created in re.findall(r"sqlite3\.connect\((.*)", source):                      # only the library's database is opened
            assert "paths.db" in created or "mode=ro" in created, f"{file.name}: {created}"


def test_the_team_runs_on_the_chatbots_own_framework():
    graph = team.build()
    assert type(graph).__module__.startswith("langgraph")
    assert {"cataloguer_and_extractor", "gap_finder", "second_opinion", "health_analyst"} <= set(graph.get_graph().nodes)
    with pytest.raises(sqlite3.DatabaseError):
        connection = sqlite3.connect(":memory:")
        connection.set_authorizer(store._only_own_tables)
        connection.execute("CREATE TABLE anything_else(x)")


# ---- fixes from the independent audit (2026-12-01)

def test_a_dismissal_reason_survives_re_runs(ready):
    db, paths = ready
    gap = gap_of(db, "scc|2004|7||528")
    collection.dismiss(db, gap, "Asha", "misread: a High Court order")
    db.close()
    team.run(paths, workers=1, force=True)
    db = store.open_db(paths)
    assert tuple(db.execute("SELECT state, closed_reason FROM lexsentinel_gaps WHERE gap_id=?", (gap,)).fetchone()) == \
           ("dismissed", "misread: a High Court order")
    db.close()


def test_parallel_citations_from_a_later_document_are_kept():
    old = {"names": ["A", "B"], "cites": [{"key": "scc|2004|7||528"}]}
    merged = store.merge_detail(old, {"names": ["A", "B"], "cites": [{"key": "scc|2004|7||528"}, {"key": "air|2004|SC|1866"}]})
    assert [c["key"] for c in merged["cites"]] == ["scc|2004|7||528", "air|2004|SC|1866"]
    assert store.merge_detail(old, {"names": ["A", "B"], "cites": [{"key": "scc|2004|7||528"}]}) is None


def test_disguised_addresses_are_refused():
    for url in ("https://evil.com" + chr(92) + "@indiacode.nic.in/act.pdf", "https://user@indiacode.nic.in/x",
                "javascript:alert(1)", "https://indiacode.nic.in/a b.pdf", "https://indiacode.nic.in/a" + chr(10)):
        with pytest.raises(NotAllowed):
            collection.classify(url)


def test_an_approved_item_cannot_be_rejected_afterwards(ready, tmp_path, lawyer_queue):
    db, _ = ready
    item, _ = staged_item(db, tmp_path)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    with pytest.raises(NotAllowed, match="can no longer be rejected"):
        collection.reject(db, item, "Asha", "changed my mind")


def test_two_runs_cannot_overlap(paths):
    with store.run_lock(paths, "scan"):
        with pytest.raises(store.Busy):
            team.run(paths, workers=1)
    team.run(paths, workers=1)                                                     # free again afterwards


def test_a_file_swapped_after_verification_never_reaches_the_library(ready, tmp_path, lawyer_queue):
    db, paths = ready
    item, file = staged_item(db, tmp_path)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    ran = []
    original = collection.sha256

    def swap_then_hash(path):                                                      # the file changes between plan and copy
        if str(path).endswith("lexsentinel-part"):
            Path(path).write_bytes(b"%PDF something else")
        return original(path)

    import lexsentinel.ingest as ingest_module
    ingest_module.collection.sha256 = swap_then_hash
    try:
        with pytest.raises(NotAllowed, match="changed after it was verified"):
            ingest.run(db, item, paths, runner=lambda *a, **k: ran.append(a), running=lambda: False)
    finally:
        ingest_module.collection.sha256 = original
    assert not ran and not any(paths.judgment_pdfs.iterdir())


def test_a_failed_library_command_removes_the_added_file(ready, tmp_path, lawyer_queue):
    db, paths = ready
    item, _ = staged_item(db, tmp_path)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    with pytest.raises(NotAllowed, match="failed at"):
        ingest.run(db, item, paths, runner=lambda *a, **k: types.SimpleNamespace(returncode=1, stderr="boom"), running=lambda: False)
    assert not any(paths.judgment_pdfs.iterdir())
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_problems WHERE stage='ingest'").fetchone()[0] == 1


def test_a_decision_follows_the_judgment_when_its_id_changes(ready):
    """Audit M2: a gap dismissed under one citation keeps its 'no' when a parallel citation becomes the main id."""
    db, paths = ready
    old = gap_of(db, "scc|2004|7||528")
    collection.dismiss(db, old, "Asha", "not needed")
    db.close()
    library = sqlite3.connect(paths.judgments_db)                    # a new document prints the neutral citation beside it
    from lexsentinel.tests.conftest import add_case
    add_case(library, "sc:2021_1_1_5_EN", "P v. Q", "2021-01-05", None, "2021 INSC 5",
             ["Relying on Kalyan Chandra Sarkar v. Rajesh Ranjan, (2004) 7 SCC 528 : 2004 INSC 999 bail was refused."])
    library.commit()
    library.close()
    team.run(paths, workers=1)
    db = store.open_db(paths)
    states = {r[0]: r[1] for r in db.execute("SELECT authority_id, state FROM lexsentinel_gaps WHERE authority_id IN ('scc|2004|7||528','insc|2004|999')")}
    assert states == {"scc|2004|7||528": "dismissed", "insc|2004|999": "dismissed"}
    db.close()


def test_lexsentinel_and_the_librarys_own_indexing_never_overlap(paths):
    from legal_rag.shared.errors import LockHeldError
    from legal_rag.shared.locking import DataLock
    with DataLock(paths.acts_dir, owner="legal-rag index"):                         # the library is being re-indexed
        with pytest.raises(store.Busy, match="ingestion or indexing is running"):
            team.run(paths, workers=1)
    with store.run_lock(paths, "scan"):                                                # LexSentinel is writing
        with pytest.raises(LockHeldError):
            DataLock(paths.acts_dir, owner="legal-rag ingest").__enter__()
    assert not (Path(paths.db).with_name("lexsentinel.lock")).exists()



def test_the_verifier_blocks_bad_files_and_never_certifies_by_itself(ready, tmp_path):
    db, paths = ready
    junk = tmp_path / "junk.pdf"
    junk.write_bytes(b"%PDF-1.4 this is not really a pdf")
    item = collection.add_source(db, gap_of(db, "scc|2004|7||528"), OFFICIAL, "Asha")
    collection.advance(db, item, "retrieved", "Asha", file=junk)
    record = verify.check(db, item)
    assert record["outcome"] == "fail" and "readable" in record["failed"]
    with pytest.raises(NotAllowed, match="Verifier failed"):
        collection.advance(db, item, "verified", "Asha", note="looks fine to me")
    wrong = make_pdf(tmp_path / "other.pdf", "SOME OTHER PARTY v. UNION OF INDIA " + "Text of a different judgment. " * 40)
    other = collection.add_source(db, gap_of(db, "scc|2004|7||528"), OFFICIAL, "Asha")
    collection.advance(db, other, "retrieved", "Asha", file=wrong)
    assert verify.check(db, other)["outcome"] == "needs a person"              # identity unclear: a person decides
    assert db.execute("SELECT stage FROM lexsentinel_collection WHERE item_id=?", (other,)).fetchone()[0] == "retrieved"


def test_ingested_needs_the_library_to_really_hold_and_index_the_file(ready, tmp_path, lawyer_queue):
    db, paths = ready
    file = make_pdf(tmp_path / "ipc.pdf", IPC_TEXT)
    item = collection.add_source(db, gap_of(db, "act|code penal|1860"), OFFICIAL, "Asha")
    collection.advance(db, item, "retrieved", "Asha", file=file)
    verify.check(db, item)
    collection.advance(db, item, "verified", "Asha", note="India Code copy")
    collection.advance(db, item, "staged", "Asha", file=file)
    lawyer_queue.decide(collection.request_approval(db, item, "Asha", queue=lawyer_queue), True, "ok")
    collection.advance(db, item, "approved", None, queue=lawyer_queue)
    with pytest.raises(NotAllowed, match="does not hold this document yet"):
        collection.advance(db, item, "ingested", "Asha", paths=paths)
    # the library's ingestion adds it (simulated: listed, cut into pieces, index built from those pieces)
    import hashlib
    sha = collection.sha256(file)
    listing = paths.acts_dir / "documents" / "documents.jsonl"
    listing.write_text(listing.read_text(encoding="utf-8") + json.dumps({"source_file": "The_Indian_Penal_Code,_1860_EN.pdf",
        "sha256": sha, "document_type": "act", "act_title": "The Indian Penal Code, 1860", "act_year": 1860, "status": "ok"}) + "\n",
        encoding="utf-8")
    from legal_rag.shared.models import Chunk
    from .conftest import HASH
    chunks = paths.acts_dir / "chunks" / HASH / "chunks.jsonl"
    chunks.write_text(chunks.read_text(encoding="utf-8") + Chunk(chunk_id="ipc::0", source_file="The_Indian_Penal_Code,_1860_EN.pdf",
        document_type="act", act_title="The Indian Penal Code, 1860", act_year=1860, section_no="302", provision_path="IPC > S. 302",
        page_start=1, page_end=1, heading_context="IPC", schema_version="1.0.0", chunker_hash=HASH,
        text="302. Punishment for murder.").model_dump_json() + "\n", encoding="utf-8")
    meta = paths.acts_dir / "indexes" / "full"
    meta.mkdir(parents=True)
    stale = {"chunker_hash": HASH, "chunks_sha256": "an older chunk file"}
    (meta / "index_meta.json").write_text(json.dumps(stale), encoding="utf-8")
    db.close()
    team.run(paths, workers=1)                                                     # LexSentinel sees the library hold it
    db = store.open_db(paths)
    with pytest.raises(NotAllowed, match="post-ingestion check failed"):            # but the index was not rebuilt
        collection.advance(db, item, "ingested", "Asha", paths=paths)
    stale["chunks_sha256"] = hashlib.sha256(chunks.read_bytes()).hexdigest()
    (meta / "index_meta.json").write_text(json.dumps(stale), encoding="utf-8")
    collection.advance(db, item, "ingested", "Asha", paths=paths)
    assert db.execute("SELECT stage FROM lexsentinel_collection WHERE item_id=?", (item,)).fetchone()[0] == "ingested"
    outcomes = [r[0] for r in db.execute("SELECT outcome FROM lexsentinel_verifications WHERE item_id=? ORDER BY id", (item,))]
    assert outcomes == ["pass", "post-ingestion fail", "post-ingestion fail", "post-ingestion pass"]
    db.close()


def test_maintenance_skips_sources_that_do_not_permit_automation(paths, monkeypatch):
    rules = {**config.policy(), "sources": {"indiacode": {"automated_access_permitted": False}}}
    monkeypatch.setattr(config, "policy", lambda: rules)
    state = team.run(paths, workers=1, maintain=True)
    assert "indiacode" not in state["maintained"] and any("indiacode: automated access not permitted" in n for n in state["notes"])
    assert "timeline" in state["maintained"]


def test_lexsentinel_will_not_start_while_the_judgment_index_is_rebuilt(paths, monkeypatch):
    """A second defence beside the shared library lock (test_lock.py): LexSentinel looks for an index rebuild among
    the running programs and refuses to start. Only `index.py build` rebuilds; `report` and `check-lock` do not."""
    import psutil

    class Fake:
        def __init__(self, name, cmdline, cwd="C:/agentic AI"):
            self.info, self.pid, self._cwd = {"name": name, "cmdline": cmdline}, 4242, cwd

        def cwd(self):
            return self._cwd

    running = [Fake("grep.exe", ["grep", "judgments_aws/index.py"])]                      # only mentions it: fine
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(running))
    with store.run_lock(paths, "test"):
        pass
    running.append(Fake("python.exe", ["python", "index.py", "report"], cwd=r"C:\agentic AI\judgments_aws"))   # only reads
    running.append(Fake("python.exe", ["python", "-B", "C:\\agentic AI\\judgments_aws\\index.py", "check-lock", "5"]))
    running.append(Fake("python.exe", ["python", "judgments_aws/index.py"]))              # prints its help and ends
    assert store.run_lock.library_writer_running() is None
    with store.run_lock(paths, "test"):
        pass
    running.append(Fake("python.exe", ["python", "index.py", "build"], cwd=r"C:\agentic AI\judgments_aws"))
    assert "index.py" in store.run_lock.library_writer_running()
    with pytest.raises(store.Busy, match="index.py"):
        with store.run_lock(paths, "test"):
            pass
    assert not (paths.db.with_name("lexsentinel.lock")).exists()                         # nothing left behind
    assert not (paths.db.with_name("library.lock")).exists()
    running[-1] = Fake("python.exe", ["python", "-B", "C:\\agentic AI\\judgments_aws\\index.py", "build"])       # by its full path
    assert "index.py" in store.run_lock.library_writer_running()
    running[-1] = Fake("python.exe", ["python", "step3_judgment_search.py", "build"])     # the others: as before, any command
    assert "step3_judgment_search.py" in store.run_lock.library_writer_running()
    running[-1] = Fake("python.exe", ["python", "judgments_aws/process.py"])
    assert "process.py" in store.run_lock.library_writer_running()
