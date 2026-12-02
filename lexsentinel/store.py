"""LexSentinel keeps no database of its own.

Its working tables live inside the library's existing database (judgments_aws/index/judgments.db),
beside the judgment tables, and every one is named lexsentinel_*. They are created the way
judgments_aws/index.py creates its own tables (CREATE TABLE IF NOT EXISTS), with a layout number in
lexsentinel_meta so a later version can add to them in order.

They hold what LexSentinel worked out, never the law itself: no text of an Act or judgment, no
titles of documents the library holds, no search vectors. Only ids, pointers and decisions.

  lexsentinel_docs         when each library document was last read (by its original id)
  lexsentinel_forms        each distinct way a law or judgment is written
  lexsentinel_mentions     the citation graph: document -> what it cites
  lexsentinel_authorities  the laws and judgments cited, each marked available / potentially missing / ...
  lexsentinel_gaps         the discovery queue: one row per authority the library does not clearly hold
  lexsentinel_collection   candidate sources for a gap, moved by hand through the review stages
  lexsentinel_history      every change of status, stage or decision; rows can be added, never changed or removed
  lexsentinel_act_versions dated texts of an Act (a pointer to the original file, its sha256, source and printed
                           "as on" date; never the text): kept exactly as registered, never replaced
  lexsentinel_problems, _duplicates, _signals, _runs, _cite_index, _meta

The connection is locked: SQLite itself refuses any change to a table not named lexsentinel_*.
The judgment tables (cases, chunks, bundles, words) cannot be altered from here, even by a bug.
"""
import json
import sqlite3
from pathlib import Path
from datetime import datetime

from . import config

