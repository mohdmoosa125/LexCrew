"""Say what LexSentinel found, in plain words, and export it.

Reads the lexsentinel_* tables. Titles of library documents and the passage around a reference are
not stored there: when a person asks to see them they are read from the library (corpus.Lookup).
"""
import csv
import json
import random

from . import normalize

PLAIN = {"available": "found in the library", "potentially_missing": "probably missing from the library",
         "ambiguous": "could be more than one thing", "unresolved": "not clear enough to check",
         "unsupported": "outside this library (High Court, foreign, pre-1950)",
         "extraction_failure": "read wrongly from the text", "self": "the document naming itself",
         "not_decided": "not decided yet (run: resolve)"}
KIND = {"cites": "judgments", "refers_to": "Acts", "cites_provision": "sections of Acts",
        "cites_article": "articles of the Constitution", "refers_to_rule": "rules and regulations",
        "refers_to_notification": "gazette notifications"}
LAWS = ("act", "constitution", "rule", "regulation", "provision", "notification")


def _rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def label(lookup, title, library_doc, authority_id, kind=None):
    """What to call a law or judgment. A held one takes its title from the library itself."""
    if title:
        return title
    if library_doc and lookup:
        name = lookup.title(library_doc)
        return f"Section {authority_id.rsplit('|', 1)[-1]}, {name}" if kind == "provision" else name
    return library_doc or authority_id


def gaps(db, status=None, kind=None, top=20, state="open"):
    where, args = ["state=?"], [state]
    if status:
        where.append("status=?")
        args.append(status)
    if kind == "law":
        where.append(f"kind IN ({','.join('?' * len(LAWS))})")
        args += LAWS
    elif kind:
        where.append("kind=?")
        args.append(kind)
    return _rows(db, f"SELECT gap_id, kind, status, title, citing_docs, mentions, priority, stage, original_citation, first_doc, "
                     f"first_location, discovered_at, suggestion FROM lexsentinel_gaps WHERE {' AND '.join(where)} "
                     f"ORDER BY priority DESC, citing_docs DESC, title LIMIT ?", (*args, top))


def summary(db, top=15):
    """Everything the report shows, as plain data."""
    M, D = "lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id)", "lexsentinel_docs"
    out = {"documents": _rows(db, f"SELECT store, COUNT(*) AS in_library, SUM(scanned_at IS NOT NULL) AS read, "
                                  f"SUM(duplicate_of IS NOT NULL) AS second_copies, SUM(COALESCE(pieces,0)) AS pieces "
                                  f"FROM {D} WHERE present=1 GROUP BY store")}
    by_status = _rows(db, f"SELECT COALESCE(m.status,'not_decided') AS status, COUNT(*) AS document_references, "
                          f"SUM(m.count) AS times_written FROM {M} WHERE d.present=1 GROUP BY 1")
    out["references_by_result"] = by_status
    out["references_by_kind"] = _rows(db, f"SELECT m.relation AS kind, COUNT(*) AS document_references, SUM(m.count) AS times_written "
                                          f"FROM {M} WHERE d.present=1 AND COALESCE(m.status,'')!='self' GROUP BY 1")
    real = [r for r in by_status if r["status"] != "self"]
    out["total_citations"] = sum(r["times_written"] or 0 for r in real)
    out["resolved_citations"] = sum(r["times_written"] or 0 for r in real if r["status"] == "available")
    forms = db.execute("SELECT COUNT(DISTINCT form_key) FROM lexsentinel_mentions WHERE COALESCE(status,'')!='self'").fetchone()[0]
    distinct = db.execute("SELECT COUNT(DISTINCT authority_id) FROM lexsentinel_mentions WHERE authority_id IS NOT NULL "
                          "AND COALESCE(status,'')!='self'").fetchone()[0]
    out["distinct_ways_written"], out["distinct_authorities"] = forms, distinct
    out["duplicate_references"] = max(forms - distinct, 0) if distinct else 0
    out["authorities"] = _rows(db, "SELECT status, kind, COUNT(*) AS authorities, SUM(citing_docs) AS citing_documents "
                                   "FROM lexsentinel_authorities WHERE citing_docs>0 GROUP BY status, kind ORDER BY status, kind")
    out["set_aside"] = {r["key"]: r["n"] for r in _rows(
        db, f"SELECT j.key AS key, SUM(j.value) AS n FROM {D} d, json_each(d.stats) j WHERE d.present=1 GROUP BY j.key")}
    out["problems"] = db.execute("SELECT COUNT(*) FROM lexsentinel_problems").fetchone()[0]
    out["problem_examples"] = _rows(db, "SELECT doc_id, stage, message, times FROM lexsentinel_problems ORDER BY last_seen DESC LIMIT 5")
    out["library_duplicates"] = _rows(db, "SELECT reason, COUNT(DISTINCT group_key) AS groups, COUNT(*) AS documents "
                                          "FROM lexsentinel_duplicates GROUP BY reason")
    out["open_gaps"] = _rows(db, "SELECT status, kind, COUNT(*) AS gaps FROM lexsentinel_gaps WHERE state='open' "
                                 "GROUP BY status, kind ORDER BY status, kind")
    out["top_missing_laws"] = gaps(db, "potentially_missing", "law", top)
    out["top_missing_judgments"] = gaps(db, "potentially_missing", "case", top)
    out["top_ambiguous"] = gaps(db, "ambiguous", None, 5)
    out["top_outside_library"] = gaps(db, "unsupported", None, 5)
    out["signals_from_chatbot"] = db.execute("SELECT COUNT(*) FROM lexsentinel_signals").fetchone()[0]
    out["collection"] = _rows(db, "SELECT stage, COUNT(*) AS items FROM lexsentinel_collection GROUP BY stage")
    out["last_runs"] = _rows(db, "SELECT command, started, finished, outcome FROM lexsentinel_runs ORDER BY run_id DESC LIMIT 4")
    return out


