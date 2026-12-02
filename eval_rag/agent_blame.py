"""Agent blame: for each benchmark question, the FIRST agent in the pipeline where the expected law or judgment was
lost, or where the answer went wrong. Reads result files of run_eval.py; needs no model, Ollama or GPU.

    python -B eval_rag/agent_blame.py <result.json> [more ...]

Writes <result>.blame.md next to each input and prints a summary.

Order of the checks (the first that fails is blamed):
  1 Nexus        the expected Act's own words are absent from the search text, and the Act was not found
  2 LexScan      the expected Act section is not among the law hits   (CaseTrace: the judgment is not among the case hits)
  3 Insight      found, but no claim was drafted from it (and none was objected to or rejected)
  4 Counterpoint a claim from it was objected to and it did not reach the checked points
  5 CiteProof    a claim from it was rejected
  6 Scribe       refused although points passed / named a law not in the sources / left out the key rule
  7 OK           everything passed;  Model wording: everything passed but the key words are in neither points nor answer
Which claim came from which source is read from the trace (state/traces/<date>/<trace>.json) when it is there,
otherwise from the words of the claim. The labels are the developer's, not a lawyer's.
"""
import glob
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRACES = HERE / "state" / "traces"
CORRECTED = HERE / "loop" / "corrected"

AGENTS = ["Nexus", "LexScan", "CaseTrace", "Insight", "Counterpoint", "CiteProof", "Scribe", "Model wording", "OK"]
STAGE = {"Nexus": 0, "LexScan": 1, "CaseTrace": 1, "Insight": 2, "Counterpoint": 3, "CiteProof": 4, "Scribe": 5,
         "Model wording": 6, "OK": 7}

# Title words that say nothing about the subject (a lay question never uses them)
GENERIC = {"the", "of", "and", "for", "from", "with", "under", "act", "code", "india", "indian", "bharatiya",
           "nagarik", "suraksha", "sanhita", "nyaya", "sakshya", "adhiniyam", "rights", "protection", "prevention",
           "amendment", "provisions", "miscellaneous", "care", "on", "in", "to", "at", "workplace"}


def _short(text, n=160):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def law_match(name, expected):
    """Same rule as run_eval.law_match: the Act's title in the name, and (if given) one of the sections."""
    for act, sections in expected:
        if act.lower() in (name or "").lower():
            m = re.search(r"section (\S+)$", name)
            if not sections or (m and m[1] in sections):
                return True
    return False


def act_words(act):
    return [w for w in re.findall(r"[a-z]+", act.lower()) if len(w) >= 4 and w not in GENERIC]


def nexus_missed(search_text, expected_law):
    """True when every expected Act that HAS subject words has none of them in the search text."""
    text = (search_text or "").lower()
    with_words = [act_words(act) for act, _ in expected_law if act_words(act)]
    if not with_words:
        return False                       # e.g. BNSS: its title has no lay words, so Nexus cannot be judged on it
    return all(not any(w[:5] in text for w in words) for words in with_words)


def _text_mentions_law(text, expected_law):
    low = (text or "").lower()
    for act, sections in expected_law:
        if act.lower() in low:
            return True
        if any(re.search(r"\b(?:section|s\.)\s*" + re.escape(s.lower()) + r"\b", low) for s in sections):
            return True
    return False


def _text_mentions_case(text, case_rx):
    return any(r.search(text or "") for r in case_rx)