PREFIX = "lexsentinel_"
SCHEMA = ["""
CREATE TABLE IF NOT EXISTS lexsentinel_docs(
  doc_id TEXT PRIMARY KEY, store TEXT NOT NULL, kind TEXT NOT NULL, year INTEGER,
  fingerprint TEXT, present INTEGER NOT NULL DEFAULT 1, duplicate_of TEXT, first_seen TEXT,
  scanned_fp TEXT, scanned_version TEXT, scanned_at TEXT, pieces INTEGER, stats TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_forms(
  form_key TEXT PRIMARY KEY, kind TEXT NOT NULL, raw TEXT, detail TEXT, first_seen TEXT,
  status TEXT, authority_id TEXT, evidence TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_mentions(
  doc_id TEXT NOT NULL, form_key TEXT NOT NULL, count INTEGER NOT NULL, location TEXT,
  relation TEXT, authority_id TEXT, status TEXT, note TEXT,
  PRIMARY KEY(doc_id, form_key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS lexsentinel_mentions_by_form ON lexsentinel_mentions(form_key);
CREATE INDEX IF NOT EXISTS lexsentinel_mentions_by_authority ON lexsentinel_mentions(authority_id);
CREATE TABLE IF NOT EXISTS lexsentinel_authorities(
  authority_id TEXT PRIMARY KEY, kind TEXT, title TEXT, year INTEGER, status TEXT, library_doc TEXT,
  evidence TEXT, citing_docs INTEGER, mentions INTEGER);
CREATE INDEX IF NOT EXISTS lexsentinel_authorities_by_doc ON lexsentinel_authorities(library_doc);
CREATE TABLE IF NOT EXISTS lexsentinel_cite_index(cite_key TEXT PRIMARY KEY, authority_id TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_gaps(
  gap_id TEXT PRIMARY KEY, authority_id TEXT UNIQUE NOT NULL, kind TEXT, title TEXT, status TEXT,
  original_citation TEXT, normalized TEXT, first_doc TEXT, first_location TEXT, evidence TEXT,
  citing_docs INTEGER, mentions INTEGER, priority REAL, discovered_at TEXT, updated_at TEXT,
  state TEXT NOT NULL DEFAULT 'open', closed_reason TEXT, stage TEXT,
  retries INTEGER NOT NULL DEFAULT 0, next_retry_at TEXT, last_error TEXT, suggestion TEXT);
CREATE INDEX IF NOT EXISTS lexsentinel_gaps_by_priority ON lexsentinel_gaps(state, status, priority DESC);
CREATE TABLE IF NOT EXISTS lexsentinel_collection(
  item_id INTEGER PRIMARY KEY, gap_id TEXT NOT NULL REFERENCES lexsentinel_gaps(gap_id), stage TEXT NOT NULL,
  url TEXT, domain TEXT, source_class TEXT, found_at TEXT, retrieved_at TEXT, file_path TEXT, sha256 TEXT,
  verified_by TEXT, verification TEXT, verified_at TEXT, staged_path TEXT, ticket_id TEXT, approved_by TEXT,
  approved_at TEXT, ingested_at TEXT, ingested_doc TEXT, rejected_reason TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_history(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT NOT NULL,
  actor TEXT, field TEXT, old TEXT, new TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS lexsentinel_history_by_entity ON lexsentinel_history(entity, entity_id);
CREATE TRIGGER IF NOT EXISTS lexsentinel_history_no_update BEFORE UPDATE ON lexsentinel_history
  BEGIN SELECT RAISE(ABORT, 'history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS lexsentinel_history_no_delete BEFORE DELETE ON lexsentinel_history
  BEGIN SELECT RAISE(ABORT, 'history is append-only'); END;
CREATE TABLE IF NOT EXISTS lexsentinel_problems(
  doc_id TEXT NOT NULL, stage TEXT NOT NULL, message TEXT NOT NULL, first_seen TEXT, last_seen TEXT,
  times INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(doc_id, stage, message));
CREATE TABLE IF NOT EXISTS lexsentinel_duplicates(
  group_key TEXT NOT NULL, doc_id TEXT NOT NULL, reason TEXT, PRIMARY KEY(group_key, doc_id));
CREATE TABLE IF NOT EXISTS lexsentinel_signals(
  signal_key TEXT PRIMARY KEY, kind TEXT, reference TEXT, source TEXT, first_seen TEXT, last_seen TEXT,
  times INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS lexsentinel_runs(
  run_id INTEGER PRIMARY KEY, command TEXT, started TEXT, finished TEXT, version TEXT, outcome TEXT, counts TEXT);
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_source_items(
  source TEXT NOT NULL, item_id TEXT NOT NULL, kind TEXT, title TEXT, act_number TEXT, year INTEGER,
  enacted TEXT, published TEXT, updated TEXT, url TEXT, file_name TEXT, file_size TEXT, sha256 TEXT,
  first_seen TEXT, last_seen TEXT, last_changed TEXT, classification TEXT, library_doc TEXT, evidence TEXT,
  review TEXT NOT NULL DEFAULT 'pending', PRIMARY KEY(source, item_id));
CREATE INDEX IF NOT EXISTS lexsentinel_source_items_by_class ON lexsentinel_source_items(classification, review);
CREATE TABLE IF NOT EXISTS lexsentinel_source_scans(
  scan_id INTEGER PRIMARY KEY, source TEXT NOT NULL, mode TEXT, started TEXT, finished TEXT,
  done_pages TEXT, outcome TEXT, counts TEXT);
""", """
CREATE TRIGGER IF NOT EXISTS lexsentinel_history_no_replace BEFORE INSERT ON lexsentinel_history
  WHEN EXISTS (SELECT 1 FROM lexsentinel_history WHERE id = NEW.id)
  BEGIN SELECT RAISE(ABORT, 'history is append-only'); END;
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_verifications(
  id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES lexsentinel_collection(item_id), at TEXT NOT NULL,
  outcome TEXT NOT NULL, checks TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS lexsentinel_verifications_by_item ON lexsentinel_verifications(item_id);
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_treatments(
  doc_id TEXT NOT NULL, form_key TEXT NOT NULL, treatment TEXT NOT NULL, count INTEGER NOT NULL, location TEXT,
  PRIMARY KEY(doc_id, form_key, treatment)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS lexsentinel_treatments_by_form ON lexsentinel_treatments(form_key, treatment);
CREATE TABLE IF NOT EXISTS lexsentinel_precedent_status(
  authority_id TEXT PRIMARY KEY, status TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL,
  effective_from TEXT, note TEXT);
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_law_events(
  id INTEGER PRIMARY KEY, act_key TEXT NOT NULL, act_title TEXT, event TEXT NOT NULL, on_date TEXT, as_printed TEXT,
  other_key TEXT, other_title TEXT, source TEXT NOT NULL, evidence TEXT, recorded_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS lexsentinel_law_events_once ON lexsentinel_law_events(
  act_key, event, COALESCE(other_key, ''), source, COALESCE(on_date, ''));
CREATE INDEX IF NOT EXISTS lexsentinel_law_events_by_act ON lexsentinel_law_events(act_key, event);
CREATE TABLE IF NOT EXISTS lexsentinel_section_map(
  old_key TEXT NOT NULL, old_section TEXT NOT NULL, new_key TEXT NOT NULL, new_section TEXT NOT NULL, relation TEXT,
  confidence REAL, source TEXT, PRIMARY KEY(old_key, old_section, new_key, new_section)) WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS lexsentinel_law_events_no_update BEFORE UPDATE ON lexsentinel_law_events
  BEGIN SELECT RAISE(ABORT, 'law events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS lexsentinel_law_events_no_delete BEFORE DELETE ON lexsentinel_law_events
  BEGIN SELECT RAISE(ABORT, 'law events are append-only'); END;
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_act_versions(
  version_id INTEGER PRIMARY KEY, act_key TEXT NOT NULL, act_title TEXT NOT NULL, act_number TEXT,
  text_as_on TEXT NOT NULL, as_printed TEXT NOT NULL, file_path TEXT NOT NULL, sha256 TEXT NOT NULL, pages INTEGER,
  source_url TEXT, source_site TEXT, source_class TEXT NOT NULL, provenance TEXT, library_doc TEXT,
  registered_by TEXT NOT NULL, registered_at TEXT NOT NULL, note TEXT, UNIQUE(act_key, sha256));
CREATE INDEX IF NOT EXISTS lexsentinel_act_versions_by_act ON lexsentinel_act_versions(act_key, text_as_on);
CREATE TRIGGER IF NOT EXISTS lexsentinel_act_versions_no_update BEFORE UPDATE ON lexsentinel_act_versions
  BEGIN SELECT RAISE(ABORT, 'an Act version is kept exactly as registered'); END;
CREATE TRIGGER IF NOT EXISTS lexsentinel_act_versions_no_delete BEFORE DELETE ON lexsentinel_act_versions
  BEGIN SELECT RAISE(ABORT, 'an Act version is kept exactly as registered'); END;
CREATE TRIGGER IF NOT EXISTS lexsentinel_act_versions_no_replace BEFORE INSERT ON lexsentinel_act_versions
  WHEN EXISTS (SELECT 1 FROM lexsentinel_act_versions WHERE version_id = NEW.version_id
               OR (act_key = NEW.act_key AND sha256 = NEW.sha256))
  BEGIN SELECT RAISE(ABORT, 'this version is already registered; versions are never replaced'); END;
""", """
CREATE TABLE IF NOT EXISTS lexsentinel_ops_cycles(
  cycle_id INTEGER PRIMARY KEY, mode TEXT NOT NULL, trigger TEXT, started TEXT NOT NULL, finished TEXT,
  outcome TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_ops_steps(
  step_id INTEGER PRIMARY KEY, cycle_id INTEGER NOT NULL, name TEXT NOT NULL, started TEXT, finished TEXT,
  outcome TEXT, attempts INTEGER NOT NULL DEFAULT 0, detail TEXT);
CREATE INDEX IF NOT EXISTS lexsentinel_ops_steps_by_cycle ON lexsentinel_ops_steps(cycle_id);
CREATE TABLE IF NOT EXISTS lexsentinel_observations(
  obs_id INTEGER PRIMARY KEY, cycle_id INTEGER, source TEXT NOT NULL, at TEXT NOT NULL, fingerprint TEXT,
  provenance TEXT, change TEXT, counts TEXT, scan_ref TEXT);
CREATE INDEX IF NOT EXISTS lexsentinel_observations_by_source ON lexsentinel_observations(source, obs_id);
CREATE TABLE IF NOT EXISTS lexsentinel_findings(
  kind TEXT NOT NULL, key TEXT NOT NULL, title TEXT, priority REAL, impact TEXT, confidence TEXT, affected INTEGER,
  evidence TEXT, needs TEXT, first_seen TEXT, last_seen TEXT, first_cycle INTEGER, last_cycle INTEGER, resolved_at TEXT,
  PRIMARY KEY(kind, key)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS lexsentinel_findings_by_priority ON lexsentinel_findings(resolved_at, priority DESC);
CREATE TABLE IF NOT EXISTS lexsentinel_test_runs(
  test_id INTEGER PRIMARY KEY, cycle_id INTEGER, suite TEXT NOT NULL, tier TEXT, code_root TEXT, started TEXT, finished TEXT,
  outcome TEXT, metrics TEXT, regressions TEXT);
CREATE TABLE IF NOT EXISTS lexsentinel_baselines(
  suite TEXT PRIMARY KEY, recorded_at TEXT NOT NULL, recorded_by TEXT NOT NULL, metrics TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lexsentinel_fixes(
  fix_id INTEGER PRIMARY KEY, problem_key TEXT NOT NULL, problem TEXT, evidence TEXT, root_cause TEXT, branch TEXT,
  worktree TEXT, base_commit TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, developer TEXT,
  tests_before TEXT, tests_after TEXT, patch_path TEXT, diff_stat TEXT, confidence TEXT, created TEXT, finished TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS lexsentinel_fixes_by_problem ON lexsentinel_fixes(problem_key);
CREATE TABLE IF NOT EXISTS lexsentinel_circuit(
  name TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'closed', opened_at TEXT,
  last_error TEXT, updated_at TEXT);
"""]