def text(s):
    """The report a person reads."""
    def n(value):
        return f"{value or 0:,}"

    lines = ["LEXSENTINEL - what the law library cites, and what it does not hold", ""]
    lines.append("1. Documents read")
    names = {"acts": "Acts and notifications", "judgments": "Supreme Court judgments (1950-2026)",
             "judgments_2026": "Earlier set of 2026 judgments"}
    for d in s["documents"]:
        extra = f", {n(d['second_copies'])} skipped as second copies" if d["second_copies"] else ""
        lines.append(f"   {names.get(d['store'], d['store']):38} {n(d['read'])} of {n(d['in_library'])} read, "
                     f"{n(d['pieces'])} pieces of text{extra}")
    lines += ["", "2. References found",
              f"   {n(s['total_citations'])} references in the text; {n(s['distinct_ways_written'])} different ways of writing them; "
              f"{n(s['distinct_authorities'])} different laws and judgments.",
              f"   Duplicate references (the same law or judgment written another way): {n(s['duplicate_references'])}"]
    for r in sorted(s["references_by_kind"], key=lambda r: -(r["times_written"] or 0)):
        lines.append(f"   {KIND.get(r['kind'], r['kind']):32} {n(r['times_written'])}")
    lines += ["", "3. What happened to them (times written / documents)"]
    order = ["available", "potentially_missing", "ambiguous", "unresolved", "unsupported", "extraction_failure", "not_decided"]
    found = {r["status"]: r for r in s["references_by_result"]}
    for status in order:
        if status in found:
            r = found[status]
            lines.append(f"   {PLAIN[status]:52} {n(r['times_written']):>12} / {n(r['document_references'])}")
    if s["total_citations"]:
        lines.append(f"   Resolved: {100 * s['resolved_citations'] / s['total_citations']:.1f}% of references point to something the library holds.")
    lines += ["", "4. Set aside, not stored (they name nothing by themselves)"]
    meaning = {"contextual": "'the said Act', 'the Code', a bare 'Section 13', 'the Rules'",
               "names_without_citation": "'X v. Y' with no law report or year",
               "section_far_from_act": "a section not beside the Act it belongs to (the Act is still counted)",
               "articles_not_of_constitution": "'Article' of a treaty, schedule or the Limitation Act",
               "unreadable_names": "party names the scan garbled (extraction failure)"}
    for key, value in sorted(s["set_aside"].items(), key=lambda kv: -kv[1]):
        lines.append(f"   {n(value):>12}  {meaning.get(key, key)}")
    lines.append(f"   {n(s['problems']):>12}  documents or stores that could not be read (extraction failure)")
    for p in s["problem_examples"]:
        lines.append(f"                 - {p['doc_id']}: {p['message'][:90]}")
    lines += ["", "5. The same document held twice"]
    for d in s["library_duplicates"] or [{"reason": "none found", "groups": 0, "documents": 0}]:
        lines.append(f"   {d['reason']:28} {n(d['groups'])} groups, {n(d['documents'])} documents")
    lines += ["", "6. Open gaps in the queue"]
    for g in s["open_gaps"]:
        lines.append(f"   {PLAIN[g['status']]:52} {g['kind']:13} {n(g['gaps']):>9}")

    def table(title, rows):
        lines.extend(["", title])
        for g in rows:
            lines.append(f"   {n(g['citing_docs']):>6} documents  {g['title'][:95]}   [{g['gap_id']}]")
        if not rows:
            lines.append("   (none)")

    table("7. Laws most often cited that the library probably does not hold", s["top_missing_laws"])
    table("8. Supreme Court judgments most often cited that the library probably does not hold", s["top_missing_judgments"])
    table("9. Most cited references that could be more than one thing (a person should decide)", s["top_ambiguous"])
    table("10. Most cited authorities outside this library (counted, not queued)", s["top_outside_library"])
    lines += ["", f"Chatbot signals waiting: {n(s['signals_from_chatbot'])}.   Collection items: "
              + (", ".join(f"{c['stage']} {c['items']}" for c in s["collection"]) or "none") + ".",
              "\"Probably missing\" means: named precisely, looked for by the stated rules, not found. A person should",
              "confirm before anything is fetched. Details of one gap:  python -m lexsentinel gap <id>"]
    return "\n".join(lines)


