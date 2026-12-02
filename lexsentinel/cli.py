"""LexSentinel from the command line. Run from the project folder with the same Python as the chatbot:

    "C:/RAG System/.venv/Scripts/python.exe" -m lexsentinel run        read the library, decide, show the report
    ... -m lexsentinel report [--json FILE] [--csv FILE]                the knowledge-gap report
    ... -m lexsentinel gaps [--status S] [--kind law|case|act|...]      the discovery queue
    ... -m lexsentinel gap ID                                           one gap: evidence, who cites it, history
    ... -m lexsentinel graph DOCUMENT [--depth 2]                       what a document cites, and what those cite
    ... -m lexsentinel cited-by DOCUMENT_OR_GAP                         who cites a law or judgment
    ... -m lexsentinel queue list | source | advance | evidence | request-approval | ingest | reject | dismiss
    ... -m lexsentinel verify ITEM                                       the Verifier's checks on a retrieved file
    ... -m lexsentinel suggest [--top 20]                               ask the local model for second opinions
    ... -m lexsentinel audit --status potentially_missing --kind case   a random sample to check by hand
    ... -m lexsentinel status                                           is everything in place? health, activity, pending decisions
    ... -m lexsentinel observe | maintain | test [--tier full] | implement | validate [FIX] | cycle     the operating modes
    ... -m lexsentinel tick                                             start what is due (the scheduled task runs this)
    ... -m lexsentinel schedule show | install | remove | enable | disable | run
    ... -m lexsentinel timeline build | version-add PDF --act A --by N | versions A    the legal timeline and dated copies
    ... -m lexsentinel law-at "ACT" [SECTION] DATE                      which law applied on a date
    ... -m lexsentinel law-text "ACT" SECTION DATE                      a section's words on a date, from an official copy

LexSentinel has no database of its own: its tables (lexsentinel_*) are inside the library's judgments.db.
"""
import argparse
import json
import sys

from . import __version__, assist, collection, config, corpus, ingest, report, resolve, scan, store


def _print(value):
    print(json.dumps(value, ensure_ascii=False, indent=1) if not isinstance(value, str) else value)


def _show_gaps(rows):
    for g in rows:
        print(f"{g['gap_id']}  {g['citing_docs']:>6} docs  {g['kind']:12} {g['status']:20} {(g['stage'] or '-'):12} {g['title'][:90]}")
    print(f"({len(rows)} shown)")


