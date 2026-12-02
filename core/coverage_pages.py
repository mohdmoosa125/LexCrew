"""The Coverage page: how complete the law library is, from LexSentinel's latest run.

Reads only. It opens the judgment database in SQLite's read-only mode and reads the lexsentinel_* tables
(and the library's own lists for titles). It does not import LexSentinel, so the chatbot never depends on
it: if LexSentinel has never run, or its tables are damaged, this page says so and nothing else is affected.
"""
import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DB = ROOT / "library" / "judgments" / "judgments.db"
ACTS = ROOT / "library" / "acts" / "documents" / "documents.jsonl"
SENTINEL = ROOT / "lexsentinel"            # only its two JSON policy files are read, as plain files
LAWS = ("act", "constitution", "rule", "regulation", "provision", "notification")
KEEP_SECONDS = 60
router = APIRouter()
_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()


def _act_titles():
    titles = {}
    try:
        for line in ACTS.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            titles[f"act:{d['source_file']}"] = (d.get("act_title"), d.get("act_year"), d.get("document_type"))
    except (OSError, ValueError, KeyError):
        pass
    return titles


def _rows(db, sql, args=()):
    db.row_factory = sqlite3.Row
    return [dict(r) for r in db.execute(sql, args)]


def collect():
    """Every number on the page, straight from the database."""
    if not DB.is_file():
        return {"available": False, "why": "The judgment library is not on this computer."}
    db = sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='lexsentinel_mentions'").fetchone():
            return {"available": False, "why": "LexSentinel has not been run yet (python -m lexsentinel run)."}
        out = {"available": True}
        out["last_run"] = _rows(db, "SELECT command, started, finished, outcome FROM lexsentinel_runs ORDER BY run_id DESC LIMIT 1")
        stores = _rows(db, "SELECT store, COUNT(*) AS documents, SUM(scanned_at IS NOT NULL) AS read FROM lexsentinel_docs "
                           "WHERE present=1 GROUP BY store")
        out["documents"] = {s["store"]: s for s in stores}
        out["total_documents"] = sum(s["documents"] for s in stores)
        status = {r["status"]: r for r in _rows(db, "SELECT m.status AS status, SUM(m.count) AS refs, COUNT(*) AS links "
                                                    "FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) "
                                                    "WHERE d.present=1 AND COALESCE(m.status,'') != 'self' GROUP BY m.status")}
        total = sum(r["refs"] or 0 for r in status.values())
        count = lambda name: (status.get(name) or {}).get("refs") or 0       # noqa: E731
        out["citations"] = {"total": total, "resolved": count("available"), "missing": count("potentially_missing"),
                            "ambiguous": count("ambiguous"), "unclear": count("unresolved"), "outside": count("unsupported"),
                            "read_wrongly": count("extraction_failure")}
        out["coverage_percent"] = round(100 * count("available") / total, 1) if total else None
        checkable = count("available") + count("potentially_missing")
        out["coverage_of_checkable_percent"] = round(100 * count("available") / checkable, 1) if checkable else None
        out["open_gaps"] = _rows(db, "SELECT status, kind, COUNT(*) AS gaps FROM lexsentinel_gaps WHERE state='open' "
                                     "GROUP BY status, kind ORDER BY gaps DESC")
        marks = ",".join("?" * len(LAWS))
        out["missing_laws"] = _rows(db, f"SELECT gap_id, title, kind, citing_docs FROM lexsentinel_gaps WHERE state='open' "
                                        f"AND status='potentially_missing' AND kind IN ({marks}) ORDER BY priority DESC LIMIT 15", LAWS)
        out["missing_judgments"] = _rows(db, "SELECT gap_id, title, citing_docs FROM lexsentinel_gaps WHERE state='open' "
                                             "AND status='potentially_missing' AND kind='case' ORDER BY citing_docs DESC LIMIT 10")
        old = "kind='act' AND status='potentially_missing' AND state='open' AND CAST(substr(authority_id, -4) AS INTEGER) BETWEEN 1800 AND 1949"
        out["historical_acts"] = {
            "count": db.execute(f"SELECT COUNT(*) FROM lexsentinel_gaps WHERE {old}").fetchone()[0],
            "top": _rows(db, f"SELECT title, citing_docs FROM lexsentinel_gaps WHERE {old} ORDER BY citing_docs DESC LIMIT 8")}
        out["pending_review"] = {
            "could_be_more_than_one": db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open' AND status='ambiguous'").fetchone()[0],
            "being_collected": db.execute("SELECT COUNT(*) FROM lexsentinel_collection WHERE stage NOT IN ('ingested','rejected')").fetchone()[0],
            "model_suggestions": db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open' AND suggestion IS NOT NULL").fetchone()[0]}
        eye = db.execute("SELECT 1 FROM sqlite_master WHERE name='lexsentinel_source_items'").fetchone()
        out["official_sources"] = _rows(db, "SELECT source, classification, COUNT(*) AS n FROM lexsentinel_source_items "
                                            "WHERE review='pending' AND classification NOT IN ('unchanged') "
                                            "GROUP BY source, classification ORDER BY n DESC") if eye else []
        has = lambda name: db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None   # noqa: E731
        out["discoveries"] = _rows(db, "SELECT source, title, classification, enacted, updated, url FROM lexsentinel_source_items "
                                       "WHERE review='pending' AND classification IN ('new','potential_amendment') "
                                       "ORDER BY last_changed DESC LIMIT 10") if has("lexsentinel_source_items") else []
        out["scans"] = _rows(db, "SELECT s.source, s.mode, s.finished, s.outcome, (SELECT COUNT(*) FROM lexsentinel_source_items i "
                                 "WHERE i.source=s.source AND i.classification='source_retrieval_failure') AS failures "
                                 "FROM lexsentinel_source_scans s WHERE s.scan_id IN (SELECT MAX(scan_id) FROM lexsentinel_source_scans "
                                 "GROUP BY source)") if has("lexsentinel_source_scans") else []
        out["pipeline"] = _rows(db, "SELECT c.stage, COUNT(*) AS items FROM lexsentinel_collection c GROUP BY c.stage")
        out["pending_verification"] = db.execute(
            "SELECT COUNT(*) FROM lexsentinel_collection c WHERE c.stage='retrieved'").fetchone()[0]
        out["pending_approval"] = db.execute(
            "SELECT COUNT(*) FROM lexsentinel_collection WHERE stage='staged'").fetchone()[0]
        out["ingestions"] = _rows(db, "SELECT at, entity_id AS item, new AS result, note FROM lexsentinel_history WHERE entity='collection' "
                                      "AND field IN ('ingestion','post_ingestion') ORDER BY id DESC LIMIT 8")
        if has("lexsentinel_treatments"):
            alerts = _rows(db, "SELECT f.authority_id AS authority, a.library_doc AS doc, a.title AS title, a.citing_docs AS cited_by, "
                               "COUNT(DISTINCT t.doc_id) AS said_by FROM lexsentinel_treatments t JOIN lexsentinel_forms f USING(form_key) "
                               "LEFT JOIN lexsentinel_authorities a ON a.authority_id=f.authority_id "
                               "WHERE t.treatment IN ('overruled','partly_overruled','not_good_law','reversed') "
                               "AND t.doc_id != COALESCE(a.library_doc, '') AND t.location NOT LIKE '%headnote%' "
                               "GROUP BY f.authority_id ORDER BY said_by DESC, cited_by DESC LIMIT 10")
            for a in alerts:
                if a["doc"] and not a["title"]:
                    row = db.execute("SELECT json_extract(data,'$.title'), json_extract(data,'$.date') FROM cases WHERE case_id=?",
                                     (a["doc"],)).fetchone()
                    a["title"] = f"{row[0]} ({row[1]})" if row else a["doc"]
            out["precedent_alerts"] = alerts
            out["precedent_decisions"] = db.execute("SELECT COUNT(*) FROM lexsentinel_precedent_status").fetchone()[0]                 if has("lexsentinel_precedent_status") else 0
        else:
            out["precedent_alerts"], out["precedent_decisions"] = [], 0
        out["timeline"] = _rows(db, "SELECT event, COUNT(*) AS n FROM lexsentinel_law_events GROUP BY event") if has("lexsentinel_law_events") else []
        out["repeals"] = _rows(db, "SELECT act_title, other_title, source FROM lexsentinel_law_events WHERE event='repealed_by' "
                                   "ORDER BY id DESC LIMIT 6") if has("lexsentinel_law_events") else []
        out["act_versions"] = _rows(db, "SELECT act_title, text_as_on, source_class, COALESCE(source_site, library_doc) AS source "
                                        "FROM lexsentinel_act_versions ORDER BY act_title, text_as_on") if has("lexsentinel_act_versions") else []
        try:
            policy = json.loads((SENTINEL / "source_policy.json").read_text(encoding="utf-8"))
            out["library_copy_date"] = (policy.get("library") or {}).get("acts_obtained")
        except (OSError, ValueError):
            out["library_copy_date"] = None
        out["recently_closed"] = _rows(db, "SELECT g.title, h.at, h.note FROM lexsentinel_history h JOIN lexsentinel_gaps g "
                                           "ON g.gap_id=h.entity_id WHERE h.entity='gap' AND h.new='closed' ORDER BY h.id DESC LIMIT 8")
        titles = _act_titles()
        recent = _rows(db, "SELECT doc_id, store, scanned_at, first_seen FROM lexsentinel_docs WHERE present=1 "
                           "ORDER BY first_seen DESC, scanned_at DESC LIMIT 10")
        for r in recent:
            if r["doc_id"] in titles:
                r["title"] = titles[r["doc_id"]][0]
            else:
                row = db.execute("SELECT json_extract(data,'$.title'), json_extract(data,'$.date') FROM cases WHERE case_id=?",
                                 (r["doc_id"],)).fetchone()
                r["title"] = f"{row[0]} ({row[1]})" if row else r["doc_id"]
        out["recently_added"] = recent
        out["library_data_errors"] = db.execute(
            "SELECT COUNT(*) FROM (SELECT json_extract(data,'$.neutral_citation') n FROM cases WHERE n IS NOT NULL "
            "GROUP BY n HAVING COUNT(*) > 1)").fetchone()[0]
        try:
            out["operations"] = operations(db)
        except Exception as error:                # noqa: BLE001  (this part must never take the rest of the page down)
            out["operations"] = {"available": False, "why": f"The autonomous operations tables could not be read: {error}"}
        return out
    except sqlite3.Error as error:
        return {"available": False, "why": f"LexSentinel's tables could not be read: {error}"}
    finally:
        db.close()


# ------------------------------------------------------------------ autonomous operations
# What the engine did by itself, what it only recommends, and what waits for a person. Every block works when its
# table is empty or not there yet (an older layout): a missing table reads as "nothing".
OBSERVING, TESTING = ("observe", "maintain", "cycle"), ("test", "cycle")
HEALTH_SUITES = (("library_invariants", "Law library (ingestion) checks"), ("index_consistency", "Search index checks"))
COLLECTION_NEEDS = {"retrieved": ("Documents waiting for verification", "python -m lexsentinel verify <item>, then a person signs it"),
                    "staged": ("Documents waiting for a lawyer's approval", "the Lawyer desk review queue")}


def _try(db, sql, args=()):
    try:
        return _rows(db, sql, args)
    except sqlite3.Error:
        return []


def _one(db, sql, args=(), default=0):
    try:
        row = db.execute(sql, args).fetchone()
    except sqlite3.Error:
        return default
    return default if row is None or row[0] is None else row[0]


def _json(text, default):
    try:
        value = json.loads(text) if text else default
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def _file(name):
    try:
        value = json.loads((SENTINEL / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _due(last, days, now):
    """When the next one is due: the last one plus the number of days in ops_policy.json."""
    if not last:
        return {"last": None, "next_due": None, "due_now": True}
    try:
        following = datetime.fromisoformat(last) + timedelta(days=float(days))
        return {"last": last, "next_due": following.isoformat(timespec="seconds"), "due_now": following <= now}
    except (TypeError, ValueError):
        return {"last": last, "next_due": None, "due_now": None}


def _short(text, limit=170):
    """The first sentence of a policy reason, short enough for one table row."""
    text = " ".join(str(text or "").split())
    first = text.split(". ")[0]
    first = first if len(first) >= 30 else text
    return first if len(first) <= limit else first[:limit - 1].rstrip() + "…"


def _same_code(code_root):
    """A test run of the project's own code (not of a trial copy made while trying a fix)."""
    if not code_root:
        return True
    try:
        return Path(code_root).resolve() == ROOT.resolve()
    except OSError:
        return False


def operations(db, now=None):
    now = now or datetime.now()
    week = (now - timedelta(days=7)).isoformat(timespec="seconds")
    ops_policy, source_policy = _file("ops_policy.json"), _file("source_policy.json")
    observe_days, test_days = ops_policy.get("observe_every_days", 7), ops_policy.get("test_every_days", 1)
    schedule = ops_policy.get("schedule") if isinstance(ops_policy.get("schedule"), dict) else {}

    def last_finished(modes):
        marks = ",".join("?" * len(modes))
        rows = _try(db, f"SELECT cycle_id, finished FROM lexsentinel_ops_cycles WHERE outcome='finished' AND mode IN ({marks}) "
                        "ORDER BY cycle_id DESC LIMIT 1", modes)
        return rows[0] if rows else {"cycle_id": None, "finished": None}

    # -- completed: observation
    observed = last_finished(OBSERVING)
    observation = {**_due(observed["finished"], observe_days, now), "cycle_id": observed["cycle_id"], "every_days": observe_days}
    looks = _try(db, "SELECT source, at, change, provenance FROM lexsentinel_observations WHERE obs_id IN "
                     "(SELECT MAX(obs_id) FROM lexsentinel_observations GROUP BY source) ORDER BY source")
    observation["latest_by_source"] = looks
    observation["in_last_cycle"] = {r["change"] or "unknown": r["n"] for r in _try(
        db, "SELECT change, COUNT(*) AS n FROM lexsentinel_observations WHERE cycle_id=? GROUP BY change", (observed["cycle_id"],))}

    # -- completed: tests (latest run of each suite, on the project's own code)
    baselines = {r["suite"]: r for r in _try(db, "SELECT suite, recorded_at, recorded_by FROM lexsentinel_baselines")}
    suites = {}
    for r in _try(db, "SELECT test_id, cycle_id, suite, tier, code_root, started, finished, outcome, metrics, regressions "
                      "FROM lexsentinel_test_runs ORDER BY test_id DESC LIMIT 2000"):
        if r["suite"] in suites or not _same_code(r["code_root"]):
            continue
        found = _json(r["regressions"], [])
        suites[r["suite"]] = {"suite": r["suite"], "tier": r["tier"], "finished": r["finished"] or r["started"], "outcome": r["outcome"],
                              "regressions": len(found), "regression_list": [str(x)[:200] for x in found[:5]],
                              "metrics": _json(r["metrics"], {}), "baseline": r["suite"] in baselines,
                              "baseline_recorded_at": (baselines.get(r["suite"]) or {}).get("recorded_at")}
    latest = sorted(suites.values(), key=lambda s: s["suite"])
    tested = last_finished(TESTING)
    last_test = max([s["finished"] for s in latest if s["finished"] and s["outcome"] != "not_run"] + [tested["finished"] or ""]) or None
    outcomes = {}
    for s in latest:
        outcomes[s["outcome"] or "running"] = outcomes.get(s["outcome"] or "running", 0) + 1
    tests = {**_due(last_test, test_days, now), "every_days": test_days, "suites": [{k: v for k, v in s.items() if k != "metrics"} for s in latest],
             "outcomes": outcomes, "suites_run": sum(1 for s in latest if s["outcome"] != "not_run"),
             "with_regression": sum(1 for s in latest if s["outcome"] in ("regression", "fail")),
             "baselines": len(baselines)}
    health = []
    for suite, label in HEALTH_SUITES:
        run = suites.get(suite)
        health.append({"suite": suite, "label": label, "outcome": run["outcome"] if run else None,
                       "finished": run["finished"] if run else None, "regressions": run["regressions"] if run else 0,
                       "metrics": {k: v for k, v in (run["metrics"] if run else {}).items() if isinstance(v, (int, float, str, bool))}})

    # -- status: sources and circuit breakers
    monitored, blocked = [], []
    for name, rules in sorted((source_policy.get("sources") or {}).items()):
        rules = rules if isinstance(rules, dict) else {}
        allowed = rules.get("automated_access_permitted") is True
        seen = next((o for o in looks if o["source"] == name), {})
        entry = {"source": name, "reason": _short(rules.get("permission_reference") if allowed else rules.get("why")),
                 "last_look": seen.get("at"), "last_change": seen.get("change")}
        (monitored if allowed else blocked).append(entry)
    circuits = _try(db, "SELECT name, failures, opened_at, last_error FROM lexsentinel_circuit WHERE state='open' ORDER BY name")
    for c in circuits:
        c["last_error"] = _short(c["last_error"])

    # -- completed: what was recorded in the last 7 days
    gaps = {"discovered": _one(db, "SELECT COUNT(*) FROM lexsentinel_gaps WHERE discovered_at >= ?", (week,)),
            "resolved": _one(db, "SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='closed' AND updated_at >= ?", (week,)),
            "dismissed_by_a_person": _one(db, "SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='dismissed' AND updated_at >= ?", (week,)),
            "open_now": _one(db, "SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open'")}
    unconfirmed_sql = ("FROM lexsentinel_act_versions v WHERE v.source_class != 'library' AND NOT EXISTS (SELECT 1 FROM lexsentinel_history h "
                       "WHERE h.entity='act_version' AND h.entity_id=CAST(v.version_id AS TEXT) AND h.field='confirmed')")
    unconfirmed = _try(db, f"SELECT v.version_id, v.act_title, v.text_as_on {unconfirmed_sql} ORDER BY v.version_id DESC LIMIT 5")
    law = {"amendment_events_7_days": _try(db, "SELECT event, COUNT(*) AS n FROM lexsentinel_law_events WHERE recorded_at >= ? "
                                               "GROUP BY event ORDER BY n DESC", (week,)),
           "versions_total": _one(db, "SELECT COUNT(*) FROM lexsentinel_act_versions"),
           "versions_registered_7_days": _one(db, "SELECT COUNT(*) FROM lexsentinel_act_versions WHERE registered_at >= ?", (week,)),
           "versions_not_confirmed": _one(db, f"SELECT COUNT(*) {unconfirmed_sql}"),
           "possible_amendments_found_7_days": _one(db, "SELECT COUNT(*) FROM lexsentinel_source_items WHERE "
                                                        "classification='potential_amendment' AND first_seen >= ?", (week,)),
           "possible_amendments_waiting": _one(db, "SELECT COUNT(*) FROM lexsentinel_source_items WHERE "
                                                   "classification='potential_amendment' AND review='pending'")}

    # -- completed: repair attempts. A patch that passed its tests is NOT applied: it waits for a person (see pending).
    fixes = _try(db, "SELECT fix_id, problem_key, problem, root_cause, branch, status, attempts, developer, patch_path, diff_stat, "
                     "confidence, created, finished, note FROM lexsentinel_fixes ORDER BY fix_id DESC LIMIT 200")
    by_status = {}
    for f in fixes:
        by_status[f["status"]] = by_status.get(f["status"], 0) + 1
    ready = [f for f in fixes if f["status"] == "ready_for_review"]
    brief = lambda f: {"fix_id": f["fix_id"], "problem": _short(f["problem"] or f["problem_key"], 200), "status": f["status"],   # noqa: E731
                       "attempts": f["attempts"], "finished": f["finished"], "note": _short(f["note"], 200)}
    repairs = {"defects_taken_up": len({f["problem_key"] for f in fixes}), "attempts": len(fixes), "by_status": by_status,
               "produced_a_patch_for_review": len(ready), "still_working": by_status.get("working", 0),
               "unsuccessful": sum(by_status.get(s, 0) for s in ("failed", "not_reproduced", "refused")),
               "unsuccessful_list": [brief(f) for f in fixes if f["status"] in ("failed", "not_reproduced", "refused")][:5],
               "changes_applied_to_the_project": 0,           # by design: the engine never merges; only a person does
               "suites_failing_now": tests["with_regression"]}

    # -- completed: execution history
    cycles = _try(db, 'SELECT cycle_id, mode, "trigger" AS trigger, started, finished, outcome, summary FROM lexsentinel_ops_cycles '
                      "ORDER BY cycle_id DESC LIMIT 10")
    for c in cycles:
        c["summary"] = _json(c["summary"], {})
        c["outcome"] = c["outcome"] or "running"
        c["steps"] = _try(db, "SELECT name, started, finished, outcome, attempts FROM lexsentinel_ops_steps WHERE cycle_id=? "
                              "ORDER BY step_id", (c["cycle_id"],))
        for s in c["steps"]:
            s["outcome"] = s["outcome"] or "running"
    last_cycle = next((c for c in cycles if c["outcome"] != "running"), None)

    # -- recommended: findings. They are the engine's opinion; none of them changed the library.
    finding = "kind, key, title, priority, impact, confidence, affected, needs, first_seen, last_seen, first_cycle"
    new_cycle = observed["cycle_id"] if observed["cycle_id"] is not None else (last_cycle or {}).get("cycle_id")
    new_items = _try(db, f"SELECT {finding} FROM lexsentinel_findings WHERE first_cycle >= ? ORDER BY priority DESC LIMIT 10", (new_cycle,))
    verification = _try(db, "SELECT v.item_id, v.outcome, v.at, g.title FROM lexsentinel_verifications v "
                            "JOIN lexsentinel_collection c ON c.item_id=v.item_id LEFT JOIN lexsentinel_gaps g ON g.gap_id=c.gap_id "
                            "WHERE v.id IN (SELECT MAX(id) FROM lexsentinel_verifications GROUP BY item_id) AND v.outcome != 'pass' "
                            "AND c.stage NOT IN ('ingested','rejected') ORDER BY v.id DESC LIMIT 10")
    alert_where = ("FROM lexsentinel_treatments t JOIN lexsentinel_forms f USING(form_key) LEFT JOIN lexsentinel_authorities a "
                   "ON a.authority_id=f.authority_id WHERE t.treatment IN ('overruled','partly_overruled','not_good_law','reversed') "
                   "AND t.doc_id != COALESCE(a.library_doc, '') AND t.location NOT LIKE '%headnote%'")
    recommended = {
        "new_since_last_observation": {"cycle_id": new_cycle, "items": new_items,
                              "count": _one(db, "SELECT COUNT(*) FROM lexsentinel_findings WHERE first_cycle >= ?", (new_cycle,))},
        "open_findings": _one(db, "SELECT COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL"),
        "resolved_findings_7_days": _one(db, "SELECT COUNT(*) FROM lexsentinel_findings WHERE resolved_at >= ?", (week,)),
        "open_by_kind": _try(db, "SELECT kind, COUNT(*) AS n, SUM(needs IS NOT NULL) AS need_a_person FROM lexsentinel_findings "
                                 "WHERE resolved_at IS NULL GROUP BY kind ORDER BY n DESC"),
        "top": _try(db, f"SELECT {finding} FROM lexsentinel_findings WHERE resolved_at IS NULL ORDER BY priority DESC, last_seen DESC LIMIT 10"),
        "verification_unresolved": verification,
        "precedent_alerts": _one(db, f"SELECT COUNT(DISTINCT f.authority_id) {alert_where}"),
        "precedent_alerts_without_a_decision": _one(
            db, f"SELECT COUNT(DISTINCT f.authority_id) {alert_where} AND f.authority_id NOT IN (SELECT authority_id FROM lexsentinel_precedent_status)"),
        "possible_amendments_waiting": law["possible_amendments_waiting"]}

    # -- waiting for a person: one list
    pending = []

    def wait(what, count, how, items=()):
        if count:
            pending.append({"what": what, "count": count, "how": how, "items": [str(i) for i in items][:5]})
    for stage, (what, how) in COLLECTION_NEEDS.items():
        rows = _try(db, "SELECT c.item_id, g.title FROM lexsentinel_collection c LEFT JOIN lexsentinel_gaps g USING(gap_id) "
                        "WHERE c.stage=? ORDER BY c.updated_at DESC", (stage,))
        wait(what, len(rows), how, [f"item {r['item_id']}: {r['title'] or ''}" for r in rows])
    wait("Dated versions of Acts not yet confirmed by a person", law["versions_not_confirmed"], "python -m lexsentinel timeline version-confirm",
         [f"{v['act_title']} as on {v['text_as_on']}" for v in unconfirmed])
    for f in ready:
        pending.append({"what": f"Patch waiting for a person's review (not applied): {_short(f['problem'] or f['problem_key'], 160)}",
                        "count": 1, "kind": "patch_review", "fix_id": f["fix_id"],
                        "how": "read the patch, then apply it by hand or discard it; the engine never merges",
                        "items": [x for x in (f["patch_path"], f["branch"] and f"branch {f['branch']}", f["diff_stat"]) if x][:5]})
    covered = ("patch_review", "unconfirmed_version")          # already listed above, straight from their own tables
    groups = {}
    for r in _try(db, "SELECT kind, title, needs, evidence FROM lexsentinel_findings WHERE resolved_at IS NULL AND needs IS NOT NULL "
                      "ORDER BY priority DESC"):
        if r["kind"] in covered or (r["kind"] == "pending_decision" and _json(r["evidence"], {}).get("stage") in COLLECTION_NEEDS):
            continue
        groups.setdefault((r["kind"], r["needs"]), []).append(r["title"] or "")
    for (kind, needs), titles in groups.items():
        pending.append({"what": kind.replace("_", " ").capitalize(), "count": len(titles), "kind": kind, "how": needs,
                        "items": titles[:5]})
    return {"available": True,
            "engine_has_run": bool(cycles),
            "policy": {"observe_every_days": observe_days, "test_every_days": test_days, "schedule_task": schedule.get("task_name"),
                       "schedule_time": schedule.get("time"),
                       "repairs_enabled": bool((ops_policy.get("implement") or {}).get("enabled")) if isinstance(ops_policy.get("implement"), dict) else False},
            "running": [{"cycle_id": c["cycle_id"], "mode": c["mode"], "started": c["started"]} for c in cycles if c["outcome"] == "running"],
            "sources": {"monitored": monitored, "blocked": blocked, "open_circuit_breakers": circuits},
            "completed": {"observation": observation, "tests": tests, "health": health, "gaps_7_days": gaps, "law": law,
                          "repairs": repairs, "last_cycle": last_cycle, "history": cycles},
            "recommended": recommended,
            "pending_decisions": pending,
            "pending_total": sum(p["count"] for p in pending)}


@router.get("/coverage")
def page():
    return FileResponse(WEB / "coverage.html")


@router.get("/api/coverage")
def numbers():
    with _lock:                                   # the queries take a second or two: keep the answer for a minute
        if _cache["data"] is None or time.time() - _cache["at"] > KEEP_SECONDS:
            _cache.update(at=time.time(), data=collect())
        return _cache["data"]