def export_json(db, path, top=50):
    with open(path, "w", encoding="utf-8") as out:
        json.dump(summary(db, top), out, ensure_ascii=False, indent=1)


def export_csv(db, path, status=None, kind=None, top=1_000_000):
    rows = gaps(db, status, kind, top)
    fields = ["gap_id", "kind", "status", "title", "citing_docs", "mentions", "priority", "stage", "original_citation",
              "first_doc", "first_location", "discovered_at"]
    with open(path, "w", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def _evidence(gap, lookup):
    """A gap's stored evidence, with titles and passages read from the library for the person looking."""
    evidence = json.loads(gap["evidence"] or "{}")
    if lookup:
        if gap["kind"] == "case" and evidence.get("candidates"):
            evidence["candidates"] = [f"{lookup.title(c)} [{c}]" for c in evidence["candidates"]]
        for example in evidence.get("examples", []):
            example["title"] = lookup.title(example["doc"])
            example["text"] = normalize.snippet(lookup.passage(example["doc"], example["where"]), example["as_written"])
    return evidence


def gap_detail(db, gap_id, lookup=None):
    row = db.execute("SELECT * FROM lexsentinel_gaps WHERE gap_id=? OR authority_id=?", (gap_id, gap_id)).fetchone()
    if row is None:
        return None
    gap = dict(row)
    gap["evidence"] = _evidence(gap, lookup)
    gap["suggestion"] = json.loads(gap["suggestion"]) if gap["suggestion"] else None
    gap["cited_by"] = _rows(db, "SELECT m.doc_id, d.year, m.count, m.location FROM lexsentinel_mentions m "
                                "JOIN lexsentinel_docs d USING(doc_id) WHERE m.authority_id=? AND m.status!='self' "
                                "ORDER BY m.count DESC LIMIT 15", (gap["authority_id"],))
    for r in gap["cited_by"]:
        r["title"] = lookup.title(r["doc_id"]) if lookup else r["doc_id"]
    gap["history"] = _rows(db, "SELECT at, actor, field, old, new, note FROM lexsentinel_history WHERE entity='gap' "
                               "AND entity_id=? ORDER BY id", (gap["gap_id"],))
    gap["collection"] = _rows(db, "SELECT item_id, stage, url, source_class, verified_by, ticket_id, approved_by "
                                  "FROM lexsentinel_collection WHERE gap_id=?", (gap["gap_id"],))
    return gap


def _node(db, name):
    """A document id, an authority id or a gap id -> (document id or None, authority id or None)."""
    if db.execute("SELECT 1 FROM lexsentinel_docs WHERE doc_id=?", (name,)).fetchone():
        held = db.execute("SELECT authority_id FROM lexsentinel_authorities WHERE library_doc=? LIMIT 1", (name,)).fetchone()
        return name, held[0] if held else None
    row = db.execute("SELECT authority_id FROM lexsentinel_gaps WHERE gap_id=?", (name,)).fetchone()
    authority = row[0] if row else name
    row = db.execute("SELECT library_doc FROM lexsentinel_authorities WHERE authority_id=?", (authority,)).fetchone()
    return (row[0], authority) if row else (None, None)


def graph(db, start, depth=2, width=10, lookup=None):
    """What a document cites, and what those cite: the citation graph as a tree of plain data."""
    doc, _ = _node(db, start)
    if doc is None:
        return None
    seen = {doc}

    def cites(doc_id, level):
        out = []
        for r in db.execute("SELECT m.authority_id, m.status, m.relation, m.count, a.title, a.kind, a.library_doc "
                            "FROM lexsentinel_mentions m LEFT JOIN lexsentinel_authorities a USING(authority_id) "
                            "WHERE m.doc_id=? AND COALESCE(m.status,'')!='self' ORDER BY m.count DESC LIMIT ?", (doc_id, width)).fetchall():
            node = {"relation": r["relation"], "status": r["status"], "times": r["count"],
                    "title": label(lookup, r["title"], r["library_doc"], r["authority_id"] or "?", r["kind"]),
                    "id": r["library_doc"] or r["authority_id"]}
            if r["library_doc"] and r["kind"] == "case" and level < depth and r["library_doc"] not in seen:
                seen.add(r["library_doc"])
                node["cites"] = cites(r["library_doc"], level + 1)
            out.append(node)
        return out

    return {"id": doc, "title": lookup.title(doc) if lookup else doc, "cites": cites(doc, 1)}


def graph_text(tree, indent=0):
    lines = [f"{tree['title']}  [{tree['id']}]"] if indent == 0 else []
    for node in tree.get("cites", []):
        mark = {"available": "held", "potentially_missing": "MISSING?", "ambiguous": "unclear", "unsupported": "outside",
                "unresolved": "unclear"}.get(node["status"], node["status"] or "?")
        lines.append(f"{'    ' * (indent + 1)}-> {node['relation']:18} [{mark:8}] {node['title'][:80]}  x{node['times']}")
        lines += graph_text(node, indent + 1)
    return lines


def cited_by(db, name, top=20, lookup=None):
    """Which library documents cite this law or judgment (the question the precedent monitor will ask)."""
    _, authority = _node(db, name)
    if authority is None:
        return None
    rows = _rows(db, "SELECT m.doc_id, d.year, m.count, m.location FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) "
                     "WHERE m.authority_id=? AND m.status!='self' AND d.present=1 ORDER BY d.year DESC, m.count DESC LIMIT ?",
                 (authority, top))
    for r in rows:
        r["title"] = lookup.title(r["doc_id"]) if lookup else r["doc_id"]
    return rows


def sample(db, status, kind=None, n=40, seed=1, lookup=None):
    """A random handful of gaps for a person to check by hand (how the accuracy figures are made)."""
    rows = gaps(db, status, kind, 1_000_000)
    random.Random(seed).shuffle(rows)
    out = []
    for g in rows[:n]:
        evidence = gap_detail(db, g["gap_id"], lookup)["evidence"]
        example = (evidence.get("examples") or [{}])[0]
        out.append({"gap_id": g["gap_id"], "kind": g["kind"], "title": g["title"], "citing_docs": g["citing_docs"],
                    "why": evidence.get("why"), "candidates": evidence.get("candidates"),
                    "in": example.get("title"), "text": example.get("text")})
    return out
