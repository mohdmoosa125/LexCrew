"""The only door into the law library is the library's own ingestion. This module opens that door.

LexSentinel has no ingestion, no embedding and no index of its own. For an APPROVED item it puts the
verified file where the library's ingestion reads from, and runs the same commands that built the library:

  Acts, rules, notifications   corpus/            then   legal-rag ingest
                                                          legal-rag index --variant full        (C:/RAG System)
  Judgments (a PDF)            data/SC Judgments/ then   step2_judgments.py --all
                                                          step3_judgment_search.py build

These rewrite the indexes the chatbot reads, so they are refused while the chatbot is running.
Afterwards `lexsentinel resolve` looks at the library again; only if the document is really there
does the item become "ingested".

Not run in the Roots MVP: no document has been approved yet. `plan()` shows exactly what would run.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import collection, config, store
from .collection import NotAllowed

LAW_PYTHON = config.LAW_PROJECT / ".venv" / "Scripts" / "python.exe"
LEGAL_RAG = config.LAW_PROJECT / ".venv" / "Scripts" / "legal-rag.exe"


def app_running():
    """Is the LexCrew app answering on this computer?"""
    port = os.environ.get("NYAYA_PORT", "8765")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=2).close()
        return True
    except (urllib.error.URLError, OSError):
        return False


def library_name(title):
    """The file name the library's Act folder uses: "The_Industrial_Disputes_Act,_1947_EN.pdf". A file kept under its
    download name ("the-industrial-disputes-act-1947__labour13790-d774e8dd__bilingual.pdf") would enter the library
    with that name as its document id."""
    words = " ".join((title or "").split())
    if not words.lower().startswith("the "):
        words = f"The {words}"
    return re.sub(r"[^\w,()\-.]", "_", words) + "_EN.pdf"


def plan(db, item_id, paths=None, preview=False):
    """What would be done to ingest one approved item: where the file goes and which existing commands run.
    preview=True shows the same for an item not yet approved (nothing is done either way)."""
    paths = paths or config.Paths()
    item = db.execute("SELECT c.*, g.kind, g.title FROM lexsentinel_collection c JOIN lexsentinel_gaps g USING(gap_id) "
                      "WHERE c.item_id=?", (item_id,)).fetchone()
    if item is None:
        raise NotAllowed("no such item")
    if item["stage"] != "approved" and not preview:
        raise NotAllowed(f"only an approved item can be ingested (this one is at '{item['stage']}')")
    if not item["file_path"]:
        raise NotAllowed("no file has been retrieved for this item yet")
    source = config.relocated(item["file_path"])
    if not source.is_file() or collection.sha256(source) != item["sha256"]:
        raise NotAllowed("the file has changed or gone since it was verified")
    if item["kind"] == "case":
        folder = Path(paths.judgment_pdfs)
        commands = [["uv", "run", "--python", "3.12", "--with", "pymupdf==2.1.*", "python", "judgments_aws/step2_judgments.py", "--all"],
                    [str(LAW_PYTHON), "agents/casetrace/step3_judgment_search.py", "build"]]
    else:
        folder = Path(paths.corpus_dir)
        commands = [[str(LEGAL_RAG), "ingest"], [str(LEGAL_RAG), "index", "--variant", "full"]]
    target = folder / (source.name if item["kind"] == "case" else library_name(item["title"]))
    if target.exists() and collection.sha256(target) != item["sha256"]:
        raise NotAllowed(f"a different file named {source.name} is already in {folder}")
    return {"item": item_id, "copy_from": str(source), "copy_to": str(target), "commands": commands,
            "environment": {"LEGAL_RAG_PROJECT_ROOT": str(config.LAW_PROJECT), "LEGAL_RAG_DATA_DIR": str(paths.acts_dir),
                            "LEGAL_RAG_CORPUS_DIR": str(paths.corpus_dir), "PYTHONUTF8": "1"},
            "folder": str(config.ROOT)}


COMMAND_TIMEOUT = 3 * 3600        # seconds: an ingestion that runs longer has hung


def run(db, item_id, paths=None, runner=subprocess.run, running=app_running):
    paths = paths or config.Paths()
    with store.run_lock(paths, f"ingest item {item_id}", hold_library=False) as held:   # the library's ingestion takes its own lock
        return _run(db, item_id, paths, runner, running, lock_env=held.child_env())


def _run(db, item_id, paths=None, runner=subprocess.run, running=app_running, lock_env=None):
    """Ingest one approved item through the library's own commands. Returns the plan that was carried out.

    The copy is made under a temporary name, its bytes are hashed and compared with the verified fingerprint, and only
    then renamed into place; the target is checked again just before the commands run. If a command fails, a file this
    run added is removed and the failure is recorded (the library may then need its own ingest + index run again)."""
    steps = plan(db, item_id, paths)
    want = db.execute("SELECT sha256 FROM lexsentinel_collection WHERE item_id=?", (item_id,)).fetchone()[0]
    if running():
        raise NotAllowed("stop the LexCrew app first: ingestion rewrites the indexes the app is reading")
    target, added = Path(steps["copy_to"]), False
    if not target.exists():
        part = target.with_name(f".{target.name}.lexsentinel-part")
        shutil.copyfile(steps["copy_from"], part)
        if collection.sha256(part) != want:                  # the file was changed after it was verified
            part.unlink(missing_ok=True)
            raise NotAllowed("the file changed after it was verified; nothing was copied")
        os.replace(part, target)
        added = True
    if collection.sha256(target) != want:
        if added:
            target.unlink(missing_ok=True)
        raise NotAllowed("the file in the ingestion folder is not the verified one; nothing was run")
    for command in steps["commands"]:
        try:
            done = runner(command, cwd=steps["folder"], env={**os.environ, **steps["environment"], **(lock_env or {})},
                          timeout=COMMAND_TIMEOUT, capture_output=True, text=True)
            failed = getattr(done, "returncode", 1) != 0
            detail = (getattr(done, "stderr", "") or "")[-2000:]
        except (OSError, subprocess.SubprocessError) as error:    # command missing, timed out
            failed, detail = True, repr(error)
        if failed:
            if added:
                target.unlink(missing_ok=True)
            with db:
                store.problem(db, f"item {item_id}", "ingest", f"{' '.join(command[-3:])} failed: {detail[-400:]}")
                store.record(db, "collection", item_id, "ingestion", None, "failed", note=f"{' '.join(command)}: {detail[-300:]}")
            config.log.error("event=ingest_failed item=%s command=%s detail=%s", item_id, " ".join(command), detail[-400:])
            raise NotAllowed(f"the library's ingestion failed at: {' '.join(command)}. The library may need "
                             "'legal-rag ingest' and 'legal-rag index' run again by hand")
    with db:
        store.record(db, "collection", item_id, "ingestion", None, "library ingestion ran", note=steps["copy_to"])
    config.log.info("event=ingest_ran item=%s file=%s", item_id, steps["copy_to"])
    print("The library's ingestion ran. Now run 'lexsentinel resolve', then 'queue advance <item> ingested'.", file=sys.stderr)
    return steps


def library_check(paths, sha256_hex, kind="act"):
    """Does the library really hold this exact file, cut into pieces and searchable? Read-only. Returns a record.

    Acts: data_v2's document list has the fingerprint; its chunks exist in the active chunk set; the search index
    (indexes/full/index_meta.json) was built from exactly that chunk file (same sha256 and count).
    Judgments: the earlier-2026 store (step2/step3) lists the file, and its search index has pieces of it."""
    import hashlib
    paths = paths or config.Paths()
    found = {"kind": kind}
    if kind != "case":
        docs = {}
        listing = Path(paths.acts_dir) / "documents" / "documents.jsonl"
        for line in listing.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            docs[d.get("sha256")] = d["source_file"]
        source = docs.get(sha256_hex)
        found["listed"] = source
        meta_file = Path(paths.acts_dir) / "indexes" / "full" / "index_meta.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
        chunks = Path(paths.acts_dir) / "chunks" / str(meta.get("chunker_hash")) / "chunks.jsonl"
        pieces = 0
        if source and chunks.is_file():
            digest = hashlib.sha256()
            with open(chunks, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            needle = f'"source_file":"{source}"'.encode()
            with open(chunks, "rb") as handle:
                pieces = sum(1 for line in handle if needle in line.replace(b'": "', b'":"'))
            found["index_built_from_current_pieces"] = digest.hexdigest() == meta.get("chunks_sha256")
        found["pieces"] = pieces
        found["ok"] = bool(source) and pieces > 0 and found.get("index_built_from_current_pieces", False)
        return found
    index = Path(paths.old_judgments).parent / "judgments_2026_index" / "chunks.jsonl"
    cases = Path(paths.old_judgments) / "cases.jsonl"
    names = set()
    if cases.is_file():
        for line in cases.read_text(encoding="utf-8").splitlines():
            names.add(json.loads(line).get("source_file"))
    found["listed"] = None
    for name in names:
        file = Path(paths.judgment_pdfs) / (name or "")
        if name and file.is_file() and collection.sha256(file) == sha256_hex:
            found["listed"] = name
            break
    found["pieces"] = 0
    if found["listed"] and index.is_file():
        with open(index, encoding="utf-8") as handle:
            found["pieces"] = sum(1 for line in handle if found["listed"] in line)
    found["ok"] = bool(found["listed"]) and found["pieces"] > 0
    return found


def verify_after(db, item_id, paths=None):
    """Post-ingestion verification for one item: recorded, and required before 'ingested'."""
    row = db.execute("SELECT c.sha256, g.kind FROM lexsentinel_collection c JOIN lexsentinel_gaps g USING(gap_id) "
                     "WHERE c.item_id=?", (item_id,)).fetchone()
    if row is None:
        raise NotAllowed("no such item")
    found = library_check(paths, row[0], "case" if row[1] == "case" else "act")
    outcome = "post-ingestion pass" if found["ok"] else "post-ingestion fail"
    with db:
        db.execute("INSERT INTO lexsentinel_verifications(item_id, at, outcome, checks) VALUES(?,?,?,?)",
                   (item_id, store.now(), outcome, json.dumps(found, ensure_ascii=False)))
        store.record(db, "collection", item_id, "post_ingestion", None, outcome, actor="verifier", note=json.dumps(found)[:300])
    return found
