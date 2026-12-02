"""Opposing Counsel attacks the draft.

Model: for each point, name who it is limited to, then say whether it fits this person and question.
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
    "label": {"type": "string", "enum": ["answers", "related", "wrong_situation", "off_topic"]}},
    "required": ["number", "limit", "label"]}
SCHEMA = {"type": "object", "properties": {"verdicts": {"type": "array", "items": ITEM}}, "required": ["verdicts"]}

SYSTEM = ("You are Opposing Counsel, attacking a draft answer to the QUESTION. First, for each point, write in "
          "'limit' who or what the point is restricted to (for example: only people not yet arrested; only prisoners "
          "serving life; only the media), or 'none'. Then label it:\n"
          "answers = directly helps answer the question;\nrelated = useful background for this person;\n"
          "wrong_situation = its limit does not match what the question describes;\n"
          "off_topic = about something not asked.")
OBJECTIONS = {"wrong_situation": "it is for a different kind of person or situation",
              "off_topic": "it does not answer your question"}


def judge(question, points):
    """points: [(heading, point text)]. Returns one objection (or "") for each, or None for each if the model
    could not be asked: "not checked" must never look like "no objection"."""
    listing = "\n".join(f"{i}. [{heading}] {point}" for i, (heading, point) in enumerate(points, 1))
    reply = ask_model(SYSTEM, f"QUESTION: {question}\n\nPOINTS:\n{listing}", SCHEMA, agent="OPPOSING")
    if reply is None:
        return [None] * len(points)
    # Note: "limit: none" with "wrong_situation" looks self-contradictory, but the model uses it for "not relevant"
    # and is mostly right then (test_opposing_counsel.py lost 4 catches when it was ignored), so it is kept.
    found = {v["number"]: v["label"] for v in reply["verdicts"]}
    return [OBJECTIONS.get(found.get(i), "") for i in range(1, len(points) + 1)]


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
