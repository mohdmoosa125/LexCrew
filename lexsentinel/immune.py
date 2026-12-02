"""The Immune System: how the library's own judgments treat earlier judgments, and what that affects.

Evidence comes from the treatment words found next to a citation in the same sentence (extract.treatments):
overruled, partly overruled, not good law / per incuriam / not a binding precedent, reversed, modified (its
directions changed: an alert, but marked "changed_only" when it is the only evidence), doubted, referred to a larger bench,
distinguished, affirmed, followed / relied on. A treatment printed in an S.C.R. headnote (the reporter's summary)
is kept apart from one in the court's own words.

Nothing here changes a judgment's standing. It raises ALERTS with evidence; only a person records a status
(lexsentinel_precedent_status, through `review`), and every decision is in the history. The model is not asked.

Limits (stated, not hidden): the words show what a later judgment SAYS about an earlier one; whether that was the
binding holding of a bench of enough strength, or a passing remark, is for the person reviewing. A sentence such as
"X was overruled in Y" read inside a third judgment Z is attributed to X correctly but is reported as said by Z.

    python -m lexsentinel immune alerts [--top 30]
    python -m lexsentinel immune impact <authority or library judgment id>
    python -m lexsentinel immune review <authority> overruled|partly_overruled|reversed|not_overruled|doubted
                                        --by <person> [--from YYYY-MM-DD] [--note ...]
"""
from __future__ import annotations

import json
from collections import defaultdict

from . import store
from .collection import NotAllowed, _person

NEGATIVE = ("overruled", "partly_overruled", "not_good_law", "reversed")
# roots-8 (D53): a later judgment changed the earlier one's directions. Not "no longer good law", but a reader must be
# told, so it raises an alert on the same levels; the alert's "changed_only" says when it is the only evidence.
CHANGED = ("modified",)
ALERTING = NEGATIVE + CHANGED
QUESTIONED = ("doubted", "referred_to_larger_bench")
STATUSES = ("overruled", "partly_overruled", "reversed", "not_overruled", "doubted")


def _said(db):
    """authority -> treatment -> {doc_id: (count, location)}; a judgment never counts as treating itself.

    A treatment printed next to a citation the library could not settle ("(1976) 2 SCC 521": the resolver keeps it
    apart because documents disagree about its parallel reports) is linked to a library judgment for an ALERT only
    when both hold: the parallel-citation index gives exactly one judgment for it, and the same citing judgment also
    cites that library judgment directly. The place then says so; the citation's own status is not changed."""
    out = defaultdict(lambda: defaultdict(dict))
    rows = db.execute("SELECT f.authority_id, t.treatment, t.doc_id, t.count, t.location, a.library_doc, f.detail, t.form_key "
                      "FROM lexsentinel_treatments t JOIN lexsentinel_forms f USING(form_key) "
                      "LEFT JOIN lexsentinel_authorities a ON a.authority_id = f.authority_id "
                      "WHERE f.authority_id IS NOT NULL")
    index = None
    for authority, treatment, doc, count, where, own, detail, form in rows:
        if form.startswith("case|scconline|") and form.split("|")[3:4] != ["SC"]:
            continue                                         # a High Court report ("2018 SCC OnLine Mad 2332") is
            #                                                  never evidence against a Supreme Court judgment (D53)
        if own is None and treatment in ALERTING + QUESTIONED:
            if index is None:
                index = dict(db.execute("SELECT c.cite_key, a.library_doc FROM lexsentinel_cite_index c "
                                        "JOIN lexsentinel_authorities a USING(authority_id) WHERE a.library_doc IS NOT NULL"))
            cites = [c["key"] for c in (json.loads(detail or "{}").get("cites") or [])]
            linked = {index[c] for c in cites if c in index}
            if len(linked) == 1:
                held = linked.pop()
                also = db.execute("SELECT 1 FROM lexsentinel_mentions m JOIN lexsentinel_authorities a USING(authority_id) "
                                  "WHERE m.doc_id=? AND a.library_doc=? LIMIT 1", (doc, held)).fetchone()
                target = db.execute("SELECT authority_id FROM lexsentinel_authorities WHERE library_doc=? LIMIT 1",
                                    (held,)).fetchone()
                if also and target:
                    authority, own = target[0], held
                    where = f"linked by parallel citation ({', '.join(cites)}; the same judgment also cites it directly): {where}"
        if doc != own:
            have = out[authority][treatment].get(doc)
            out[authority][treatment][doc] = (count + (have[0] if have else 0), have[1] if have else where)
    return out


def _level(by_treatment):
    """How strong the evidence is that an authority is no longer good law."""
    court = {d for t in ALERTING for d, (_, w) in by_treatment.get(t, {}).items() if "headnote" not in (w or "")}
    headnote = {d for t in ALERTING for d, (_, w) in by_treatment.get(t, {}).items() if "headnote" in (w or "")}
    if len(court) >= 2 or (court and headnote):
        return "strong", court | headnote
    if court:
        return "single judgment", court
    if headnote:
        return "headnote only", headnote
    questioned = {d for t in QUESTIONED for d in by_treatment.get(t, {})}
    return ("questioned", questioned) if questioned else (None, set())