def load_trace(trace_id):
    if not trace_id:
        return None
    for path in sorted(glob.glob(str(TRACES / "*" / f"{trace_id}.json"))):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def load_answer_key():
    """{question id: first sentence of 'WHY THE CHATBOT MISSED IT'} from loop/corrected/*.md (optional)."""
    found = {}
    for path in sorted(CORRECTED.glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for block in re.split(r"\n(?=## )", text):
            m = re.match(r"## (\w+)\s", block)
            why = re.search(r"\*\*WHY THE CHATBOT MISSED IT\*\*\s*\n+(.+)", block)
            if m and why:
                found[m[1]] = _short(re.split(r"(?<=\.)\s", why[1].strip())[0], 200)
    return found


JUDGMENT_NAME = re.compile(r"\), (?:paragraph|unnumbered)|\bv\.\s")     # "TITLE (2014 INSC 221), paragraph 10"

ACT_RX = re.compile(r"((?:[A-Z][\w()'&-]*,?[ \t]+(?:(?:of|and|for|the|on|from|to)[ \t]+)*){1,10}"
                    r"(?:Act|Sanhita|Code|Adhiniyam))(?:,?[ \t]+(\d{4}))?")
# Short names people and the model use, and the title words they stand for
SHORT_NAMES = {"IPC": "penal code", "CrPC": "criminal procedure", "Cr.P.C.": "criminal procedure",
               "BNS": "nyaya sanhita", "BNSS": "nagarik suraksha", "BSA": "sakshya", "NDPS": "narcotic",
               "POCSO": "sexual offences", "CPC": "civil procedure"}


def laws_not_in_sources(body, entry, allow=()):
    """Acts the answer names that appear nowhere in the sources the agents worked from (nor in the allowed list)."""
    sources = [p.get("source", "") for p in entry.get("law_points") or []]
    sources += [re.sub(r"\s*\[[\d.]+\]$", "", h) for h in entry.get("law_hits") or []]
    all_text = " ".join(sources + list(allow) + [p.get(k) or "" for p in (entry.get("law_points") or [])
                                                 + (entry.get("case_points") or [])
                                                 for k in ("source", "summary", "quote")]).lower()
    strange = []
    for m in ACT_RX.finditer(body or ""):
        title, year = re.sub(r"^(?:The|the|Under|under|In|in|See|By)\s+", "", m[1].strip()), m[2] or ""
        words = set(act_words(title))
        if not words or title.lower() in all_text:
            continue
        if all(w in all_text for w in words) and (not year or year in all_text):
            continue
        name = f"{title}, {year}" if year else title
        if name not in strange:
            strange.append(name)
    for short, words in SHORT_NAMES.items():
        if re.search(r"(?<![\w.])" + re.escape(short) + r"(?![\w])", body or "") and words not in all_text \
                and short.lower() not in all_text and short not in strange:
            strange.append(short)
    return strange


def _claims_from(trace, matches, kind_prefix):
    """Trace claims whose source matches, as (verdict, objection, reason) for the expected source."""
    out = []
    for c in (trace or {}).get("claims") or []:
        if matches(c.get("source") or ""):
            out.append(c)
    return out


def _track(kind, entry, item, trace):
    """Blame for one kind of expected source ('law' or 'case'): (agent, verdict, evidence) or None if it got through."""
    if kind == "law":
        if not item.get("law"):
            return None
        expected = item["law"]
        found, cited = entry.get("law_found"), entry.get("law_cited")
        matches_name = lambda name: law_match(name, expected)
        matches_text = lambda text: _text_mentions_law(text, expected)
        prefix, finder = "L", "LexScan"
        if not found and nexus_missed(entry.get("search_text"), expected):
            return ("Nexus", "Nexus: searched with the wrong words",
                    f"search text: \"{_short(entry.get('search_text'), 140)}\" (expected {', '.join(a for a, _ in expected)})")
        if not found:
            top = "; ".join(_short(h, 80) for h in (entry.get("law_hits") or [])[:2]) or "nothing"
            want = "; ".join(f"{a} s.{'/'.join(s) or 'any'}" for a, s in expected)
            return ("LexScan", "LexScan: right section not found", f"wanted {want}; top 2 back: {top}")
    else:
        if not item.get("cases"):
            return None
        rx = [re.compile(r, re.IGNORECASE) for r in item["cases"]]
        found, cited = entry.get("case_found"), entry.get("case_cited")
        wildcard = any(r.search("x") for r in rx)          # "." = any judgment will do
        matches_name = lambda name: bool(JUDGMENT_NAME.search(name or "")) and _text_mentions_case(name, rx)
        matches_text = (lambda text: False) if wildcard else (lambda text: _text_mentions_case(text, rx))
        prefix, finder = "C", "CaseTrace"
        if not found:
            top = "; ".join(_short(h.split(" | para")[0], 80) for h in (entry.get("case_hits") or [])[:2]) or "nothing"
            return ("CaseTrace", "CaseTrace: right judgment not found",
                    f"wanted {' / '.join(item['cases'])}; top 2 back: {top}")
    if cited:
        return None

    # Found but not among the checked points: which agent dropped it?
    claims = _claims_from(trace, matches_name, prefix)
    objected = [c for c in claims if c.get("objection") and c.get("verdict") != "passed"]
    rejected = [c for c in claims if c.get("verdict") in ("rejected", "law words only")]
    objected_txt = [o for o in entry.get("objected") or [] if matches_text(o.get("point"))]
    rejected_txt = [r for r in entry.get("rejected") or []
                    if (r.get("source") or "").upper().startswith(prefix) and matches_text(r.get("point"))]
    if objected or objected_txt:
        if objected:
            c = objected[0]
            extra = f"; CiteProof also: {c['reason']}" if c.get("reason") else ""
            ev = f"{_short(c.get('source'), 70)}: objection \"{c['objection']}\"{extra}"
        else:
            o = objected_txt[0]
            ev = f"\"{_short(o.get('point'), 80)}\": objection \"{o.get('why')}\""
        return ("Counterpoint", "Counterpoint removed it", ev)
    if rejected or rejected_txt:
        if rejected:
            c = rejected[0]
            ev = f"{_short(c.get('source'), 70)}: {c.get('reason') or 'no reason kept'}"
        else:
            r = rejected_txt[0]
            ev = f"\"{_short(r.get('point'), 80)}\": {_short(r.get('why'), 100)}"
        return ("CiteProof", "CiteProof rejected it", ev)
    unavailable = [c for c in claims if c.get("verdict") == "unavailable"]
    if unavailable:
        return ("CiteProof", "CiteProof could not check it (model unavailable)", _short(unavailable[0].get("source"), 90))
    note = f"; {entry.get('evidence_dropped')} source(s) left out for room" if entry.get("evidence_dropped") else ""
    if any(c.get("verdict") == "passed" for c in claims):
        return ("CiteProof", "CiteProof passed it, but it is not among the checked points",
                f"{_short(claims[0].get('source'), 90)} passed, then dropped when the points were put together")
    if claims:
        return ("Insight", "Insight: found, not used",
                f"claim(s) drafted from it ended as '{claims[0].get('verdict')}'{note}")
    return ("Insight", "Insight: found, not used", f"found by {finder} but no claim was drafted from it{note}")


def blame(entry, item, trace=None):
    """(agent, verdict, evidence) for one result entry and its question."""
    written = entry.get("written") or ""
    body = re.split(r"\n\s*IMPORTANT\b", written, maxsplit=1)[0]
    points = (entry.get("law_points") or []) + (entry.get("case_points") or [])
    withheld = entry.get("withheld")

    if item.get("negative"):
        if entry.get("key") or withheld:
            return ("OK", "OK", "a question to refuse, and it was refused or answered as expected")
        return ("Scribe", "Scribe answered a question it should have refused", _short(body, 120))

    failures = [f for f in (_track("law", entry, item, trace), _track("case", entry, item, trace)) if f]
    if failures:
        return min(failures, key=lambda f: STAGE[f[0]])

    if withheld and points:
        return ("Scribe", f"Scribe refused: {_short(withheld, 90)}", f"{len(points)} point(s) had passed CiteProof")
    if withheld:
        return ("Scribe", f"Scribe refused: {_short(withheld, 90)}", "no checked points to answer from")
    strange = laws_not_in_sources(body, entry)
    if strange:
        return ("Scribe", "Scribe named a law not in the sources", "; ".join(strange[:3]))
    if item.get("law") and entry.get("law_shown") is False:
        return ("Scribe", "Scribe left out the expected Act", "the section passed CiteProof but is not cited in the answer")
    if item.get("cases") and entry.get("case_shown") is False:
        return ("Scribe", "Scribe left out the expected judgment", "the judgment passed CiteProof but is not cited in the answer")
    if entry.get("key"):
        return ("OK", "OK", "found, checked, cited, key words present")
    key_rx = re.compile(item["key"], re.IGNORECASE)
    in_points = [p for p in points if key_rx.search(" ".join(str(p.get(k) or "") for k in ("summary", "quote")))]
    if in_points:
        return ("Scribe", "Scribe left out the key rule",
                f"key /{item['key']}/ is in the checked point from {_short(in_points[0].get('source'), 70)} but not in the answer")
    return ("Model wording", "Model wording", f"all checks pass; key /{item['key']}/ is in neither the points nor the answer")


def questions_by_id():
    sys.path.insert(0, str(HERE))
    import questions as q
    items = {}
    for name in ("DEV", "HOLDOUT", "LAY", "AREAS", "OLDSEC"):
        for it in getattr(q, name, []) or []:
            items[it["id"]] = it
    return items


def report(path, items=None, answer_key=None):
    """Blame every entry of one result file; write <result>.blame.md; return the Counter of agents."""
    items = items if items is not None else questions_by_id()
    answer_key = answer_key if answer_key is not None else load_answer_key()
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    rows, counts = [], Counter()
    for entry in entries:
        item = items.get(entry.get("id"))
        if item is None:
            rows.append((entry.get("id"), "?", "question not in questions.py", ""))
            counts["unknown"] += 1
            continue
        agent, verdict, evidence = blame(entry, item, load_trace(entry.get("trace")))
        counts[agent] += 1
        rows.append((entry["id"], agent, verdict, evidence))
    out = Path(str(path)[: -len(".json")] + ".blame.md" if str(path).endswith(".json") else str(path) + ".blame.md")
    lines = [f"# Agent blame: {Path(path).name}", "",
             "For each question, the FIRST agent where the expected law or judgment was lost or the answer went wrong.",
             "Expected sources and keys are the developer's labels (eval_rag/questions.py), not a lawyer's.", "",
             "| id | verdict (agent) | evidence |", "|---|---|---|"]
    for qid, agent, verdict, evidence in rows:
        lines.append(f"| {qid} | {verdict} ({agent}) | {evidence.replace('|', '/')} |")
    keyed = [(qid, answer_key[qid]) for qid, *_ in rows if qid in answer_key]
    if keyed:
        lines += ["", "## What the hand-written answer key says (loop/corrected)", ""]
        lines += [f"- {qid}: {why}" for qid, why in keyed]
    lines += ["", "## Summary: questions lost at each agent", "", "| agent | questions |", "|---|---|"]
    lines += [f"| {a} | {counts[a]} |" for a in AGENTS + ["unknown"] if counts[a]]
    lines.append(f"| total | {sum(counts.values())} |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return counts, rows, out


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        print(__doc__)
        return 2
    items, answer_key = questions_by_id(), load_answer_key()
    for path in argv:
        counts, rows, out = report(path, items, answer_key)
        print(f"\n{path}\n  -> {out}")
        for qid, agent, verdict, evidence in rows:
            if agent != "OK":
                print(f"  {qid} | {verdict} ({agent}) | {_short(evidence, 140)}")
        print("  " + ", ".join(f"{a} {counts[a]}" for a in AGENTS + ["unknown"] if counts[a]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