_TABLE_IN_SECOND = {sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX,
                    sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_DROP_TRIGGER}
_TABLE_IN_FIRST = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_CREATE_TABLE,
                   sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_DROP_VIEW,
                   sqlite3.SQLITE_CREATE_VTABLE, sqlite3.SQLITE_DROP_VTABLE}
_SAFE_PRAGMAS = {"foreign_keys", "busy_timeout", "table_info", "table_xinfo", "index_list", "index_info"}


class NoLibrary(Exception):
    """The library's database is not there. LexSentinel never creates one."""


_TRIGGERS = {sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
             sqlite3.SQLITE_DROP_TEMP_TRIGGER}
_NAMED = _TRIGGERS | {sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_REINDEX}   # first argument: the object's own name
_NEVER = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH,       # (ATTACH also stops VACUUM rewriting the file)
          sqlite3.SQLITE_ANALYZE}                             # statistics that change how the chatbot's searches run
_BOOKKEEPING = {"sqlite_master", "sqlite_schema", "sqlite_temp_master", "sqlite_temp_schema"}   # no sqlite_sequence: LexSentinel uses no AUTOINCREMENT


def _own(name):
    return bool(name) and name.startswith(PREFIX)


_GUARDS = {"lexsentinel_history_no_update", "lexsentinel_history_no_delete", "lexsentinel_history_no_replace",
           "lexsentinel_law_events_no_update", "lexsentinel_law_events_no_delete",
           "lexsentinel_act_versions_no_update", "lexsentinel_act_versions_no_delete", "lexsentinel_act_versions_no_replace"}