def alerts(db, top=30, lookup=None):
    said = _said(db)
    decided = {r[0]: dict(zip(("status", "decided_by", "decided_at", "effective_from", "note"), r[1:]))
               for r in db.execute("SELECT authority_id, status, decided_by, decided_at, effective_from, note "
                                   "FROM lexsentinel_precedent_status")}
    years = dict(db.execute("SELECT doc_id, year FROM lexsentinel_docs"))
    out = []
    for authority, by_treatment in said.items():
        level, docs = _level(by_treatment)
        if level is None:
            continue
        row = db.execute("SELECT title, library_doc, citing_docs FROM lexsentinel_authorities WHERE authority_id=?",
                         (authority,)).fetchone()
        title, held, citing = (row or (None, None, 0))
        first = min((years.get(d) or 9999) for d in docs) if docs else None
        out.append({"authority": authority, "library_doc": held,
                    "title": title or (lookup.title(held) if lookup and held else authority),
                    "level": level, "said_by": len(docs), "first_said": first if first != 9999 else None,
                    "treatments": {t: len(d) for t, d in by_treatment.items()}, "cited_by": citing or 0,
                    "changed_only": bool(set(by_treatment) & set(CHANGED)) and not set(by_treatment) & set(NEGATIVE),
                    "decision": decided.get(authority)})
    rank = {"strong": 0, "single judgment": 1, "headnote only": 2, "questioned": 3}
    out.sort(key=lambda a: (a["decision"] is not None, rank[a["level"]], -a["said_by"], -a["cited_by"]))
    return out[:top]


def impact(db, authority, lookup=None):
    """Who relies on an authority, and which passages (the pieces the chatbot retrieves) mention it."""
    held = db.execute("SELECT library_doc FROM lexsentinel_authorities WHERE authority_id=?", (authority,)).fetchone()
    if held is None:
        row = db.execute("SELECT authority_id FROM lexsentinel_authorities WHERE library_doc=? LIMIT 1", (authority,)).fetchone()
        if row is None:
            raise NotAllowed("no such authority or judgment")
        authority, held = row[0], (authority,)
    said = _said(db).get(authority, {})
    level, against = _level(said)
    years = dict(db.execute("SELECT doc_id, year FROM lexsentinel_docs"))
    since = min((years.get(d) or 9999) for d in against) if against else None
    relied = set(said.get("followed", {})) | set(said.get("affirmed", {}))
    citing = []
    for doc, year, where, count in db.execute(
            "SELECT m.doc_id, d.year, m.location, m.count FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) "
            "WHERE m.authority_id=? AND m.status!='self' AND d.present=1 ORDER BY d.year", (authority,)):
        if doc in against:
            continue
        risk = "relied on it after it was said to be overruled" if doc in relied and since and year and year >= since else \
               "relied on it" if doc in relied else "cites it"
        citing.append({"doc": doc, "title": lookup.title(doc) if lookup else doc, "year": year, "first_place": where,
                       "times": count, "risk": risk})
    order = {"relied on it after it was said to be overruled": 0, "relied on it": 1, "cites it": 2}
    citing.sort(key=lambda c: (order[c["risk"]], -(c["year"] or 0)))
    return {"authority": authority, "library_doc": held[0] if held else None, "level": level, "said_since": since,
            "said_by": [{"doc": d, "title": lookup.title(d) if lookup else d, "year": years.get(d),
                         "treatments": [t for t, docs in said.items() if d in docs]} for d in sorted(against)],
            "affected": citing}


def review(db, authority, status, actor, effective_from=None, note=None):
    """A person records the standing of a judgment. The previous decision stays in the history."""
    actor = _person(actor, "review")
    if status not in STATUSES:
        raise NotAllowed(f"status must be one of {', '.join(STATUSES)}")
    if not db.execute("SELECT 1 FROM lexsentinel_authorities WHERE authority_id=?", (authority,)).fetchone():
        raise NotAllowed("no such authority")
    old = db.execute("SELECT status FROM lexsentinel_precedent_status WHERE authority_id=?", (authority,)).fetchone()
    with db:
        db.execute("INSERT INTO lexsentinel_precedent_status(authority_id, status, decided_by, decided_at, effective_from, note) "
                   "VALUES(?,?,?,?,?,?) ON CONFLICT(authority_id) DO UPDATE SET status=excluded.status, decided_by=excluded.decided_by, "
                   "decided_at=excluded.decided_at, effective_from=excluded.effective_from, note=excluded.note",
                   (authority, status, actor, store.now(), effective_from, note))
        store.record(db, "precedent", authority, "status", old[0] if old else None, status, actor=actor, note=note)


def check_against(db, known):
    """How many judgments in a known list (case ids) are alerted: a measure of recall."""
    alerted = {a["library_doc"] for a in alerts(db, top=100_000) if a["level"] in ("strong", "single judgment", "headnote only")}
    return {"known": len(known), "alerted": len(alerted & set(known)), "missed": sorted(set(known) - alerted)}


def summary(db):
    counts = defaultdict(int)
    for a in alerts(db, top=100_000):
        counts[a["level"]] += 1
    return dict(counts)


def as_json(value):
    return json.dumps(value, ensure_ascii=False, indent=1)
