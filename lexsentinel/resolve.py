"""Decide, for everything the library cites, whether the library holds it.

Every reference ends in one of six states:
  available            the library holds it (and we can say which document)
  potentially_missing  it is named precisely enough to look for, and the library does not hold it
  ambiguous            it could be two or more things, or a library judgment only *nearly* matches
  unresolved           the wording does not name one thing (a short form, a report with no names, a likely misprint)
  unsupported          a High Court, Privy Council, Federal Court or foreign judgment: outside this library by choice
  extraction_failure   the text was read wrongly (for example a Supreme Court report dated before 1950)

A failed look-up is never called "missing" by default. Rules that keep it honest:
  * a judgment is matched by neutral citation, by S.C.R. citation, or by BOTH party names plus the year;
  * an Act is matched by its significant words and its year; an Act cannot be cited before it was passed,
    so "the Companies Act" in a 1970 judgment is not the 2013 Act the library holds;
  * two citations are treated as one judgment only when the text prints them side by side;
  * if a store cannot be read, nothing that depends on it is decided at all.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from collections import Counter, defaultdict

from . import config, corpus, normalize, store
from .config import log

INSC = re.compile(r"((?:19|20)\d\d)\s*INSC\s*(\d+)")
REAL_SHARE = 0.02    # a year given for an Act name is believed only if this share of the name's dated mentions agree
STRONG = 150      # a name word found in at most this many titles is distinctive enough to search by
OUTSIDE = {"hc": "a High Court judgment: outside this library by the owner's choice",
           "foreign": "a foreign or Privy Council judgment: outside this library",
           "old": "a Federal Court judgment from before 1950: outside this library"}


class Library:
    """What the library holds right now, read fresh from the stores (LexSentinel keeps no copy of it)."""

    def __init__(self, paths, lib):
        self.lib, self.problems = lib, []
        self.acts_ok = self.cases_ok = False
        self.by_words = defaultdict(list)           # significant words of an Act title -> [(year, title, doc_id)]
        self.sections = {}                          # Act title -> its section numbers
        self.sides, self.same = {}, {}              # case id -> its two parties; case id -> first copy of the same judgment
        self.by_insc, self.loose, self.common, self.finder = defaultdict(list), defaultdict(list), Counter(), None
        self._acts(paths)
        self._cases(paths)

    def _acts(self, paths):
        if self.lib is None:
            self.problems.append(("acts", "the pattern library could not be loaded, so Acts cannot be compared"))
            return
        reader = corpus.Acts(paths)
        try:
            for d in reader.documents():
                self.by_words[normalize.title_words(self.lib, d.title)].append((d.year, d.title, d.doc_id))
            self.sections = reader.sections()
        except corpus.Unavailable as error:
            self.problems.append(("acts", str(error)))
            return
        self.acts_ok = True

    def _cases(self, paths):
        L, rows = config.leading(), []
        try:
            for case_id, c in corpus.Judgments(paths).cases():
                rows.append((case_id, c.get("title"), str(c.get("date") or "")[:4] or c.get("year"),
                             c.get("report_citation"), c.get("neutral_citation"), c.get("date")))
        except corpus.Unavailable as error:
            self.problems.append(("judgments", str(error)))
            return
        try:
            for case_id, c in corpus.Judgments2026(paths).cases():
                rows.append((case_id, c.get("title"), str(c.get("date") or "")[:4], None, c.get("neutral_citation"), c.get("date")))
        except corpus.Unavailable as error:
            self.problems.append(("judgments_2026", str(error)))
        first, years = {}, {}
        for case_id, title, year, _, neutral, date in rows:
            # two copies of one judgment count once. The neutral citation alone is not enough: the library gives
            # some different judgments the same one (2025 INSC 256 is both ANMOL and ASHOK BHOI), so the first
            # party's first word must agree too
            first_word = (normalize.significant(title.split(" v. ", 1)[0]) or [""])[0] if title else ""
            twin = (neutral, first_word) if neutral else (f"{title}|{date}" if title and date else case_id)
            self.same[case_id] = first.setdefault(twin, case_id)
            m = INSC.search(neutral or "")
            if m:
                self.by_insc[(int(m[1]), int(m[2]))].append(case_id)
            sides = normalize.title_sides(title)
            if sides and year:
                if not str(year).isdigit():              # a malformed date: this judgment cannot be matched by year
                    continue
                self.sides[case_id], years[case_id] = sides, int(year)
                self.common.update(set(sides[0][0] + sides[1][0]))
        for case_id, sides in self.sides.items():            # distinctive name words, to find a judgment whose
            for word in sides[0][0][:5] + sides[1][0][:4]:   # title is worded differently from the citation
                if len(word) >= 4 and self.common[word] <= STRONG:
                    self.loose[(years[case_id], word[:4])].append(case_id)
        self.finder = L.LeadingCases((r[0], r[1], r[2], r[3]) for r in rows)
        self.cases_ok = True

    def distinct(self, ids):
        return list(dict.fromkeys(self.same[i] for i in ids))

    def by_names(self, left, right, year):
        """(sure, similar): library judgments that 'left v. right (year)' names, and ones it only looks like.
        'Sure' always means both parties agree and the year fits; how the candidate was found does not matter."""
        L = config.leading()
        words, other = L.tokens_of(left), L.other_key(right)
        want = (normalize.side(left), normalize.side(right))
        sure, similar, seen = [], [], set()

        def consider(case_id):
            if case_id in seen or case_id not in self.sides:
                return
            seen.add(case_id)
            if normalize.agree(want, self.sides[case_id]):
                sure.append(case_id)
            elif normalize.agree(want, self.sides[case_id], loose=True):
                similar.append(case_id)

        for start in range(len(words)):                      # the chatbot's own index: two words + first word + year
            pair = " ".join(words[start:start + 2])
            for delta in (0, -1, 1):                         # a report can be dated a year from the decision
                for case_id in self.finder.by_name.get((pair, other, year + delta), []):
                    consider(case_id)
        if not sure:                                         # the title may be worded differently: look by distinctive words
            for word in want[0][0][:5] + want[1][0][:4]:
                if len(word) >= 4 and self.common[word] <= STRONG:
                    for delta in (0, -1, 1):
                        for case_id in self.loose.get((year + delta, word[:4]), [])[:300]:
                            consider(case_id)
        if not sure:                                         # a law report can come out two or three years after the
            late = set()                                     # decision: names agreeing then only make it "looks like"
            for delta in (-2, -3):
                for start in range(len(words)):
                    late.update(self.finder.by_name.get((" ".join(words[start:start + 2]), other, year + delta), []))
                for word in want[0][0][:5] + want[1][0][:4]:
                    if len(word) >= 4 and self.common[word] <= STRONG:
                        late.update(self.loose.get((year + delta, word[:4]), [])[:300])
            for case_id in sorted(late):
                if case_id not in seen and case_id in self.sides and normalize.agree(want, self.sides[case_id]):
                    seen.add(case_id)
                    similar.append(case_id)
        sure = self.distinct(sure)
        return sure, [i for i in self.distinct(similar) if i not in sure]


def decide_case(library, names, cites, year):
    """(status, library case id or None, reasons) for one judgment as cited (all its parallel reports together)."""
    hits, similar = {}, []
    for c in cites:
        parts = c["key"].split("|")
        if c["reporter"] == "insc":
            for case_id in library.by_insc.get((int(parts[1]), int(parts[2])), []):
                hits[case_id] = "its neutral citation"
        elif c["reporter"] == "scr":
            volume = parts[2]
            case_id = library.finder.scr_lookup(parts[1], volume.startswith("S"), volume.lstrip("S") or None, parts[3])
            if case_id:
                hits[case_id] = "its S.C.R. citation"
    if not hits:
        years = sorted({c["year"] for c in cites if c["year"]}) or ([year] if year else [])
        for left, right in names:
            for y in years:
                sure, near = library.by_names(left, right, y)
                hits.update({case_id: "both party names and the year" for case_id in sure})
                similar += near
    found = library.distinct(hits)
    if len(found) > 1 and names:                             # one citation number, several judgments: the names decide
        named = [i for i in found if i in library.sides and any(
            normalize.agree((normalize.side(a), normalize.side(b)), library.sides[i], loose=True) for a, b in names)]
        found = named or found
    if len(found) == 1:
        return "available", found[0], {"why": f"matched by {hits.get(found[0]) or next(iter(hits.values()))}"}
    if len(found) > 1:
        return "ambiguous", None, {"why": "the citation fits more than one library judgment", "candidates": found[:5]}
    similar = library.distinct(similar)
    if similar:
        return "ambiguous", None, {"why": "a library judgment of that year has nearly the same party names (spelled or "
                                          "worded differently); a person should confirm it is the same", "candidates": similar[:5]}
    court = normalize.court_of(cites) if cites else "unknown"
    if any(c["court"] == "sc" and c["year"] and c["year"] < 1950 for c in cites):
        return "extraction_failure", None, {"why": "a Supreme Court report dated before 1950: the text was read wrongly"}
    if court in OUTSIDE:
        return "unsupported", None, {"why": OUTSIDE[court]}
    if court == "sc" and names and all(normalize.damaged(a + b) for a, b in names):
        return "unresolved", None, {"why": "the party names are damaged by the scan, so the library cannot be checked for it"}
    if court == "sc" and (names or any(c["reporter"] == "insc" for c in cites)):
        return "potentially_missing", None, {"why": "a Supreme Court judgment, named precisely, that the library does not hold"}
    if court == "sc":
        return "unresolved", None, {"why": "a law-report citation with no party names; the library can only be checked "
                                           "by names, neutral citation or S.C.R. citation"}
    return "unresolved", None, {"why": "the court cannot be told from the citation" if cites else
                                       "party names and a year, but no law report: not enough to say it is missing"}


def _cases(db, library, authorities, cite_index):
    forms = {}
    for key, detail in db.execute("SELECT form_key, detail FROM lexsentinel_forms WHERE kind='case' "
                                  "AND form_key IN (SELECT DISTINCT form_key FROM lexsentinel_mentions)"):
        forms[key] = json.loads(detail)
    docs_of = dict(db.execute("SELECT form_key, COUNT(*) FROM lexsentinel_mentions WHERE relation='cites' "
                              "GROUP BY form_key").fetchall())
    parent = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for d in forms.values():                                 # reports printed side by side are one judgment
        keys = [c["key"] for c in d["cites"]]
        for other in keys[1:]:
            parent[root(other)] = root(keys[0])
    groups = defaultdict(list)
    for key, d in forms.items():
        groups[root(d["cites"][0]["key"]) if d["cites"] else key].append(key)
    form_rows, tally = [], Counter()
    for members in groups.values():
        cites = {c["key"]: c for k in members for c in forms[k]["cites"]}
        clash = max(Counter(c["reporter"] for c in cites.values()).values(), default=0) > 1
        for part in ([[k] for k in members] if clash else [members]):     # two SCC reports cannot be one judgment
            cites = list({c["key"]: c for k in part for c in forms[k]["cites"]}.values())
            spelled = sorted((k for k in part if forms[k]["names"]), key=lambda k: (-docs_of.get(k, 0), k))
            names = list(dict.fromkeys(tuple(forms[k]["names"]) for k in spelled))[:30]      # most used spellings first
            year = next((forms[k]["year"] for k in part if forms[k]["year"]), None)
            status, case_id, why = decide_case(library, names, cites, year)
            if clash:
                why["note"] = "its parallel citations disagree with other documents, so they were not combined"
            if case_id:
                authority, title = case_id, None             # held: its title is read from the library when shown
            else:
                authority = normalize.primary(cites)["key"] if cites else part[0][len("case|"):]
                printed = normalize.primary(cites)["text"] if cites else f"({year})"
                best = next((n for n in names if not normalize.damaged(n[0] + n[1])), names[0]) if names else None
                title = f"{best[0]} v. {best[1]}, {printed}" if best else printed
            authorities.setdefault(authority, {"kind": "case", "title": title, "year": year, "status": status,
                                               "library_doc": case_id, "evidence": why})
            for c in cites:
                cite_index[c["key"]] = authority
            evidence = json.dumps(why, ensure_ascii=False)
            form_rows += [(status, authority, evidence, k) for k in part]
            tally[status] += len(part)
    db.executemany("UPDATE lexsentinel_forms SET status=?, authority_id=?, evidence=? WHERE form_key=?", form_rows)
    db.executemany("UPDATE lexsentinel_mentions SET authority_id=?, status=?, note=NULL WHERE form_key=?",
                   [(authority, status, k) for status, authority, _, k in form_rows])
    return dict(tally)


def _initials(library, hint):
    """Library Acts whose title words start with the letters of a short form ('N.I. Act')."""
    letters = "".join(re.findall(r"[A-Za-z]", re.sub(r"\b(Act|Code|the|of)\b", "", hint))).lower()
    if not 2 <= len(letters) <= 6:
        return []
    out = []
    for entries in library.by_words.values():
        for _, title, _ in entries:
            words = [w for w in re.findall(r"[a-z]+", title.casefold()) if w not in ("the", "of", "and", "act", "for")]
            if "".join(w[0] for w in words) == letters:
                out.append(title)
    return out[:4]


def legal_facts():
    return json.loads((Path(__file__).with_name("legal_facts.json")).read_text(encoding="utf-8"))


def _acts(db, library, authorities):
    lib, forms = library.lib, {}
    facts = legal_facts()
    former = {(normalize.title_words(lib, f["old"]), normalize.year_of(f["old"])):
              (normalize.title_words(lib, f["new"]), normalize.YEAR_END.sub("", f["new"])) for f in facts["former_titles"]}
    stopped = {normalize.act_id(normalize.title_words(lib, r["old"]), normalize.year_of(r["old"])):
               r["old_applied_until"] + facts["margin_years"] for r in facts["replaced"]}
    docs_of = dict(db.execute("SELECT form_key, COUNT(*) FROM lexsentinel_mentions "
                              "WHERE relation IN ('refers_to','cites_provision') GROUP BY form_key").fetchall())
    for key, detail in db.execute("SELECT form_key, detail FROM lexsentinel_forms WHERE kind IN ('act','sec') "
                                  "AND form_key IN (SELECT DISTINCT form_key FROM lexsentinel_mentions)").fetchall():
        d = json.loads(detail)
        hint, titles = d.get("hint") or "", d.get("titles") or []
        words = normalize.hint_words(lib, hint)
        if len(titles) == 1 and not words & normalize.title_words(lib, titles[0]):
            # a pure short form ("IPC", "Cr.P.C."): it is the Act its title names, so it takes that Act's words
            words, hint = normalize.title_words(lib, titles[0]), normalize.YEAR_END.sub("", titles[0])
        renamed = former.get((words, d.get("year")))
        if renamed:                                          # an Act cited by its old title is the same Act
            words, hint = renamed
        forms[key] = (words, d.get("year"), titles, d.get("section"), hint)
    spelling = defaultdict(Counter)                          # how each Act (words + year) is usually written
    for key, (words, year, _, _, hint) in forms.items():
        spelling[(words, year)][hint] += docs_of.get(key, 0)
    # how many documents give each Act name WITH a year: tells a real older Act from a misprinted year
    db.execute("CREATE TEMP TABLE IF NOT EXISTS dated(form_key TEXT PRIMARY KEY, ident TEXT)")
    db.execute("DELETE FROM dated")
    db.executemany("INSERT INTO dated VALUES(?,?)", [(k, f"{' '.join(sorted(f[0]))}|{f[1]}") for k, f in forms.items() if f[1] and f[0]])
    cited = defaultdict(dict)
    for ident, n in db.execute("SELECT ident, COUNT(DISTINCT doc_id) FROM lexsentinel_mentions JOIN dated USING(form_key) "
                               "GROUP BY ident").fetchall():
        words, year = ident.rsplit("|", 1)
        cited[frozenset(words.split())][int(year)] = n
    weight = {}                                              # (words, year) -> how well attested that Act is
    names_in = defaultdict(lambda: defaultdict(set))         # year -> word -> the Act names of that year containing it
    for words, years in cited.items():
        for year, n in years.items():
            weight[(words, year)] = n
    for words, entries in library.by_words.items():
        for year, _, _ in entries:
            if year:
                weight[(words, year)] = float("inf")         # the library holds it: as well attested as can be
    for words, year in weight:
        for word in words:
            names_in[year][word].add(words)

    def usual(words, year, fallback):
        written = spelling.get((words, year))
        return f"{written.most_common(1)[0][0]}, {year}" if written and year else fallback

    def title_of(words, year):
        held = [t for y, t, _ in library.by_words.get(words, []) if y == year]
        return held[0] if held else usual(words, year, f"{' '.join(sorted(words))}, {year}")

    def real_years(words):
        """The years documents give for this Act name, leaving out years so rare that they are probably misprints."""
        years = cited.get(words, {})
        least = max(config.MIN_DOCS_FOR_VARIANT, REAL_SHARE * max(years.values(), default=0))
        return {y for y, n in years.items() if n >= least}

    def longer_name(words, year):
        """A fuller Act name of the same year that has all these words and is better attested ('Industrial Disputes
        Act, 1947' for 'Disputes Act, 1947'): the scan often loses the front of a name."""
        sets = [names_in[year].get(word, set()) for word in words]
        fuller = [o for o in (set.intersection(*sets) if sets else ()) if len(o) > len(words)
                  and weight.get((o, year), 0) > weight.get((words, year), 0)]
        return max(fuller, key=lambda o: (weight[(o, year)], sorted(o))) if fuller else None

    def act(words, year, title, known=False):
        held = [(y, t, doc) for y, t, doc in library.by_words.get(words, []) if year is None or y is None or y == year]
        if held:
            return {"id": normalize.act_id(words, held[0][0] or year), "title": held[0][1], "year": held[0][0] or year,
                    "doc": held[0][2], "known": True}
        return {"id": normalize.act_id(words, year), "title": title if known else usual(words, year, title), "year": year,
                "doc": None, "known": known}

    def candidates(words, year, titles, hint):
        found = {}
        for t in titles:                                     # a short name the chatbot already knows ("Evidence Act")
            ty = normalize.year_of(t)
            if not year or not ty or ty == year:
                c = act(normalize.title_words(lib, t), ty, t, known=True)
                found.setdefault(c["id"], c)
        if year and not found:
            c = act(words, year, f"{hint}, {year}")
            found.setdefault(c["id"], c)
        if not year:                                         # no year given: every Act of this name we know of
            for y, t, _ in library.by_words.get(words, []):
                c = act(words, y, t)
                found.setdefault(c["id"], c)
            for y in real_years(words):
                c = act(words, y, f"{hint}, {y}")
                found.setdefault(c["id"], c)
        return sorted(found.values(), key=lambda c: c["year"] or 0)

    def note_act(c, why):
        authorities.setdefault(c["id"], {"kind": "act", "title": None if c["doc"] else c["title"], "year": c["year"],
                                         "library_doc": c["doc"],
                                         "status": "available" if c["doc"] else "potentially_missing",
                                         "evidence": {"why": why}})

    plans = {}

    def unclear(key, authority, title, year, why, candidates_=None):
        evidence = {"why": why, **({"candidates": candidates_} if candidates_ else {})}
        authorities.setdefault(authority, {"kind": "act", "title": title, "year": year, "status": "unresolved",
                                           "library_doc": None, "evidence": evidence})
        plans[key] = ("fixed", authority, "unresolved")

    for key, (words, year, titles, _, hint) in forms.items():
        name = " ".join(sorted(words))
        label = hint + (f", {year}" if year else "")
        cands = candidates(words, year, titles, hint)
        alone = len(cands) == 1 and not cands[0]["known"]    # one Act, not held, and not a short name we know
        if (not cands or alone) and normalize.shortened(lib, hint):
            unclear(key, normalize.act_id(words, year), label, year,
                    "a short form; its full name is needed to check the library", _initials(library, hint))
        elif not cands:
            unclear(key, normalize.act_id(words, None), hint, None,
                    "no document gives this name a year, so it does not say which Act is meant")
        elif alone and year:
            real = (real_years(words) | {y for y, _, _ in library.by_words.get(words, []) if y}) - {year}
            fuller = longer_name(words, year)
            if real and year not in real_years(words):
                nearest = min(real, key=lambda y: (abs(y - year), y))
                unclear(key, cands[0]["id"], label, year, f"the year {year} is given by very few documents and may be a "
                        "misprint for another year of the same Act", [title_of(words, nearest)])
            elif fuller:
                unclear(key, cands[0]["id"], label, year, "probably the tail of a longer Act name of the same year, "
                        "cut short by the scan", [title_of(fuller, year)])
            else:
                plans[key] = ("by_date", cands, name)
        else:
            plans[key] = ("by_date", cands, name)

    seen = {}

    def outcome(key, doc_year):
        plan = plans[key]
        if plan[0] == "fixed":
            return plan[1], plan[2], None
        _, cands, name = plan
        section = forms[key][3]
        written = spelling.get((forms[key][0], None))        # show the usual spelling of the name, not one document's
        hint = written.most_common(1)[0][0] if written else forms[key][4]
        fits = [c for c in cands if doc_year is None or not c["year"] or c["year"] <= doc_year]
        if len(fits) > 1 and doc_year:                       # an old Code long replaced when the document was written
            fits = [c for c in fits if doc_year < stopped.get(c["id"], 10_000)] or fits
        if not fits:                                         # every Act of this name is later than the document
            first = min(c["year"] for c in cands)
            authority = f"act|{name}|before {first}"
            authorities.setdefault(authority, {
                "kind": "act", "title": f"{hint} (an earlier Act of this name, before {first})", "year": None,
                "status": "potentially_missing", "library_doc": None,
                "evidence": {"why": f"cited by documents older than {cands[0]['title']}, so it must be an earlier Act",
                             "candidates": [c["title"] for c in cands]}})
            return authority, "potentially_missing", f"section {section}" if section else None
        if len(fits) > 1:
            authority = f"ambig|act|{name}|{'/'.join(str(c['year']) for c in fits)}"
            authorities.setdefault(authority, {
                "kind": "act", "title": f"{hint}: " + " or ".join(c["title"] for c in fits), "year": None,
                "status": "ambiguous", "library_doc": None,
                "evidence": {"why": "no year is given and more than one Act of this name existed when the document was written",
                             "candidates": [f"{c['title']} ({'in the library' if c['doc'] else 'not in the library'})" for c in fits]}})
            return authority, "ambiguous", f"section {section}" if section else None
        c = fits[0]
        note_act(c, "same significant words and year as the library's title" if c["doc"] else
                 "an Act named with its year (or a known short name) that the library does not hold")
        have = library.sections.get(c["title"])
        if section and c["doc"] and have:
            authority = f"prov|{c['id'][4:]}|{section}"
            held = section in have
            authorities.setdefault(authority, {
                "kind": "provision", "title": None if held else f"Section {section}, {c['title']}", "year": c["year"],
                "status": "available" if held else "potentially_missing", "library_doc": c["doc"] if held else None,
                "evidence": {"why": "the library's copy has this section" if held else
                             f"the library's copy of {c['title']} has no section {section} (it may be an older numbering, "
                             "a repealed section, or a scanning slip)"}})
            return authority, "available" if held else "potentially_missing", None
        return c["id"], "available" if c["doc"] else "potentially_missing", f"section {section}" if section else None

    doc_year = {doc_id: (year if kind == "judgment" else None)      # an Act as amended may name later Acts
                for doc_id, year, kind in db.execute("SELECT doc_id, year, kind FROM lexsentinel_docs")}
    tally, pending, form_rows = Counter(), [], []
    for key in forms:
        results = set()
        for (doc_id,) in db.execute("SELECT doc_id FROM lexsentinel_mentions WHERE form_key=?", (key,)).fetchall():
            pair = (key, doc_year.get(doc_id))
            if pair not in seen:
                seen[pair] = outcome(*pair)
            authority, status, note = seen[pair]
            pending.append((authority, status, note, doc_id, key))
            results.add((authority, status))
            tally[status] += 1
        one = next(iter(results)) if len(results) == 1 else (None, "depends_on_date")
        form_rows.append((one[1], one[0], key))
        if len(pending) >= 50_000:
            db.executemany("UPDATE lexsentinel_mentions SET authority_id=?, status=?, note=? WHERE doc_id=? AND form_key=?", pending)
            pending = []
    db.executemany("UPDATE lexsentinel_mentions SET authority_id=?, status=?, note=? WHERE doc_id=? AND form_key=?", pending)
    db.executemany("UPDATE lexsentinel_forms SET status=?, authority_id=? WHERE form_key=?", form_rows)
    return dict(tally)


def _others(db, library, authorities):
    """Articles of the Constitution, rules and regulations, gazette notifications."""
    lib = library.lib
    held = library.by_words.get(frozenset({"constitution"}))
    authority = "const|india"
    authorities[authority] = {"kind": "constitution", "title": None if held else "The Constitution of India",
                              "year": 1950, "status": "available" if held else "potentially_missing",
                              "library_doc": held[0][2] if held else None,
                              "evidence": {"why": "held" if held else "no document titled Constitution is in the library"}}
    status = authorities[authority]["status"]
    db.execute("UPDATE lexsentinel_mentions SET authority_id=?, status=?, note=NULL WHERE relation='cites_article'", (authority, status))
    db.execute("UPDATE lexsentinel_forms SET authority_id=?, status=? WHERE kind='art'", (authority, status))
    rows = []
    for key, kind, detail in db.execute("SELECT form_key, kind, detail FROM lexsentinel_forms WHERE kind IN ('rule','regulation','notif') "
                                        "AND form_key IN (SELECT DISTINCT form_key FROM lexsentinel_mentions)").fetchall():
        d = json.loads(detail)
        if kind == "notif":
            name = f"{'S.O.' if d['series'] == 'so' else 'G.S.R.'} {d['number']}(E)" + (f" dated {d['date']}" if d.get("date") else "")
            status = "potentially_missing" if d.get("year") else "unresolved"
            why = "a gazette notification named by number and date" if d.get("year") else \
                "a notification number without a date: the numbers start again every year"
            authority, entry = key, {"kind": "notification", "title": name, "year": d.get("year"), "library_doc": None}
        else:
            words = normalize.hint_words(lib, d["title"])
            got = [(y, t, doc) for y, t, doc in library.by_words.get(words, []) if y in (None, d["year"])]
            authority = f"{kind}|{' '.join(sorted(words))}|{d['year']}"
            status = "available" if got else "potentially_missing"
            why = "same significant words and year as a library title" if got else \
                "subordinate legislation named with its year that the library does not hold"
            entry = {"kind": kind, "title": None if got else f"{d['title']}, {d['year']}", "year": d["year"],
                     "library_doc": got[0][2] if got else None}
        authorities.setdefault(authority, {**entry, "status": status, "evidence": {"why": why}})
        rows.append((status, authority, key))
    db.executemany("UPDATE lexsentinel_forms SET status=?, authority_id=? WHERE form_key=?", rows)
    db.executemany("UPDATE lexsentinel_mentions SET authority_id=?, status=?, note=NULL WHERE form_key=?", [(a, s, k) for s, a, k in rows])


def _write_authorities(db, authorities, cite_index, did_cases, did_acts):
    if did_cases:
        db.execute("DELETE FROM lexsentinel_authorities WHERE kind='case'")
        db.execute("DELETE FROM lexsentinel_cite_index")
        db.executemany("INSERT OR REPLACE INTO lexsentinel_cite_index VALUES(?,?)", list(cite_index.items()))
    if did_acts:
        db.execute("DELETE FROM lexsentinel_authorities WHERE kind!='case'")
    db.executemany("INSERT OR REPLACE INTO lexsentinel_authorities(authority_id, kind, title, year, status, library_doc, evidence) "
                   "VALUES(?,?,?,?,?,?,?)",
                   [(key, a["kind"], a["title"], a["year"], a["status"], a["library_doc"], json.dumps(a["evidence"], ensure_ascii=False))
                    for key, a in authorities.items()])
    # a document naming itself (its own title on page one, an Act's own short title) is not a citation
    db.execute("UPDATE lexsentinel_mentions SET status='self' WHERE status!='self' AND EXISTS (SELECT 1 FROM lexsentinel_authorities a "
               "WHERE a.authority_id=lexsentinel_mentions.authority_id AND a.library_doc=lexsentinel_mentions.doc_id)")
    db.execute("DROP TABLE IF EXISTS temp.tally")
    db.execute("CREATE TEMP TABLE tally AS SELECT m.authority_id AS a, COUNT(DISTINCT m.doc_id) AS docs, SUM(m.count) AS n "
               "FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) WHERE d.present=1 AND m.status!='self' AND m.authority_id IS NOT NULL "
               "GROUP BY m.authority_id")
    db.execute("CREATE INDEX temp.tally_a ON tally(a)")
    db.execute("UPDATE lexsentinel_authorities SET citing_docs=COALESCE((SELECT docs FROM tally WHERE a=authority_id),0), "
               "mentions=COALESCE((SELECT n FROM tally WHERE a=authority_id),0)")


def _thin(db):
    """A law named by a single document is not yet a gap to act on: in practice most such names are scanning slips."""
    least = config.policy().get("min_documents_for_a_law_gap", 2)
    rows = db.execute("SELECT authority_id, evidence FROM lexsentinel_authorities WHERE kind IN ('act','rule','regulation') "
                      "AND status='potentially_missing' AND citing_docs<?", (least,)).fetchall()
    for authority, evidence in rows:
        why = json.loads(evidence or "{}")
        why.update(was=why.get("why"), why=f"named by fewer than {least} documents: possibly a scanning slip, so not yet a gap to act on")
        db.execute("UPDATE lexsentinel_authorities SET status='unresolved', evidence=? WHERE authority_id=?",
                   (json.dumps(why, ensure_ascii=False), authority))
    db.execute("UPDATE lexsentinel_mentions SET status='unresolved' WHERE status='potentially_missing' AND authority_id IN "
               "(SELECT authority_id FROM lexsentinel_authorities WHERE status='unresolved' AND kind IN ('act','rule','regulation'))")
    return len(rows)


def gap_id(authority):
    return hashlib.sha1(authority.encode("utf-8")).hexdigest()[:16]


def _queue(db, did_cases, did_acts):
    """Bring the discovery queue in line with what was just decided. One row per gap, however often it is run."""
    weights = config.policy()["priority_weights"]
    stamp = store.now()
    current = {}

    def decided(kind):                                       # was this kind of authority looked at in this run?
        return did_cases if kind == "case" else did_acts

    for a in db.execute("SELECT * FROM lexsentinel_authorities WHERE status!='available' AND citing_docs>0"):
        if not decided(a["kind"]):
            continue
        priority = round(a["citing_docs"] * weights["kind"].get(a["kind"], 1.0) * weights["status"].get(a["status"], 0.0), 1)
        current[a["authority_id"]] = {**dict(a), "priority": priority, "examples": []}
    for authority, doc_id, where, raw in db.execute(
            "SELECT m.authority_id, m.doc_id, m.location, f.raw FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) "
            "JOIN lexsentinel_forms f USING(form_key) "
            "WHERE d.present=1 AND m.status NOT IN ('available','self') AND m.authority_id IS NOT NULL "
            "ORDER BY m.authority_id, m.count DESC, m.doc_id"):
        gap = current.get(authority)
        if gap is not None and len(gap["examples"]) < 3:             # a pointer: the passage is read from the library when shown
            gap["examples"].append({"doc": doc_id, "where": where, "as_written": raw})
    existing = {r["authority_id"]: r for r in db.execute("SELECT gap_id, authority_id, status, state, stage FROM lexsentinel_gaps")}
    counts = Counter()
    for authority, g in current.items():
        first = g["examples"][0] if g["examples"] else {}
        evidence = json.dumps({**json.loads(g["evidence"] or "{}"), "examples": g["examples"]}, ensure_ascii=False)
        collectable = g["status"] == "potentially_missing"
        old, ident = existing.get(authority), gap_id(authority)
        if old is None:
            db.execute("INSERT INTO lexsentinel_gaps(gap_id, authority_id, kind, title, status, original_citation, normalized, first_doc, "
                       "first_location, evidence, citing_docs, mentions, priority, discovered_at, updated_at, stage) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (ident, authority, g["kind"], g["title"], g["status"], first.get("as_written"), authority,
                        first.get("doc"), first.get("where"), evidence, g["citing_docs"], g["mentions"], g["priority"],
                        stamp, stamp, "discovered" if collectable else None))
            store.record(db, "gap", ident, "status", None, g["status"], note="discovered")
            counts["new"] += 1
            continue
        if old["status"] != g["status"]:
            store.record(db, "gap", ident, "status", old["status"], g["status"])
            counts["changed"] += 1
        if old["state"] == "closed":
            store.record(db, "gap", ident, "state", "closed", "open", note="cited again and still not held")
            counts["reopened"] += 1
        stage = old["stage"]
        if stage in (None, "discovered"):                    # never pull back work a person has started
            stage = "discovered" if collectable else None
        db.execute("UPDATE lexsentinel_gaps SET kind=?, title=?, status=?, original_citation=?, first_doc=?, first_location=?, evidence=?, "
                   "citing_docs=?, mentions=?, priority=?, updated_at=?, closed_reason=CASE WHEN state='dismissed' THEN closed_reason ELSE NULL END, stage=?, "
                   "state=CASE WHEN state='dismissed' THEN 'dismissed' ELSE 'open' END WHERE gap_id=?",   # a person's "no" stands
                   (g["kind"], g["title"], g["status"], first.get("as_written"), first.get("doc"), first.get("where"), evidence,
                    g["citing_docs"], g["mentions"], g["priority"], stamp, stage, ident))
    for authority, old in existing.items():                  # gaps that no longer exist are closed, never deleted
        if authority in current or old["state"] == "closed":
            continue
        row = db.execute("SELECT kind FROM lexsentinel_gaps WHERE gap_id=?", (old["gap_id"],)).fetchone()
        if not decided(row["kind"]):
            continue
        now_is = db.execute("SELECT authority_id FROM lexsentinel_cite_index WHERE cite_key=?", (authority,)).fetchone()
        target = db.execute("SELECT authority_id, status FROM lexsentinel_authorities WHERE authority_id=?",
                            (now_is[0] if now_is else authority,)).fetchone()
        if target and target["status"] == "available":
            reason = f"now in the library ({target['authority_id']})"
        elif target and target["authority_id"] != authority:
            reason = f"the same judgment as {target['authority_id']}"
            counts["decisions_carried"] += _carry(db, old, gap_id(target["authority_id"]), stamp)
        else:
            reason = "no longer cited by any document in the library"
        if old["state"] == "dismissed":                      # a person's "no" is kept on the old row as it was
            continue
        db.execute("UPDATE lexsentinel_gaps SET state='closed', closed_reason=?, updated_at=? WHERE gap_id=?", (reason, stamp, old["gap_id"]))
        store.record(db, "gap", old["gap_id"], "state", "open", "closed", note=reason)
        counts["closed"] += 1
    counts["open"] = db.execute("SELECT COUNT(*) FROM lexsentinel_gaps WHERE state='open'").fetchone()[0]
    return dict(counts)