_PROTECTED = {"lexsentinel_history", "lexsentinel_law_events", "lexsentinel_act_versions"}
_DROPS = {sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_TEMP_TABLE}


def _only_own_tables(action, first, second, database, _source):
    """SQLite asks this before every statement. Changes are allowed to lexsentinel_* tables only.

    Checked before anything else: settings (a temp-database PRAGMA such as writable_schema acts on the whole
    connection), triggers (only the three history guards may be created, never dropped: any other trigger could
    act on a library table when another program writes), renames, and dropping the history table.
    Together with SQLite's defensive mode (set in open_db), the library's tables and schema cannot change."""
    if action in _NEVER:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        return sqlite3.SQLITE_OK if first in _SAFE_PRAGMAS else sqlite3.SQLITE_DENY
    if action in _TRIGGERS:
        creating = action in (sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_TRIGGER)
        return sqlite3.SQLITE_OK if creating and first in _GUARDS and second in _PROTECTED else sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_ALTER_TABLE or (action in _DROPS and first in _PROTECTED):
        return sqlite3.SQLITE_DENY                            # LexSentinel never renames, and history is kept for good
    if database == "temp":
        return sqlite3.SQLITE_OK                              # scratch tables that vanish with the connection
    if action in _NAMED:                                      # SQLite names a table's key index itself
        named = _own(first) or (bool(first) and first.startswith("sqlite_autoindex_" + PREFIX))
        return sqlite3.SQLITE_OK if named and (second is None or _own(second)) else sqlite3.SQLITE_DENY
    table = second if action in _TABLE_IN_SECOND else first if action in _TABLE_IN_FIRST else None
    if table is None or _own(table) or table in _BOOKKEEPING:
        return sqlite3.SQLITE_OK                              # reading, or SQLite's own record of the tables
    return sqlite3.SQLITE_DENY


