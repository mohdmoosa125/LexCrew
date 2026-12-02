"""The operations engine: LexSentinel's abilities run as one repeating, recorded cycle.

    observe    look at the library and every source the policy allows; record what was seen and whether it changed
    analyze    turn what is known into one prioritized list of findings (new / still open / resolved)
    test       run the test suites and compare them with the recorded baselines (testing.py)
    implement  for a failing test: develop a correction in an isolated git worktree and present a patch (autofix.py)
    validate   re-run the tests on every patch that waits for review
    cycle      all of the above, in that order;  maintain = observe + analyze
    tick       what the scheduled task runs: starts whatever is due, resumes a cycle a restart interrupted
    status     health, recent activity, pending human decisions

What the engine may do by itself: read, compare, measure, record, test, and develop code in an isolated workspace.
What it never does (each stays with a person, and is listed as a pending decision instead): sign a document as
verified, record a judgment's standing, confirm a version of an Act, stage or approve or ingest a document, enable a
source the policy blocks, merge or deploy a patch.

Every cycle and every step is a row (lexsentinel_ops_cycles, _ops_steps); every look at a source is a row
(lexsentinel_observations) with its fingerprint and whether it changed; a source that keeps failing is switched off
by a circuit breaker (lexsentinel_circuit) until its cool-off passes; only one cycle runs at a time (an operating
system lock on lexsentinel_ops.lock, released automatically if the process dies).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from . import config, store
from .config import log

ORDER = {"observe": ["library", "sources", "timeline"],
         "analyze": ["findings"],
         "maintain": ["library", "sources", "timeline", "findings"],
         "test": ["tests", "findings"],
         "implement": ["implement", "findings"],
         "validate": ["validate", "findings"],
         "cycle": ["library", "sources", "timeline", "tests", "implement", "validate", "findings"]}
OBSERVING = ("observe", "maintain", "cycle")
TESTING = ("test", "cycle")
IMPACT = {"regression": 0.9, "precedent_alert": 0.9, "potential_amendment": 0.8, "pending_decision": 0.7, "missing_law": 0.6,
          "new_from_source": 0.6, "patch_review": 0.6, "defect": 0.6, "source_failure": 0.5, "uncertain_source_item": 0.4,
          "unconfirmed_version": 0.3}
CONFIDENCE = {"high": 1.0, "medium": 0.7, "low": 0.4}


class OpsLock:
    """One cycle at a time. A lock the operating system holds on an open file: gone the moment the process ends."""

    def __init__(self, paths, what):
        self.path, self.what, self.handle = Path(paths.db).with_name("lexsentinel_ops.lock"), what, None

    def __enter__(self):
        self.handle = open(self.path, "a+b")
        try:
            self.handle.seek(1 << 30)                        # the locked byte is far from the note others may read
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            self.handle = None
            try:
                holder = self.path.read_bytes()[:200].decode("utf-8", "replace").strip()
            except OSError:
                holder = "another cycle"
            raise store.Busy(f"a LexSentinel cycle is already running ({holder or 'another cycle'})") from None
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(f"{self.what} pid {os.getpid()} since {store.now()}".encode())
        self.handle.flush()
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            try:
                self.handle.seek(0)
                self.handle.truncate()
            finally:
                self.handle.close()
                self.handle = None


def _days_since(stamp):
    return None if not stamp else (datetime.now() - datetime.fromisoformat(stamp)).total_seconds() / 86400


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class Engine:
    def __init__(self, paths=None, policy=None, in_process=False):
        self.paths = paths or config.Paths()
        self.policy = policy or config.ops_policy()
        self.in_process = in_process                         # tests: run commands in this process on the test library

    # ------------------------------------------------------------------ plumbing
    def _command(self, args, timeout=None):
        """Run one existing LexSentinel command (its own process, with a time limit). Returns (exit code, output tail)."""
        if self.in_process:
            from . import cli
            import contextlib
            import io
            raw = io.BytesIO()
            out = io.TextIOWrapper(raw, encoding="utf-8")
            with contextlib.redirect_stdout(out):
                code = cli.main(list(args), paths=self.paths) or 0
            out.flush()
            return code, raw.getvalue().decode("utf-8", "replace")[-2000:]
        limit = timeout or self.policy["timeouts_seconds"]["step"]
        try:
            done = subprocess.run([sys.executable, "-B", "-m", "lexsentinel", *args], cwd=str(config.ROOT), timeout=limit,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env={**os.environ, "PYTHONUTF8": "1"})
        except subprocess.TimeoutExpired:
            return 124, f"stopped after {limit} seconds (time limit)"
        return done.returncode, ((done.stdout or "") + (done.stderr or ""))[-2000:]

    def _breaker(self, db, name):
        """None if the thing may run; else why it is switched off."""
        row = db.execute("SELECT state, opened_at, failures, last_error FROM lexsentinel_circuit WHERE name=?", (name,)).fetchone()
        if not row or row["state"] != "open":
            return None
        cool = self.policy["circuit_breaker"]["cool_off_days"]
        if (_days_since(row["opened_at"]) or 0) >= cool:
            return None                                      # cool-off over: one more try (a failure opens it again at once)
        return f"switched off after {row['failures']} failures in a row ({row['last_error']}); next try after {cool} days"

    def _result(self, db, name, ok, error=None):
        stamp = store.now()
        row = db.execute("SELECT failures, state FROM lexsentinel_circuit WHERE name=?", (name,)).fetchone()
        failures = 0 if ok else (row["failures"] if row else 0) + 1
        opened = not ok and (failures >= self.policy["circuit_breaker"]["failures_to_open"] or (row and row["state"] == "open"))
        with db:
            db.execute("INSERT INTO lexsentinel_circuit(name, failures, state, opened_at, last_error, updated_at) VALUES(?,?,?,?,?,?) "
                       "ON CONFLICT(name) DO UPDATE SET failures=excluded.failures, state=excluded.state, "
                       "opened_at=CASE WHEN excluded.state='open' THEN excluded.opened_at ELSE NULL END, "
                       "last_error=excluded.last_error, updated_at=excluded.updated_at",
                       (name, failures, "open" if opened else "closed", stamp if opened else None,
                        None if ok else str(error)[:300], stamp))
            if opened and (not row or row["state"] != "open"):
                store.record(db, "circuit", name, "state", "closed", "open", actor="ops", note=str(error)[:300])

    def _observe(self, db, cycle, source, fingerprint, provenance, counts=None, scan_ref=None, change=None):
        last = db.execute("SELECT fingerprint FROM lexsentinel_observations WHERE source=? AND change NOT IN ('blocked','failed') "
                          "ORDER BY obs_id DESC LIMIT 1", (source,)).fetchone()
        if change is None:
            change = "first" if last is None else "unchanged" if last["fingerprint"] == fingerprint else "changed"
        with db:
            db.execute("INSERT INTO lexsentinel_observations(cycle_id, source, at, fingerprint, provenance, change, counts, scan_ref) "
                       "VALUES(?,?,?,?,?,?,?,?)", (cycle, source, store.now(), fingerprint, provenance, change,
                                                   json.dumps(counts or {}, ensure_ascii=False), scan_ref))
        return change

    # ------------------------------------------------------------------ steps
    def step_library(self, db, cycle):
        """Read what changed in the library (the reader skips documents it has already read unchanged), decide again."""
        out = {}
        code, tail = self._command(["scan"])
        if code:
            raise RuntimeError(f"reading the library failed (exit {code}): {tail[-300:]}")
        code, tail = self._command(["resolve"])
        if code:
            raise RuntimeError(f"deciding failed (exit {code}): {tail[-300:]}")
        acts = Path(self.paths.acts_dir) / "documents" / "documents.jsonl"
        out["acts"] = self._observe(db, cycle, "library:acts", _file_sha(acts) if acts.is_file() else None, str(acts),
                                    {"documents": sum(1 for _ in open(acts, encoding="utf-8")) if acts.is_file() else 0})
        import sqlite3
        lib = sqlite3.connect(f"{Path(self.paths.judgments_db).resolve().as_uri()}?mode=ro", uri=True)
        try:
            cases, pieces = lib.execute("SELECT COUNT(*) FROM cases").fetchone()[0], lib.execute("SELECT MAX(id) FROM chunks").fetchone()[0]
        finally:
            lib.close()
        out["judgments"] = self._observe(db, cycle, "library:judgments", f"{cases}:{pieces}", str(self.paths.judgments_db),
                                         {"judgments": cases, "last_piece": pieces})
        runs = [dict(r) for r in db.execute("SELECT command, counts FROM lexsentinel_runs ORDER BY run_id DESC LIMIT 2")]
        out["read"] = {r["command"]: json.loads(r["counts"] or "{}").get("read") for r in runs if r["command"] == "scan"}
        gaps = db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open'").fetchone()[0]
        out["citation_graph"] = self._observe(
            db, cycle, "library:citation_graph",
            _sha(json.dumps([tuple(r) for r in db.execute("SELECT status, COUNT(*) FROM lexsentinel_mentions GROUP BY status ORDER BY status")])),
            "lexsentinel_mentions", {"open_gaps": gaps})
        return out

    def step_sources(self, db, cycle):
        """Every source in the policy: scanned if permitted and due, recorded as blocked (with the reason) if not."""
        from . import eye
        out = {}
        sources = config.policy().get("sources") or {}
        for name, rules in sources.items():
            if not rules.get("automated_access_permitted"):
                self._observe(db, cycle, name, None, (rules.get("why") or "not permitted")[:300], change="blocked")
                out[name] = "blocked by policy"
                continue
            off = self._breaker(db, f"source:{name}")
            if off:
                self._observe(db, cycle, name, None, off, change="failed")
                out[name] = off
                continue
            if not eye.due(self.paths, name):
                out[name] = "not due yet"
                continue
            code, tail = self._command(["eye", "scan", "--source", name])
            self._result(db, f"source:{name}", code == 0, tail[-300:])
            scan = db.execute("SELECT scan_id, done_pages, counts, outcome FROM lexsentinel_source_scans WHERE source=? "
                              "ORDER BY scan_id DESC LIMIT 1", (name,)).fetchone()
            if code or not scan:
                self._observe(db, cycle, name, None, tail[-300:], change="failed", scan_ref=scan and str(scan["scan_id"]))
                out[name] = f"failed: {tail[-200:]}"
                continue
            out[name] = self._observe(db, cycle, name, _sha(scan["done_pages"] or ""), ", ".join(rules.get("hosts") or []),
                                      json.loads(scan["counts"] or "{}"), str(scan["scan_id"]))
        for folder in self.policy.get("local_gazette_folders") or []:      # Gazette PDFs a person already downloaded
            name = f"egazette:{folder}"
            path = Path(folder)
            if not path.is_dir():
                self._observe(db, cycle, name, None, "the folder is not there", change="failed")
                out[name] = "folder not found"
                continue
            listing = sorted((p.name, p.stat().st_size, int(p.stat().st_mtime)) for p in path.iterdir() if p.suffix.lower() == ".pdf")
            mark = _sha(json.dumps(listing))
            last = db.execute("SELECT fingerprint FROM lexsentinel_observations WHERE source=? AND change IN ('first','changed','unchanged') "
                              "ORDER BY obs_id DESC LIMIT 1", (name,)).fetchone()
            if last and last["fingerprint"] == mark:
                out[name] = self._observe(db, cycle, name, mark, f"{len(listing)} PDF files in {folder}", {"files": len(listing)})
                continue                                      # nothing was added or changed: no need to read 1,500 files again
            off = self._breaker(db, f"source:{name}")
            if off:
                out[name] = off
                continue
            code, tail = self._command(["eye", "scan", "--source", "egazette", "--snapshots", folder])
            self._result(db, f"source:{name}", code == 0, tail[-300:])
            scan = db.execute("SELECT scan_id, counts FROM lexsentinel_source_scans WHERE source='egazette' ORDER BY scan_id DESC LIMIT 1").fetchone()
            if code:
                self._observe(db, cycle, name, None, tail[-300:], change="failed")
                out[name] = f"failed: {tail[-200:]}"
                continue
            out[name] = self._observe(db, cycle, name, mark, f"{len(listing)} PDF files in {folder}",
                                      json.loads(scan["counts"] or "{}") if scan else {}, scan and str(scan["scan_id"]))
        return out

    def step_timeline(self, db, cycle):
        code, tail = self._command(["timeline", "build"])
        if code:
            raise RuntimeError(f"timeline failed (exit {code}): {tail[-300:]}")
        events = [tuple(r) for r in db.execute("SELECT event, COUNT(*) FROM lexsentinel_law_events GROUP BY event ORDER BY event")]
        return {"timeline": self._observe(db, cycle, "library:timeline", _sha(json.dumps(events)), "lexsentinel_law_events",
                                          dict(events))}

    def step_tests(self, db, cycle, tier=None):
        from . import testing
        result = testing.run(self.paths, tier=tier or "quick", cycle_id=cycle)
        return {"outcome": result["outcome"], "regressions": result.get("regressions", [])[:20],
                "suites": {name: s["outcome"] for name, s in result["suites"].items()}}

    def step_implement(self, db, cycle):
        """A failing unit test becomes a problem; a correction is developed in an isolated workspace. Never merged."""
        rules = self.policy["implement"]
        if not rules.get("enabled"):
            return {"skipped": "implementation is switched off in ops_policy.json"}
        from . import autofix
        unit = db.execute("SELECT outcome, metrics, regressions FROM lexsentinel_test_runs WHERE suite='lexsentinel_unit' AND "
                          "(code_root IS NULL OR code_root=?) ORDER BY test_id DESC LIMIT 1", (str(config.ROOT),)).fetchone()
        if not unit or unit["outcome"] not in ("regression", "fail"):      # the latest run of the project's own code
            return {"problems": 0, "note": "no failing unit test to work on"}
        result = {"suites": {"lexsentinel_unit": {"outcome": unit["outcome"], "metrics": json.loads(unit["metrics"] or "{}"),
                                                  "regressions": json.loads(unit["regressions"] or "[]")}}}
        problems = autofix.problems_from_tests(result)[: rules.get("max_problems_per_cycle", 1)]
        out = {"problems": len(problems), "fixes": []}
        for problem in problems:
            off = self._breaker(db, f"fix:{problem['key']}")
            if off:
                out["fixes"].append({"problem": problem["key"], "status": off})
                continue
            fix = autofix.attempt(self.paths, problem)
            self._result(db, f"fix:{problem['key']}", fix.get("status") in ("ready_for_review", "not_reproduced", "refused"),
                         fix.get("note") or fix.get("status"))
            out["fixes"].append({"problem": problem["key"], "fix": fix.get("fix_id"), "status": fix.get("status"),
                                 "attempts": fix.get("attempts"), "patch": fix.get("patch_path")})
        return out

    def step_validate(self, db, cycle, fix_id=None):
        """Every patch that waits for review is tested again in its own workspace, against the real library read-only."""
        from . import testing
        rows = db.execute("SELECT fix_id, worktree FROM lexsentinel_fixes WHERE status='ready_for_review'"
                          + (" AND fix_id=?" if fix_id else ""), (fix_id,) if fix_id else ()).fetchall()
        out = {}
        for row in rows:
            if not row["worktree"] or not Path(row["worktree"]).is_dir():
                out[row["fix_id"]] = "its workspace is gone: cannot be validated"
                continue
            result = testing.run(self.paths, tier="quick", code_root=Path(row["worktree"]), cycle_id=cycle,
                                 only=["lexsentinel_unit", "lexsentinel_real"])
            verdict = result["outcome"]
            with db:
                db.execute("UPDATE lexsentinel_fixes SET note=COALESCE(note,'') || ? WHERE fix_id=?",
                           (f" | validated {store.now()}: {verdict}", row["fix_id"]))
                store.record(db, "fix", row["fix_id"], "validated", None, verdict, actor="ops",
                             note="; ".join(result.get("regressions", []))[:300])
            out[row["fix_id"]] = verdict
        return out

    def step_findings(self, db, cycle):
        return analyze(db, cycle, self.policy)

    # ------------------------------------------------------------------ cycles
    def run(self, mode, trigger="manual", resume=None, **options):
        """One cycle of `mode`. Each step is recorded; a step that fails does not stop the steps after it."""
        steps = ORDER[mode]
        with OpsLock(self.paths, f"{mode} ({trigger})"):
            db = store.open_db(self.paths)
            try:
                recover(db)
                done = set()
                if resume:
                    cycle = resume
                    done = {r[0] for r in db.execute("SELECT name FROM lexsentinel_ops_steps WHERE cycle_id=? AND outcome='finished'", (cycle,))}
                    with db:
                        db.execute("UPDATE lexsentinel_ops_cycles SET outcome=NULL, finished=NULL WHERE cycle_id=?", (cycle,))
                        store.record(db, "cycle", cycle, "resumed", None, ",".join(sorted(done)), actor="ops")
                else:
                    with db:
                        cycle = db.execute("INSERT INTO lexsentinel_ops_cycles(mode, trigger, started) VALUES(?,?,?)",
                                           (mode, trigger, store.now())).lastrowid
                summary, failed = {}, []
                for name in steps:
                    if name in done:
                        summary[name] = "done before the restart"
                        continue
                    with db:
                        step = db.execute("INSERT INTO lexsentinel_ops_steps(cycle_id, name, started, attempts) VALUES(?,?,?,1)",
                                          (cycle, name, store.now())).lastrowid
                    try:
                        kwargs = {k: v for k, v in options.items() if (name, k) in (("tests", "tier"), ("validate", "fix_id")) and v}
                        detail = getattr(self, f"step_{name}")(db, cycle, **kwargs)
                        outcome = "finished"
                    except store.Busy as busy:
                        detail, outcome = {"busy": str(busy)}, "skipped"
                        failed.append(name)
                    except Exception as error:               # recorded; the cycle goes on with the next step
                        log.warning("event=ops_step_failed cycle=%s step=%s error=%r", cycle, name, error)
                        detail, outcome = {"error": repr(error)[:500]}, "failed"
                        failed.append(name)
                    with db:
                        db.execute("UPDATE lexsentinel_ops_steps SET finished=?, outcome=?, detail=? WHERE step_id=?",
                                   (store.now(), outcome, json.dumps(detail, ensure_ascii=False, default=str)[:20000], step))
                    summary[name] = detail
                brief = _brief(summary, failed)
                with db:
                    db.execute("UPDATE lexsentinel_ops_cycles SET finished=?, outcome=?, summary=? WHERE cycle_id=?",
                               (store.now(), "failed" if len(failed) == len(steps) else "finished",
                                json.dumps(brief, ensure_ascii=False, default=str), cycle))
                return {"cycle": cycle, "mode": mode, "outcome": "failed" if len(failed) == len(steps) else "finished",
                        "failed_steps": failed, "summary": brief, "steps": summary}
            finally:
                db.close()


def _brief(summary, failed):
    found = summary.get("findings") if isinstance(summary.get("findings"), dict) else {}
    tests = summary.get("tests") if isinstance(summary.get("tests"), dict) else {}
    fixes = (summary.get("implement") or {}).get("fixes", []) if isinstance(summary.get("implement"), dict) else []
    return {"failed_steps": failed, "new_findings": found.get("new"), "resolved_findings": found.get("resolved"),
            "open_findings": found.get("open"), "pending_decisions": found.get("pending_decisions"),
            "tests": tests.get("outcome"), "regressions": len(tests.get("regressions") or []),
            "fixes_attempted": len(fixes), "fixes_ready": sum(1 for f in fixes if f.get("status") == "ready_for_review"),
            "sources": summary.get("sources") if isinstance(summary.get("sources"), dict) else None}


def recover(db):
    """A cycle left "running" by a restart or a crash is marked interrupted (this is only called under the cycle lock,
    so no other cycle can really be running)."""
    stale = [r[0] for r in db.execute("SELECT cycle_id FROM lexsentinel_ops_cycles WHERE finished IS NULL")]
    with db:
        for cycle in stale:
            db.execute("UPDATE lexsentinel_ops_steps SET outcome='interrupted', finished=? WHERE cycle_id=? AND finished IS NULL",
                       (store.now(), cycle))
            db.execute("UPDATE lexsentinel_ops_cycles SET outcome='interrupted', finished=? WHERE cycle_id=?", (store.now(), cycle))
            store.record(db, "cycle", cycle, "outcome", None, "interrupted", actor="ops", note="found unfinished at the next start")
    return stale


# ---------------------------------------------------------------------- findings
def _priority(kind, confidence, affected):
    return round(IMPACT[kind] * CONFIDENCE[confidence] * (1 + math.log10(1 + max(0, affected or 0))), 3)


def collect_findings(db, policy):
    """Everything that deserves attention, from the tables the abilities already keep. (kind, key, title, confidence,
    affected, evidence, needs). `needs` names the human decision when one is required; the engine never takes it."""
    from . import immune
    out = []
    for a in immune.alerts(db, top=1_000_000):
        if a["library_doc"] and a["level"] in ("strong", "single judgment") and not a["decision"]:
            out.append(("precedent_alert", a["authority"], a["title"], "high" if a["level"] == "strong" else "medium", a["cited_by"],
                        {"level": a["level"], "said_by": a["said_by"], "treatments": a["treatments"]},
                        "a person records its standing (immune review); the words of later judgments are evidence, not a ruling"))
    for r in db.execute("SELECT source, item_id, kind, title, classification, evidence FROM lexsentinel_source_items "
                        "WHERE review='pending' AND classification IN ('potential_amendment','uncertain_identity','new','possible_duplicate')"):
        why = (json.loads(r["evidence"] or "{}").get("why") or [""])[0]
        amends = json.loads(r["evidence"] or "{}").get("amends")
        if r["classification"] == "potential_amendment":
            out.append(("potential_amendment", f"{r['source']}:{r['item_id']}", r["title"], "medium", 1, {"why": why},
                        "a person checks whether the library's copy is out of date (eye review)"))
        elif r["classification"] == "new" and (r["kind"] == "judgment" or not amends):
            out.append(("new_from_source", f"{r['source']}:{r['item_id']}", r["title"], "medium", 1, {"why": why},
                        "a person decides whether it belongs in the library (eye review)"))
        elif r["classification"] == "uncertain_identity":
            out.append(("uncertain_source_item", f"{r['source']}:{r['item_id']}", r["title"], "low", 1, {"why": why},
                        "a person looks: it could not be matched or checked (eye review)"))
    for r in db.execute("SELECT gap_id, title, citing_docs, kind FROM lexsentinel_gaps WHERE state='open' AND status='potentially_missing' "
                        "AND kind IN ('act','constitution') ORDER BY priority DESC LIMIT ?", (policy.get("findings_top", 200),)):
        out.append(("missing_law", r["gap_id"], r["title"], "high" if (r["citing_docs"] or 0) >= 50 else "medium", r["citing_docs"],
                    {"cited_by_documents": r["citing_docs"]}, "an official copy has to be obtained and go through the collection steps"))
    needs = {"source_found": "retrieve the file", "retrieved": "A PERSON signs it as verified (after the Verifier)",
             "verified": "a person stages it", "staged": "a lawyer approves the ticket", "approved": "a person runs the ingestion"}
    for r in db.execute("SELECT c.item_id, c.stage, g.title, g.citing_docs FROM lexsentinel_collection c JOIN lexsentinel_gaps g USING(gap_id) "
                        "WHERE c.stage NOT IN ('ingested','rejected')"):
        out.append(("pending_decision", f"collection:{r['item_id']}", f"{r['title']} (at '{r['stage']}')", "high", r["citing_docs"],
                    {"stage": r["stage"]}, needs.get(r["stage"], "a person decides")))
    for r in db.execute("SELECT v.version_id, v.act_title, v.text_as_on FROM lexsentinel_act_versions v WHERE v.source_class!='library' "
                        "AND NOT EXISTS (SELECT 1 FROM lexsentinel_history h WHERE h.entity='act_version' AND h.entity_id=CAST(v.version_id AS TEXT) "
                        "AND h.field='confirmed')"):
        out.append(("unconfirmed_version", str(r["version_id"]), f"{r['act_title']} as on {r['text_as_on']}", "medium", 1, {},
                    "a person confirms the copy is the official text (timeline version-confirm)"))
    for r in db.execute("SELECT name, failures, last_error FROM lexsentinel_circuit WHERE state='open'"):
        out.append(("source_failure", r["name"], f"{r['name']} is switched off after {r['failures']} failures", "high", 1,
                    {"last_error": r["last_error"]}, "a person looks at why it keeps failing"))
    latest = db.execute("SELECT suite, outcome, regressions FROM lexsentinel_test_runs WHERE test_id IN "
                        "(SELECT MAX(test_id) FROM lexsentinel_test_runs WHERE code_root IS NULL OR code_root=? GROUP BY suite)",
                        (str(config.ROOT),)).fetchall()
    for r in latest:
        if r["outcome"] in ("regression", "fail"):
            found = json.loads(r["regressions"] or "[]")
            out.append(("regression", r["suite"], f"{r['suite']}: {r['outcome']}", "high", len(found) or 1, {"what": found[:10]}, None))
    still_failing = any(r["suite"] == "lexsentinel_unit" and r["outcome"] in ("regression", "fail") for r in latest)
    for r in db.execute("SELECT fix_id, problem, status, patch_path, attempts FROM lexsentinel_fixes WHERE status IN ('ready_for_review','failed')"):
        if r["status"] == "ready_for_review":
            out.append(("patch_review", str(r["fix_id"]), f"patch for: {str(r['problem'])[:160]}", "medium", 1, {"patch": r["patch_path"]},
                        "a person reviews the patch and decides whether to apply it; nothing was merged"))
        elif still_failing:                                  # a failed attempt matters only while the test still fails
            out.append(("defect", str(r["fix_id"]), f"could not be corrected automatically: {str(r['problem'])[:160]}", "high", 1,
                        {"attempts": r["attempts"]}, "a person looks at the defect; the engine stopped trying"))
    return out


def analyze(db, cycle, policy):
    """Record the findings of this cycle: new ones, ones still open, and ones that are no longer there (resolved)."""
    stamp, found = store.now(), collect_findings(db, policy)
    before = {(r[0], r[1]) for r in db.execute("SELECT kind, key FROM lexsentinel_findings WHERE resolved_at IS NULL")}
    known = {(r[0], r[1]) for r in db.execute("SELECT kind, key FROM lexsentinel_findings")}
    seen, new = set(), 0
    with db:
        for kind, key, title, confidence, affected, evidence, needs in found:
            seen.add((kind, key))
            new += (kind, key) not in known
            db.execute("INSERT INTO lexsentinel_findings(kind, key, title, priority, impact, confidence, affected, evidence, needs, "
                       "first_seen, last_seen, first_cycle, last_cycle) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) "
                       "ON CONFLICT(kind, key) DO UPDATE SET title=excluded.title, priority=excluded.priority, confidence=excluded.confidence, "
                       "affected=excluded.affected, evidence=excluded.evidence, needs=excluded.needs, last_seen=excluded.last_seen, "
                       "last_cycle=excluded.last_cycle, resolved_at=NULL",
                       (kind, key, (title or "")[:300], _priority(kind, confidence, affected), str(IMPACT[kind]), confidence, affected,
                        json.dumps(evidence, ensure_ascii=False)[:2000], needs, stamp, stamp, cycle, cycle))
        gone = before - seen
        for kind, key in gone:
            db.execute("UPDATE lexsentinel_findings SET resolved_at=? WHERE kind=? AND key=?", (stamp, kind, key))
    by_kind = dict(db.execute("SELECT kind, COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL GROUP BY kind"))
    return {"new": new, "resolved": len(gone), "open": len(seen), "by_kind": by_kind,
            "pending_decisions": db.execute("SELECT COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL AND needs IS NOT NULL").fetchone()[0]}


# ---------------------------------------------------------------------- what is due, and status
def last_finished(db, modes):
    marks = ",".join("?" * len(modes))
    row = db.execute(f"SELECT finished FROM lexsentinel_ops_cycles WHERE outcome='finished' AND mode IN ({marks}) "
                     "ORDER BY cycle_id DESC LIMIT 1", modes).fetchone()
    return row[0] if row else None


def due(db, policy):
    observed, tested = _days_since(last_finished(db, OBSERVING)), _days_since(last_finished(db, TESTING))
    return {"observe": observed is None or observed >= policy["observe_every_days"],
            "test": tested is None or tested >= policy["test_every_days"],
            "last_observation": last_finished(db, OBSERVING), "last_test": last_finished(db, TESTING)}


def tick(paths=None, policy=None, in_process=False):
    """What the scheduled task runs. Resumes an interrupted cycle if it is recent; else starts what is due; else nothing."""
    engine = Engine(paths, policy, in_process)
    db = store.open_db(engine.paths)
    try:
        what = due(db, engine.policy)
        broken = db.execute("SELECT cycle_id, mode, started, outcome FROM lexsentinel_ops_cycles ORDER BY cycle_id DESC LIMIT 1").fetchone()
        resumed = broken and db.execute("SELECT 1 FROM lexsentinel_history WHERE entity='cycle' AND entity_id=? AND field='resumed'",
                                        (str(broken["cycle_id"]),)).fetchone()      # a cycle is resumed once, never in a loop
    finally:
        db.close()
    try:
        if broken and (broken["outcome"] in (None, "interrupted")) and not resumed and \
                (_days_since(broken["started"]) or 99) * 24 <= engine.policy["resume_within_hours"]:
            return {"did": f"resumed cycle {broken['cycle_id']}", **engine.run(broken["mode"], "schedule", resume=broken["cycle_id"])}
        if what["observe"]:
            return {"did": "cycle (observation was due)", **engine.run("cycle", "schedule")}
        if what["test"]:
            return {"did": "test (testing was due)", **engine.run("test", "schedule")}
    except store.Busy as busy:
        return {"did": "nothing", "why": str(busy)}
    return {"did": "nothing", "why": "nothing is due", **what}


def status(paths=None, policy=None):
    paths, policy = paths or config.Paths(), policy or config.ops_policy()
    db = store.open_db(paths)
    try:
        what = due(db, policy)
        nxt = lambda last, days: (datetime.fromisoformat(last) + timedelta(days=days)).isoformat(timespec="minutes") if last else "now"   # noqa: E731
        return {
            "last_observation": what["last_observation"], "next_observation_due": nxt(what["last_observation"], policy["observe_every_days"]),
            "last_test": what["last_test"], "next_test_due": nxt(what["last_test"], policy["test_every_days"]),
            "recent_cycles": [dict(r) for r in db.execute("SELECT cycle_id, mode, trigger, started, finished, outcome FROM "
                                                          "lexsentinel_ops_cycles ORDER BY cycle_id DESC LIMIT 6")],
            "sources": {n: ("monitored" if r.get("automated_access_permitted") else "blocked by policy")
                        for n, r in (config.policy().get("sources") or {}).items()},
            "switched_off": [dict(r) for r in db.execute("SELECT name, failures, last_error FROM lexsentinel_circuit WHERE state='open'")],
            "tests": [dict(r) for r in db.execute("SELECT suite, outcome, finished FROM lexsentinel_test_runs WHERE test_id IN "
                                                  "(SELECT MAX(test_id) FROM lexsentinel_test_runs GROUP BY suite) ORDER BY suite")],
            "baselines": [r[0] for r in db.execute("SELECT suite FROM lexsentinel_baselines ORDER BY suite")],
            "open_findings": dict(db.execute("SELECT kind, COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL GROUP BY kind")),
            "top_findings": [dict(r) for r in db.execute("SELECT kind, title, priority, needs FROM lexsentinel_findings WHERE resolved_at IS NULL "
                                                         "ORDER BY priority DESC LIMIT 8")],
            "pending_human_decisions": db.execute("SELECT COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL AND needs IS NOT NULL").fetchone()[0],
            "fixes": [dict(r) for r in db.execute("SELECT fix_id, status, attempts, problem, patch_path FROM lexsentinel_fixes ORDER BY fix_id DESC LIMIT 5")]}
    finally:
        db.close()
