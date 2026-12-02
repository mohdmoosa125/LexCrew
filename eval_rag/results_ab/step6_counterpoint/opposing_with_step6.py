"""Opposing Counsel attacks the draft.

Model: for each point, name who it is limited to, say whether this person fits that limit (yes / maybe / no),
       then label it. Code: "wrong situation" stands only when the person does not fit (step 6, 2026-12-02).
Code : what the draft left out - provisos in the cited sections, and time limits or punishments the
       person asked about that no point mentions.
Nothing is deleted. Objected points are moved to their own list so the person can judge.
Objections are final. (2026-12-02: an advisory mode was tried and reverted: blind grading showed it kept
wrong-law points, H03/H07.)
"""
import re

from jallad_brain import ask_model

ITEM = {"type": "object", "properties": {
    "number": {"type": "integer"}, "limit": {"type": "string", "maxLength": 100},
    "fits": {"type": "string", "enum": ["yes", "maybe", "no"]},
    "label": {"type": "string", "enum": ["answers", "related", "wrong_situation", "off_topic"]}},
    "required": ["number", "limit", "fits", "label"]}
SCHEMA = {"type": "object", "properties": {"verdicts": {"type": "array", "items": ITEM}}, "required": ["verdicts"]}

# 2026-12-02 (step 6): the model called correct points "wrong_situation" when their limit MATCHED the question
# (arrest of a woman for "can police arrest a woman at night", default bail for "no chargesheet after 100 days"),
# and when the point stated its own condition ("if the offence is punishable with ten years ..."). It now says
# first whether the person fits the limit ("fits"), and only "no" can make a "wrong_situation" objection.
SYSTEM = ("You are Opposing Counsel, checking each point of a draft answer against the QUESTION.\n"
          "1. 'limit': who or what the point is restricted to (for example: only people not yet arrested; only "
          "prisoners serving life; only the media; only Tamil Nadu), or 'none'.\n"
          "2. 'fits': does the person in the QUESTION fall within that limit?\n"
          "yes = the question's person or situation is the one the limit names (a point on arresting women, for a "
          "question on arresting a woman), or the limit is 'none';\n"
          "maybe = the limit is a detail of the case the question does not give and the person may well meet (how "
          "serious the offence is, how much time has passed, what the court or police did, whether a condition "
          "applies). A point that states its own condition ('if ...', 'unless ...', 'for offences punishable "
          "with ...') is 'maybe' when the question does not say;\n"
          "no = the question's own facts put the person outside the limit (the question says he was already "
          "arrested and the point is only for people not yet arrested; the person is a man and the point is only "
          "for women), or the limit is a special role, status, "
          "place or relationship (public servant, carrier, banker, child marriage, one State, a foreign country) "
          "that the question gives no sign of. A point about the law of another country is 'no' for a question "
          "about India.\n"
          "Read the question's facts with ordinary legal sense before you say 'no': a sixteen-year-old is a child "
          "in law, a tenant renting a flat is a lessee, theft is an offence against property.\n"
          "3. 'label':\nanswers = directly helps answer the question;\nrelated = useful background for this person;\n"
          "wrong_situation = 'fits' is no;\noff_topic = about a different legal question than the one asked, even "
          "if the point is true and its limit fits ('fits' is only about the limit).\n"
          "A court judgment that states the rule the question asks about answers it.")
OBJECTIONS = {"wrong_situation": "it is for a different kind of person or situation",
              "off_topic": "it does not answer your question",
              "foreign": "it is about the law of other countries, not India"}

# A point that reports other countries' law (a judgment's survey of foreign law, not its holding). The model gave
# such points "fits: yes" (limit "none"), so code catches them, unless the question itself asks about foreign law.
FOREIGN_POINT = re.compile(
    r"\b(several|other|many|some|various|certain) (other )?(countries|nations|jurisdictions)\b|\bforeign (countries|"
    r"jurisdictions|law)\b|\b(in|of) (britain|england|the united kingdom|the uk|the united states|the u\.s\.|america|"
    r"canada|australia)\b|\b(american|u\.s\.|british|english) (constitution|law|courts?|statute)", re.IGNORECASE)