def _carry(db, old, target, stamp):
    """The same judgment is now known under another id: a person's dismissal and any collection work follow it."""
    row = db.execute("SELECT state, stage FROM lexsentinel_gaps WHERE gap_id=?", (target,)).fetchone()
    if row is None or target == old["gap_id"]:
        return 0
    carried = 0
    if old["state"] == "dismissed" and row["state"] == "open":
        reason = db.execute("SELECT closed_reason FROM lexsentinel_gaps WHERE gap_id=?", (old["gap_id"],)).fetchone()[0]
        db.execute("UPDATE lexsentinel_gaps SET state='dismissed', closed_reason=?, updated_at=? WHERE gap_id=?",
                   (reason, stamp, target))
        store.record(db, "gap", target, "state", "open", "dismissed", note=f"carried from {old['gap_id']}: the same judgment")
        carried += 1
    moved = db.execute("UPDATE lexsentinel_collection SET gap_id=?, updated_at=? WHERE gap_id=?", (target, stamp, old["gap_id"])).rowcount
    if moved:
        db.execute("UPDATE lexsentinel_gaps SET stage=COALESCE(?, stage) WHERE gap_id=?", (old["stage"], target))
        store.record(db, "gap", target, "collection", old["gap_id"], target, note=f"{moved} collection item(s) carried: the same judgment")
        carried += moved
    return carried