def _parser():
    parser = argparse.ArgumentParser(prog="lexsentinel", description="LexSentinel, the Legal Knowledge Guardian")
    parser.add_argument("--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "scan"):
        p = sub.add_parser(name)
        p.add_argument("--only", nargs="+", choices=["acts", "judgments", "judgments_2026"])
        p.add_argument("--limit", type=int, help="read only this many documents (a trial run)")
        p.add_argument("--workers", type=int)
        p.add_argument("--force", action="store_true", help="read every document again")
        if name == "run":
            p.add_argument("--suggest", type=int, metavar="N", help="also ask the local model about the N most cited unclear references")
            p.add_argument("--top", type=int, default=15)
            p.add_argument("--maintain", action="store_true", help="also: permitted sources that are due, and the legal timeline")
    sub.add_parser("resolve")
    p = sub.add_parser("report")
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--json")
    p.add_argument("--csv")
    p = sub.add_parser("gaps")
    p.add_argument("--status", choices=config.STATUSES[1:])
    p.add_argument("--kind")
    p.add_argument("--top", type=int, default=30)
    p.add_argument("--state", default="open", choices=["open", "closed", "dismissed"])
    sub.add_parser("gap").add_argument("id")
    p = sub.add_parser("graph")
    p.add_argument("document")
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--json", action="store_true")
    sub.add_parser("cited-by").add_argument("name")
    q = sub.add_parser("queue").add_subparsers(dest="action", required=True)
    q.add_parser("list").add_argument("--stage")
    a = q.add_parser("source")
    a.add_argument("gap")
    a.add_argument("url")
    a.add_argument("--by", required=True)
    a = q.add_parser("advance")
    a.add_argument("item", type=int)
    a.add_argument("to", choices=collection.STAGES[2:])
    a.add_argument("--by")
    a.add_argument("--file")
    a.add_argument("--note")
    q.add_parser("evidence", help="everything a person needs before signing an item off (reads only)").add_argument("item", type=int)
    a = q.add_parser("request-approval", help="file a ticket in the chatbot's lawyer review queue")
    a.add_argument("item", type=int)
    a.add_argument("--by", required=True)
    a = q.add_parser("ingest", help="show (or with --run, carry out) the library's own ingestion for an approved item")
    a.add_argument("item", type=int)
    a.add_argument("--run", action="store_true")
    a = q.add_parser("reject")
    a.add_argument("item", type=int)
    a.add_argument("--by", required=True)
    a.add_argument("--reason", required=True)
    a = q.add_parser("dismiss")
    a.add_argument("gap")
    a.add_argument("--by", required=True)
    a.add_argument("--reason", required=True)
    sub.add_parser("suggest").add_argument("--top", type=int, default=20)
    sub.add_parser("verify", help="run the Verifier's checks on a retrieved item (records them; certifies nothing)").add_argument("item", type=int)
    p = sub.add_parser("audit")
    p.add_argument("--status", default="potentially_missing", choices=config.STATUSES[1:])
    p.add_argument("--kind")
    p.add_argument("--n", type=int, default=40)
    p.add_argument("--seed", type=int, default=1)
    sub.add_parser("status")
    for mode, about in (("observe", "look at the library and every permitted source; record what changed"),
                        ("maintain", "observe, then update the prioritized findings"),
                        ("implement", "develop a correction for a failing test in an isolated workspace (never merged)"),
                        ("cycle", "the whole operating cycle: observe, test, implement, validate, findings"),
                        ("tick", "what the scheduled task runs: start what is due, resume an interrupted cycle")):
        sub.add_parser(mode, help=about)
    a = sub.add_parser("test", help="run the test suites and compare them with the recorded baselines")
    a.add_argument("--tier", choices=["quick", "full"], default="quick")
    a.add_argument("--record-baseline", action="store_true", help="store this run's results as the baseline")
    a.add_argument("--by", help="who records the baseline")
    a = sub.add_parser("validate", help="test again every patch that waits for review (or one)")
    a.add_argument("fix", nargs="?", type=int)
    a = sub.add_parser("schedule", help="the Windows scheduled task that runs 'tick'")
    a.add_argument("action", choices=["show", "install", "remove", "enable", "disable", "run"])
    t = sub.add_parser("timeline", help="legal events per Act (assent, commencement, repeal) from the library's text")
    ts = t.add_subparsers(dest="action", required=True)
    ts.add_parser("build")
    a = ts.add_parser("version-add", help="register an official dated copy of an Act (pointer + sha256; never the text)")
    a.add_argument("pdf")
    a.add_argument("--act", required=True, help="the full title of the Act, e.g. 'The Disaster Management Act, 2005'")
    a.add_argument("--url", help="the official address it came from (not needed for the library's own copy)")
    a.add_argument("--by", required=True)
    a.add_argument("--note")
    ts.add_parser("versions", help="the registered dated copies of an Act").add_argument("act")
    a = ts.add_parser("version-confirm", help="a PERSON confirms a registered copy is the official text it claims to be")
    a.add_argument("version", type=int)
    a.add_argument("--by", required=True)
    a.add_argument("--note")
    a = sub.add_parser("law-text", help="a section's words on a date, from a registered official copy, with the evidence")
    a.add_argument("act")
    a.add_argument("section")
    a.add_argument("date", help="YYYY-MM-DD")
    a = sub.add_parser("law-at", help="which law applied on a date")
    a.add_argument("law")
    a.add_argument("section", nargs="?")
    a.add_argument("date", help="YYYY-MM-DD")
    im = sub.add_parser("immune", help="how later judgments treat earlier ones; alerts and impact").add_subparsers(dest="action", required=True)
    im.add_parser("alerts").add_argument("--top", type=int, default=30)
    im.add_parser("impact").add_argument("authority")
    a = im.add_parser("review", help="a person records a judgment's standing")
    a.add_argument("authority")
    a.add_argument("status", choices=["overruled", "partly_overruled", "reversed", "not_overruled", "doubted"])
    a.add_argument("--by", required=True)
    a.add_argument("--from", dest="effective_from")
    a.add_argument("--note")
    im.add_parser("check-known", help="compare alerts with judgments_aws/index/overruled.json")
    e = sub.add_parser("eye", help="watch official sources (discovery only)").add_subparsers(dest="action", required=True)
    a = e.add_parser("scan", help="observe a source and record new or changed law")
    a.add_argument("--source", default="indiacode")
    a.add_argument("--snapshots", help="folder of pages saved from the official site (.txt/.html) and its PDFs")
    a.add_argument("--incremental", action="store_true", help="skip saved pages already read unchanged")
    a.add_argument("--if-due", action="store_true", help="scan only if scan_every_days (source_policy.json) has passed")
    a = e.add_parser("report")
    a.add_argument("--source")
    a.add_argument("--top", type=int, default=50)
    a.add_argument("--json", action="store_true")
    a = e.add_parser("review", help="record a person's decision on a finding")
    a.add_argument("item")
    a.add_argument("decision", choices=["confirmed", "not_relevant", "wrong"])
    a.add_argument("--by", required=True)
    a.add_argument("--source", default="indiacode")
    return parser


def _queue(db, args, paths):
    try:
        if args.action == "list":
            _print(collection.items(db, args.stage))
        elif args.action == "source":
            print(f"Item {collection.add_source(db, args.gap, args.url, args.by)} is at 'source_found'.")
        elif args.action == "advance":
            collection.advance(db, args.item, args.to, args.by, args.file, args.note)
            print(f"Item {args.item} is at '{args.to}'.")
        elif args.action == "evidence":
            from . import candidate
            lookup = corpus.Lookup(paths)
            try:
                _print(candidate.evidence(db, args.item, paths, lookup))
            finally:
                lookup.close()
        elif args.action == "request-approval":
            print(f"Ticket {collection.request_approval(db, args.item, args.by)} is waiting on the lawyer page.")
        elif args.action == "ingest":
            _print(ingest.run(db, args.item, paths) if args.run else ingest.plan(db, args.item, paths))
        elif args.action == "reject":
            collection.reject(db, args.item, args.by, args.reason)
            print(f"Item {args.item} rejected.")
        else:
            collection.dismiss(db, args.gap, args.by, args.reason)
            print(f"Gap {args.gap} dismissed.")
    except collection.NotAllowed as rule:
        print(f"Not allowed: {rule}")
        return 2
    return 0


def _review(db, args):
    """A person's decision on one finding. The finding itself is kept; the decision goes to the history."""
    from .collection import _person, NotAllowed
    try:
        actor = _person(args.by, "review")
    except NotAllowed as rule:
        print(f"Not allowed: {rule}")
        return 2
    row = db.execute("SELECT review FROM lexsentinel_source_items WHERE source=? AND item_id=?", (args.source, args.item)).fetchone()
    if row is None:
        print("No such finding.")
        return 2
    with db:
        db.execute("UPDATE lexsentinel_source_items SET review=? WHERE source=? AND item_id=?", (args.decision, args.source, args.item))
        store.record(db, "source_item", f"{args.source}:{args.item}", "review", row[0], args.decision, actor=actor)
    print(f"Recorded: {args.decision}.")
    return 0


def _operate(args, paths):
    """The operating modes (ops.py). Each prints what it did; nothing here approves, ingests or merges anything."""
    from . import ops
    if args.command == "schedule":
        from . import schedule
        action = {"run": "run_now"}.get(args.action, args.action)
        return _print(getattr(schedule, action)()) or 0
    if args.command == "tick":
        return _print(ops.tick(paths)) or 0
    if args.command == "test" and args.record_baseline:
        from . import testing
        if not (args.by or "").strip():
            print("Not allowed: recording a baseline needs --by <who>")
            return 2
        return _print(testing.record_baseline(paths, args.by, tier=args.tier)) or 0
    options = {"tier": getattr(args, "tier", None), "fix_id": getattr(args, "fix", None)}
    result = ops.Engine(paths).run(args.command, "manual", **options)
    _print(result)
    return 0 if result["outcome"] == "finished" and not result["failed_steps"] else 3


def main(argv=None, paths=None):
    sys.stdout.reconfigure(encoding="utf-8")
    args = _parser().parse_args(argv)
    paths = paths or config.Paths()
    config.start_logging(paths, args.verbose)
    try:
        if args.command == "run":
            from . import team                               # LangGraph is only needed for the full round
            state = team.run(paths, only=args.only, limit=args.limit, workers=args.workers, force=args.force,
                             suggest=args.suggest, top=args.top, maintain=args.maintain)
            print(report.text(state["summary"]))
            for name, result in (state.get("maintained") or {}).items():
                print(f"Maintenance: {name}: {result}")
            for note in state.get("notes", []):
                print(f"Note: {note}")
            return 0
        if args.command in ("observe", "maintain", "implement", "cycle", "validate", "tick", "test", "schedule"):
            return _operate(args, paths)
        if args.command == "scan":
            return _print(scan.scan(paths, args.only, args.limit, args.workers, args.force)) or 0
        if args.command == "resolve":
            return _print(resolve.resolve(paths)) or 0
        if args.command == "timeline":
            from . import timemachine, versions
            try:
                if args.action == "version-add":
                    return _print(versions.register(paths, args.pdf, args.act, args.by, args.url, args.note)) or 0
                if args.action == "version-confirm":
                    return _print(versions.confirm(paths, args.version, args.by, args.note)) or 0
                if args.action == "versions":
                    db = store.open_db(paths)
                    try:
                        return _print(versions.versions(db, timemachine.Acts(paths).key(args.act))) or 0
                    finally:
                        db.close()
            except collection.NotAllowed as rule:
                print(f"Not allowed: {rule}")
                return 2
            return _print(timemachine.build(paths)) or 0
        if args.command == "law-text":
            from . import versions
            return _print(versions.text_at(args.act, args.section, args.date, paths)) or 0
        if args.command == "law-at":
            from . import timemachine
            return _print(timemachine.law_at(args.law, args.section, args.date, paths)) or 0
        if args.command == "eye" and args.action == "scan":
            from . import eye
            if args.if_due and not eye.due(paths, args.source):
                _print({"outcome": "not due", "source": args.source})
                return 0
            result = eye.scan(paths, args.source, args.snapshots, incremental=args.incremental)
            _print(result)
            return 0 if result.get("outcome") == "finished" else 3
        if args.command == "suggest":
            return _print(assist.suggest(paths, args.top)) or 0
        db = store.open_db(paths)
    except store.Busy as busy:
        print(f"Not now: {busy}")
        return 4
    except store.NoLibrary as missing:
        print(f"Cannot start: {missing}")
        return 1
    lookup = corpus.Lookup(paths)
    try:
        if args.command == "report":
            print(report.text(report.summary(db, args.top)))
            if args.json:
                report.export_json(db, args.json)
                print(f"\nSaved: {args.json}")
            if args.csv:
                print(f"Saved {report.export_csv(db, args.csv):,} open gaps: {args.csv}")
        elif args.command == "gaps":
            _show_gaps(report.gaps(db, args.status, args.kind, args.top, args.state))
        elif args.command == "gap":
            _print(report.gap_detail(db, args.id, lookup) or "No such gap.")
        elif args.command == "graph":
            tree = report.graph(db, args.document, args.depth, lookup=lookup)
            _print("Not a document in the library." if tree is None else tree if args.json else "\n".join(report.graph_text(tree)))
        elif args.command == "cited-by":
            rows = report.cited_by(db, args.name, lookup=lookup)
            _print("Nothing known by that name." if rows is None else rows)
        elif args.command == "audit":
            _print(report.sample(db, args.status, args.kind, args.n, args.seed, lookup))
        elif args.command == "status":
            own = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'lexsentinel_%'")]
            _print({"version": __version__, "rules": scan.version(),
                    "tables_are_in": str(paths.db), "own_tables": len(own), "layout": store.schema_version(db),
                    "library": {"acts": str(paths.acts_dir), "judgments": str(paths.judgments_db),
                                "judgments_2026": str(paths.old_judgments)},
                    "documents": db.execute("SELECT COUNT(*) FROM lexsentinel_docs WHERE present=1").fetchone()[0],
                    "read": db.execute("SELECT COUNT(*) FROM lexsentinel_docs WHERE present=1 AND scanned_at IS NOT NULL").fetchone()[0],
                    "open_gaps": db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open'").fetchone()[0],
                    "last_runs": [dict(r) for r in db.execute("SELECT command, started, finished, outcome FROM lexsentinel_runs "
                                                              "ORDER BY run_id DESC LIMIT 4")],
                    "operations": __import__("lexsentinel.ops", fromlist=["status"]).status(paths)})
        elif args.command == "immune":
            from . import immune
            try:
                if args.action == "alerts":
                    for a in immune.alerts(db, args.top, lookup):
                        decided = f" [decided: {a['decision']['status']} by {a['decision']['decided_by']}]" if a["decision"] else ""
                        print(f"{a['level']:16} said by {a['said_by']:3}  cited by {a['cited_by']:4}  {a['title'][:80]}  "
                              f"{a['treatments']}  [{a['authority']}]{decided}")
                elif args.action == "impact":
                    _print(immune.impact(db, args.authority, lookup))
                elif args.action == "review":
                    immune.review(db, args.authority, args.status, args.by, args.effective_from, args.note)
                    print("Recorded.")
                else:
                    known = json.loads((config.Paths().judgments_db.with_name("overruled.json")).read_text(encoding="utf-8"))
                    _print(immune.check_against(db, list(known)))
            except collection.NotAllowed as rule:
                print(f"Not allowed: {rule}")
                return 2
        elif args.command == "eye":
            from . import eye
            if args.action == "review":
                return _review(db, args)
            found = eye.report(db, args.source, args.top)
            if args.json:
                _print(found)
            else:
                print("Findings:", found["counts"])
                for r in found["items"]:
                    why = (json.loads(r["evidence"] or "{}").get("why") or [""])[0]
                    print(f"  {r['classification']:24} {(r['title'] or r['item_id'])[:70]:70} {r['review']:8} {why[:80]}")
                for s in found["scans"]:
                    print(f"  scan {s['scan_id']} {s['mode']} {s['started']} {s['outcome']}")
        elif args.command == "queue":
            return _queue(db, args, paths)
        elif args.command == "verify":
            from . import verify
            try:
                _print(verify.check(db, args.item, paths))
            except collection.NotAllowed as rule:
                print(f"Not allowed: {rule}")
                return 2
    finally:
        lookup.close()
        db.close()
    return 0