FOREIGN_ASKED = re.compile(r"\b(abroad|foreign|other countries|international|amendment|miranda|united kingdom|uk|"
                           r"england|britain|british|united states|usa|u\.s\.|america|american|canada|australia|"
                           r"pakistan|bangladesh|nepal|uae|dubai|singapore)\b", re.IGNORECASE)


def about_foreign_law(point, question):
    """True when the point reports other countries' law and the question does not ask about any foreign law."""
    return bool(FOREIGN_POINT.search(point)) and not FOREIGN_ASKED.search(question)


FILLER = {"only", "people", "persons", "person", "those", "who", "whom", "which", "with", "that", "have", "been",
          "under", "where", "when", "from", "into", "their", "they", "them", "some", "such", "case", "cases", "none"}
UNDER_18 = re.compile(r"\b(1[0-7]|[1-9])[- ]?(years?|yrs?)[- ]?old\b|\b(minor|juvenile|child|son|daughter) (aged|of) "
                      r"(1[0-7]|[1-9])\b", re.IGNORECASE)
ACCUSED = re.compile(r"\b(charged|accused|arrested|booked|caught|committed|FIR)\b", re.IGNORECASE)


def limit_in_question(limit, question):
    """True when every significant word of the point's limit is in the question itself ("a woman" for "Can police
    arrest a woman at night?"): then the point is about the very person the question names. A stated age under 18
    counts as "child / minor / juvenile"."""
    words = {w for w in re.findall(r"[a-z]{4,}", (limit or "").lower()) if w not in FILLER}
    if not words:
        return False
    asked = {w[:5] for w in re.findall(r"[a-z]{4,}", question.lower())}
    if UNDER_18.search(question):
        asked |= {"child", "minor", "juven"}
        if ACCUSED.search(question):          # the law's own words for a child accused of an offence
            asked |= {"confl", "found", "alleg"}
    return all(w[:5] in asked for w in words)


def objection(verdict, question=""):
    """One model verdict -> the objection ("" for none). "wrong_situation" stands only when the model also said the
    person does not fit the point's limit (its own "fits: yes / maybe" contradicts the label), and the limit is not
    simply the person the question names (step 6)."""
    if not verdict:
        return ""
    label = verdict.get("label")
    if label == "wrong_situation" and (verdict.get("fits") in ("yes", "maybe")
                                       or limit_in_question(verdict.get("limit"), question)):
        return ""
    return OBJECTIONS.get(label, "")


def judge(question, points):
    """points: [(heading, point text)]. Returns one objection (or "") for each, or None for each if the model
    could not be asked: "not checked" must never look like "no objection"."""
    listing = "\n".join(f"{i}. [{heading}] {point}" for i, (heading, point) in enumerate(points, 1))
    reply = ask_model(SYSTEM, f"QUESTION: {question}\n\nPOINTS:\n{listing}", SCHEMA, agent="OPPOSING")
    if reply is None:
        return [None] * len(points)
    found = {v.get("number"): v for v in reply["verdicts"]}
    return [objection(found.get(i), question)
            or (OBJECTIONS["foreign"] if about_foreign_law(point, question) else "")
            for i, (_, point) in enumerate(points, 1)]


# ------------------------------------------------------------------ what did the draft leave out? (code)

CONDITION = re.compile(r"\bProvided\s+(?:(?:further|also)\s+)?that\b|(?<=\n)Exception\s?\d?\b")
TIME = re.compile(r"\b(\d+|one|two|three|six|seven|ten|fifteen|thirty|sixty|ninety|twenty-four)[ -]+"
                  r"(hours?|days?|months?|years?)\b", re.IGNORECASE)
PUNISHMENT = re.compile(r"\bshall (also )?be (punish|liable)|punished with|imprisonment|with fine", re.IGNORECASE)
ASKS_TIME = re.compile(r"how (many|long)|within|time limit|deadline|kitne? (din|mahine|samay)|कितने", re.IGNORECASE)
ASKS_PENALTY = re.compile(r"punish|sentence|penalty|saza|सज़ा|सजा", re.IGNORECASE)