def resolve(paths):
    with store.run_lock(paths, "resolve"):
        return _resolve(paths)


def _resolve(paths):
    """Decide every reference and bring the queue up to date. Returns counts."""
    db = store.open_db(paths)
    config.use_law_project(paths)
    try:
        lib = config.pattern_library()
    except Exception as error:
        log.warning("event=pattern_library_unavailable error=%r", error)
        lib = None
    run = store.start_run(db, "resolve", "")
    counts = {}
    try:
        library = Library(paths, lib)
        for where, message in library.problems:
            log.warning("event=library_part_unavailable part=%s error=%s", where, message)
        authorities, cite_index = {}, {}
        with db:
            for where, message in library.problems:
                store.problem(db, where, "resolve", message)
            if library.cases_ok:
                counts["judgments"] = _cases(db, library, authorities, cite_index)
            if library.acts_ok:
                counts["acts_and_sections"] = _acts(db, library, authorities)
                _others(db, library, authorities)
            _write_authorities(db, authorities, cite_index, library.cases_ok, library.acts_ok)
            if library.acts_ok:
                counts["named_by_one_document_only"] = _thin(db)
            counts["queue"] = _queue(db, library.cases_ok, library.acts_ok)
        counts["not_decided"] = [where for where, _ in library.problems]
    except BaseException as error:
        store.finish_run(db, run, f"stopped: {error!r}"[:200], counts)
        db.close()
        raise
    store.finish_run(db, run, "finished", counts)
    log.info("event=resolve_done %s", json.dumps(counts))
    db.close()
    return counts