def lock(db):
    """Restrict a connection to LexSentinel's own tables (see _only_own_tables)."""
    db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)   # no writable_schema, no direct schema edits
    db.set_authorizer(_only_own_tables)
    return db


class ReadOnly(Exception):
    """LEXSENTINEL_READONLY=1: this run may only read. Nothing was changed."""


def readonly():
    import os
    return os.environ.get("LEXSENTINEL_READONLY") == "1"


class Busy(Exception):
    """Another LexSentinel run is working on the same library."""


class run_lock:
    """One LexSentinel run at a time per library: a small file beside the database while a run works.
    A lock older than STALE_HOURS is taken to be left by a crash and is replaced.

    It also holds the judgment library's single-writer lock (judgments_aws/library_lock.py, library.lock beside the
    database), the same one judgments_aws/index.py build takes: an index rebuild and a LexSentinel run cannot overlap."""
    STALE_HOURS = 3

    def __init__(self, paths, what, hold_library=True):
        self.path, self.what = Path(paths.db).with_name("lexsentinel.lock"), what
        self.acts_dir, self.library_lock = Path(paths.acts_dir), None
        self.hold_library = hold_library and (self.acts_dir / "documents").is_dir()
        self.judgment_lock = None

    def _take_judgment_lock(self):
        """The judgment library's own lock, held by the operating system (a crashed holder lets go by itself)."""
        module = library_lock_module()
        try:
            self.judgment_lock = module.LibraryLock(self.path.with_name("library.lock"), f"lexsentinel {self.what}").acquire()
        except module.LibraryBusy as busy:
            raise Busy(str(busy)) from None

    def _drop_judgment_lock(self):
        lock, self.judgment_lock = self.judgment_lock, None
        if lock is not None:
            lock.release()

    def child_env(self):
        """Variables for a library command started inside this run, so that it works under this run's lock."""
        return self.judgment_lock.child_env() if self.judgment_lock is not None else {}

    def _take_library_lock(self):
        """The library's own single-writer lock (data_v2/.lock, taken by legal-rag ingest and index). Holding it
        means the library cannot be re-indexed while LexSentinel writes, and LexSentinel never starts mid-rebuild."""
        if not self.hold_library:
            return
        try:
            from legal_rag.shared.errors import LockHeldError
            from legal_rag.shared.locking import DataLock
        except ImportError:
            return
        lock = DataLock(self.acts_dir, owner=f"lexsentinel {self.what}")
        try:
            lock.__enter__()
        except LockHeldError as held:
            raise Busy(f"the library's own ingestion or indexing is running ({held}); try again when it has finished") from None
        self.library_lock = lock

    UNLOCKED_WRITERS = ("judgments_aws/index.py", "judgments_aws/process.py", "step2_judgments.py", "step3_judgment_search.py")

    @classmethod
    def library_writer_running(cls):
        """A program of the library that rebuilds judgment stores, if one is running now. A second defence:
        judgments_aws/index.py build takes the shared library lock itself (only its build command counts here);
        the other three take no lock, so LexSentinel at least refuses to start while one runs."""
        try:
            import psutil
        except ImportError:
            return None
        for process in psutil.process_iter(["name", "cmdline"]):
            try:
                if "python" not in (process.info.get("name") or "").lower():
                    continue
                args = [a.replace("\\", "/") for a in (process.info.get("cmdline") or [])[1:]]
                for name in cls.UNLOCKED_WRITERS:
                    base = name.rsplit("/", 1)[-1]
                    if base == "index.py" and "build" not in args:
                        continue                             # its report and check-lock commands rebuild nothing
                    if any(a.endswith(name) for a in args) or (
                            base in args and ("/" not in name or process.cwd().replace("\\", "/").endswith(name.rsplit("/", 1)[0]))):
                        return f"{name} (process {process.pid})"
            except (psutil.Error, OSError):
                continue
        return None

    def __enter__(self):
        import os
        import time
        if readonly():
            raise ReadOnly(f"'{self.what}' writes, and this is a read-only run")
        self._take_judgment_lock()                           # first: the lock the index builder also takes
        try:
            return self._enter_locked(os, time)
        except BaseException:
            self._drop_judgment_lock()
            raise

    def _enter_locked(self, os, time):
        writer = self.library_writer_running()               # second defence: library programs that take no lock
        if writer:
            raise Busy(f"the library's own {writer} is running; start LexSentinel after it finishes")
        for _ in range(2):
            try:
                handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(handle, f"{self.what} pid {os.getpid()} since {now()}".encode())
                os.close(handle)
                try:
                    self._take_library_lock()
                except BaseException:
                    self.path.unlink(missing_ok=True)
                    raise
                return self
            except FileExistsError:
                if time.time() - self.path.stat().st_mtime > self.STALE_HOURS * 3600:
                    config.log.warning("event=stale_lock_replaced held_by=%s", self.path.read_text(errors="replace"))
                    self.path.unlink(missing_ok=True)
                    continue
                raise Busy(f"another LexSentinel run is working ({self.path.read_text(errors='replace')}); try again later")
        raise Busy("could not take the run lock")

    def __exit__(self, *_):
        try:
            if self.library_lock is not None:
                self.library_lock.__exit__(None, None, None)
            self.path.unlink(missing_ok=True)
        finally:
            self._drop_judgment_lock()