def short(text, limit=240):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def stems(text):
    return {word[:5] for word in re.findall(r"[a-z]{4,}", text.lower())}


def conditions_left_out(draft, labels):
    """Provisos and exceptions of the cited law sections that no quote covers."""
    out = []
    for label in labels:
        source = draft["evidence"].get(label)
        if not source or source["kind"] != "law":
            continue
        quoted = " ".join(" ".join(c["quote"].split()) for c in draft["claims"] if c["source"].strip("[] ") == label)
        text, found = source["text"], []
        starts = [m.start() for m in CONDITION.finditer(text)] + [len(text)]
        for start, end in zip(starts, starts[1:]):              # one proviso each, up to the next one
            part = text[start:end].split("Explanation")[0].strip()
            first = part.split("\n")[0].strip()
            introduces_list = first.endswith(("—", "-", ":", "unless", "namely"))
            found.append(part if introduces_list else first)
        missed = [m for m in found if " ".join(m.split())[:60] not in quoted]
        if missed:
            out.append({"source": label, "first": [short(m, 900) for m in missed[:2]], "more": max(len(missed) - 2, 0)})
    return out


def figures_left_out(question, draft, labels, shown_text):
    """The person asked for a time limit or a punishment and no point gives one."""
    wanted = []
    if ASKS_TIME.search(question) and not TIME.search(shown_text):
        wanted.append(("time limit", TIME))
    if ASKS_PENALTY.search(question) and not PUNISHMENT.search(shown_text):
        wanted.append(("punishment", PUNISHMENT))
    out = []
    for name, pattern in wanted:
        found = []
        for label, source in draft["evidence"].items():
            if source["kind"] != "law" or label in labels["objected"]:
                continue
            sentences = re.split(r"(?<=[.;:])\s+|\n", source["text"])
            found += [(label, short(s)) for s in sentences if pattern.search(s)]
        if found:
            asked = stems(question)                 # the line closest to the question comes first
            found.sort(key=lambda item: -len(asked & stems(item[1])))
            out.append({"asked": name, "found": found[:3]})
    return out


def attack(state):
    draft, case = state["draft"], state["case_file"]
    question = case.get("understood") or case["question"]
    claims = draft["claims"]
    if not claims:
        return {"objections": {}, "conditions": [], "figures": []}
    points = []
    for c in claims:
        source = draft["evidence"].get(c["source"].strip("[] ").upper())
        heading = (source or {}).get("heading") or "court judgment"
        points.append((heading, c["point"]))
    # points already judged keep their verdict: after one point is mended, only the new point is judged
    before = state.get("opposing") or {}
    known = {i: (before.get("objections_by_id") or {}).get(i, "") for i in before.get("judged") or []}
    fresh = [n for n, c in enumerate(claims) if c.get("id") not in known]
    judged = judge(question, [points[n] for n in fresh]) if fresh else []
    verdicts = [known.get(c.get("id"), "") for c in claims]
    for n, verdict in zip(fresh, judged):
        verdicts[n] = verdict
    status = "model_unavailable" if any(v is None for v in verdicts) else "ok"   # not "no objection"
    objections = {c["point"]: why for c, why in zip(claims, verdicts) if why}
    by_id = {c["id"]: why for c, why in zip(claims, verdicts) if why and c.get("id")}
    kept = [c for c in claims if c["point"] not in objections]
    used = list(dict.fromkeys(c["source"].strip("[] ").upper() for c in kept))
    objected = {c["source"].strip("[] ").upper() for c in claims if c["point"] in objections} - set(used)
    shown = " ".join(f"{c['point']} {c['quote']}" for c in kept if c["source"].strip("[] ").upper().startswith("L"))
    return {"objections": objections, "objections_by_id": by_id, "status": status,
            "judged": [c["id"] for c, v in zip(claims, verdicts) if c.get("id") and v is not None],
            "conditions": conditions_left_out(draft, used),
            "figures": figures_left_out(question, draft, {"objected": objected}, shown)}