_LIBRARY_LOCK = None


def library_lock_module():
    """judgments_aws/library_lock.py, loaded by its file path (the library's lock code; LexSentinel has none of its own)."""
    global _LIBRARY_LOCK
    if _LIBRARY_LOCK is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("lexcrew_library_lock", config.ROOT / "judgments_aws" / "library_lock.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LIBRARY_LOCK = module
    return _LIBRARY_LOCK


def now():
    return datetime.now().isoformat(timespec="seconds")


def open_db(paths):
    """Open the library's database for LexSentinel's own tables, creating or upgrading those tables only."""
    if paths.state_db is None and not paths.judgments_db.is_file():
        raise NoLibrary(f"the library's database is not at {paths.judgments_db}; LexSentinel does not create one")
    if readonly():                                           # tests and validation against the real library: nothing can be written
        db = sqlite3.connect(f"{Path(paths.db).resolve().as_uri()}?mode=ro", uri=True, timeout=60)
        db.row_factory = sqlite3.Row
        have = int((db.execute("SELECT value FROM lexsentinel_meta WHERE key='schema_version'").fetchone() or [0])[0])
        if have != len(SCHEMA):
            db.close()
            raise ReadOnly(f"the library's lexsentinel_ tables have layout {have}, this code expects {len(SCHEMA)}; "
                           "a read-only run never changes them (a person applies a layout change)")
        return db
    db = sqlite3.connect(paths.db, timeout=60)
    db.row_factory = sqlite3.Row
    lock(db)
    db.execute("PRAGMA foreign_keys=ON")
    migrate(db)
    return db


def schema_version(db):
    db.execute("CREATE TABLE IF NOT EXISTS lexsentinel_meta(key TEXT PRIMARY KEY, value TEXT)")
    row = db.execute("SELECT value FROM lexsentinel_meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else 0


def migrate(db):
    have = schema_version(db)
    if have > len(SCHEMA):
        raise RuntimeError(f"the lexsentinel_ tables have layout {have}, newer than this code ({len(SCHEMA)}); update the code")
    for number in range(have, len(SCHEMA)):
        db.executescript("BEGIN;" + SCHEMA[number] + "COMMIT;")
        db.execute("INSERT OR REPLACE INTO lexsentinel_meta VALUES('schema_version', ?)", (str(number + 1),))
        db.commit()
        config.log.info("event=tables_ready layout=%d", number + 1)


def record(db, entity, entity_id, field, old, new, actor="lexsentinel", note=None):
    """Add one line to the history. Nothing in this module ever changes or deletes a line."""
    db.execute("INSERT INTO lexsentinel_history(at, entity, entity_id, actor, field, old, new, note) VALUES(?,?,?,?,?,?,?,?)",
               (now(), entity, str(entity_id), actor, field, None if old is None else str(old),
                None if new is None else str(new), note))


def problem(db, doc_id, stage, message):
    """Remember that something could not be read or understood (once per problem, with a count)."""
    stamp = now()
    db.execute("INSERT INTO lexsentinel_problems(doc_id, stage, message, first_seen, last_seen) VALUES(?,?,?,?,?) "
               "ON CONFLICT(doc_id, stage, message) DO UPDATE SET last_seen=excluded.last_seen, times=times+1",
               (doc_id, stage, str(message)[:500], stamp, stamp))


def start_run(db, command, version):
    run = db.execute("INSERT INTO lexsentinel_runs(command, started, version) VALUES(?,?,?)", (command, now(), version)).lastrowid
    db.commit()
    return run


def finish_run(db, run, outcome, counts):
    db.execute("UPDATE lexsentinel_runs SET finished=?, outcome=?, counts=? WHERE run_id=?",
               (now(), outcome, json.dumps(counts, ensure_ascii=False), run))
    db.commit()


def merge_detail(old, new):
    """The union of what two documents say about one citation form; None when nothing is added."""
    if "cites" not in old or "cites" not in new:
        return None
    known = {c["key"] for c in old["cites"]}
    extra = [c for c in new["cites"] if c["key"] not in known]
    if not extra and (old.get("names") or not new.get("names")):
        return None
    return {**old, "cites": old["cites"] + extra[: max(0, 6 - len(old["cites"]))], "names": old.get("names") or new.get("names")}


def save_findings(db, doc_id, fingerprint, version, pieces, stats, rows, relation_of, treated=()):
    """Replace everything known about one document's references. Reading it twice gives the same rows.
    rows: (form_key, kind, count, where, as_written, detail). Only the reference is kept, not the text around it."""
    stamp = now()
    db.execute("DELETE FROM lexsentinel_mentions WHERE doc_id=?", (doc_id,))
    db.execute("DELETE FROM lexsentinel_treatments WHERE doc_id=?", (doc_id,))
    db.executemany("INSERT INTO lexsentinel_treatments(doc_id, form_key, treatment, count, location) VALUES(?,?,?,?,?)",
                   [(doc_id, key, name, n, where) for key, name, n, where in treated])
    for key, kind, _, _, raw, detail in rows:
        have = db.execute("SELECT detail FROM lexsentinel_forms WHERE form_key=?", (key,)).fetchone()
        if have is None:
            db.execute("INSERT INTO lexsentinel_forms(form_key, kind, raw, detail, first_seen) VALUES(?,?,?,?,?)",
                       (key, kind, raw, json.dumps(detail, ensure_ascii=False), stamp))
            continue
        merged = merge_detail(json.loads(have[0] or "{}"), detail)
        if merged is not None:                               # another document printed more parallel reports
            db.execute("UPDATE lexsentinel_forms SET detail=? WHERE form_key=?", (json.dumps(merged, ensure_ascii=False), key))
    db.executemany("INSERT INTO lexsentinel_mentions(doc_id, form_key, count, location, relation) VALUES(?,?,?,?,?)",
                   [(doc_id, key, count, location, relation_of[kind]) for key, kind, count, location, _, _ in rows])
    db.execute("UPDATE lexsentinel_docs SET scanned_fp=?, scanned_version=?, scanned_at=?, pieces=?, stats=? WHERE doc_id=?",
               (fingerprint, version, stamp, pieces, json.dumps(stats), doc_id))
