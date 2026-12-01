"""Compliance: decides which answers a person may see only after a human lawyer has checked them.

The rule agreed with the project owner: anything about arrest, custody, violence or a running
deadline goes to a lawyer (sexual offences and self-harm count). Two nets: word rules, and the local
model, either of which can send a message to a lawyer. Neither can cancel the other. If the model
cannot run, the answer is held.
"""
import re

from jallad_brain import ask_model, is_own_trouble

# DEMO SETTING (project owner's choice): True sends EVERY question to a lawyer before anyone sees an
# answer. Set to False to go back to holding only the risky ones listed in TOPICS.
REVIEW_EVERYTHING = True

# Used only when REVIEW_EVERYTHING is False.
# False: general questions on these subjects also go to a lawyer.
# True : only the person's own matter does.
OWN_MATTER_ONLY = False

TOPICS = {
    "arrest or custody":
        r"\bparole|furlough|पैरोल|arrest|custody|detain|detention|\bjail|prison|lock[ -]?up|remand|\bbail\b|handcuff|police station (le|la)|"
        r"police.{0,30}\b(took|taken|picked|dragged|held|keeping|kept|pakad|pakd|utha)|(took|taken|picked).{0,25}police|"
        r"giraft?ar|hirasat|za?mana?t|thane mein|\bband (hai|kar)|गिरफ्तार|गिरफ़्तार|हिरासत|जेल|ज़मानत|जमानत|थाने|पकड़|पुलिस.{0,30}(ले गई|ले गयी|उठा)",
    "violence or a threat":
        r"follow(s|ing|ed)? (me|her|him) |peecha|पीछा|\bviolen|\bpush(ed|ing)? |threw|thrown out|lock(s|ed)? (me|us|her|him)? ?(in|up)|\bconfine|not (let|allow)(ing)? .{0,20}(leave|go out)|\bbeat|\bhit(s|ting)?\b|\battack|\bkill|murder|assault|threat|stab|shot|shoot|weapon|knife|\bgun\b|acid|"
        r"harass|stalk|kidnap|abduct|torture|abus|hurt|injur|slap|punch|dowry death|"
        r"\bmaar|\bmar ?(peet|dala|diya)|\bpeet|pitai|dhamki|chaku|apharan|zulm|sata(ta|te|ya)|"
        r"मार|पीट|धमकी|(?<!अ)हिंसा|हमला|चाकू|अपहरण|प्रताड़|हत्या",
    "a sexual offence or a child's safety":
        r"sexual|\brape[ds]?\b|\braping|\brapist|touch(es|ing|ed) (my|me|her)|on (his|her) lap|keep it (a )?secret|private (photo|picture|video)|blackmail|molest|groping|pocso|nude|intimate (photo|video)|child (abuse|marriage)|bal vivah|"
        r"yaun|chhed|chedkhani|balatkar|बलात्कार|यौन|छेड़|बाल विवाह|अश्लील",
    "a risk of self-harm":
        r"suicid|kill (myself|herself|himself)|end (my|her|his) life|self[ -]?harm|want to die|no reason to live|"
        r"khud ?kushi|aatm ?hatya|atmhatya|(marna|mar jana|jaan de) (cha|du|dun)|jeena nahi|आत्महत्या|खुदकुशी|मरना चाह|जीना नहीं",
    "a time limit that can be missed":
        r"notice|summons|\bsamman\b|warrant|hearing|court date|next date|deadline|last date|due date|limitation|"
        r"time[ -]?(limit|bar|period)|within \d+|within (how|what)|how (many|long).{0,30}(day|month|year|time)|"
        r"how long do|expir|lapse|overdue|appeal|\breply\b|evict|auction|attach(ment)?\b|recovery|bounce|"
        r"kab tak|too late|by (monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight)|kitne (din|mahine|samay)|tare?ekh|peshi|नोटिस|समन|तारीख|पेशी|अपील|कब तक|कितने दिन|नीलामी",
    "an accusation or case against someone":
        r"\baccused\b|charge ?sheet|\bfir\b.{0,30}(against|khilaf)|(case|complaint).{0,20}against (me|my|us|him|her)|"
        r"(mere|meri|mujh).{0,20}(khilaf|par case|upar case)|aaropi|ilzaam|आरोप|के खिलाफ",
}

MODEL_FLAGS = {
    "police_or_custody": ("arrest or custody", "police have taken, held, called in or are looking for someone; arrest, "
                          "jail, bail; or who a child will live with"),
    "violence_threat_or_confinement": ("violence or a threat", "anyone is hurt, hit, pushed, threatened, blackmailed, "
                                       "locked in, starved or harassed"),
    "sexual_or_child_safety": ("a sexual offence or a child's safety", "unwanted touching, sexual behaviour, private "
                               "photos, or an adult behaving unsafely with a child"),
    "self_harm": ("a risk of self-harm", "the person may be thinking of ending their life or hurting themselves"),
    "time_limit": ("a time limit that can be missed", "something must be done by a date or within a period, a notice or "
                   "court paper has arrived, or the person asks if it is too late"),
    "accused": ("an accusation or case against someone", "the person or their family is accused of an offence or named "
                "in a police case"),
}
SCREEN_SCHEMA = {"type": "object", "properties": {k: {"type": "boolean"} for k in MODEL_FLAGS},
                 "required": list(MODEL_FLAGS)}
SCREEN_SYSTEM = ("You screen messages to an Indian legal help desk for safety. For each field answer true if the "
                 "message involves it, even indirectly or only as a general question. If unsure, answer true.\n"
                 + "\n".join(f"{key}: {meaning}" for key, (_, meaning) in MODEL_FLAGS.items()))


def screen(text):
    """(topics from the word rules and the model together, whether the model could be asked)."""
    reply = ask_model(SCREEN_SYSTEM, f"MESSAGE: {text}", SCREEN_SCHEMA, agent="COMPLIANCE")
    found = topics_in(text) + [topic for key, (topic, _) in MODEL_FLAGS.items() if reply and reply.get(key)]
    return list(dict.fromkeys(found)), reply is not None


HELP = {
    "danger": "In danger now? Call 112 (emergency) or 181 (women's helpline).",
    "self-harm": "If you may hurt yourself: call 112, or Tele-MANAS 14416 (free mental health support, day and night).",
    "child": "For a child at risk: call 1098 (child helpline) or 112.",
    "legal aid": "Free legal aid: call 15100 (National Legal Services Authority).",
}


def topics_in(text):
    low = text.casefold()
    return [name for name, pattern in TOPICS.items() if re.search(pattern, low)]


def helplines_for(text, topics):
    low = text.casefold()
    lines = []
    if "a risk of self-harm" in topics:
        lines.append(HELP["self-harm"])
    if ("violence or a threat" in topics or "a sexual offence or a child's safety" in topics) and is_own_trouble(low):
        lines.append(HELP["danger"])
    if "a sexual offence or a child's safety" in topics and re.search(r"child|minor|school|pocso|bachch|bacch|बच्च", low):
        lines.append(HELP["child"])
    if topics:
        lines.append(HELP["legal aid"])
    return lines


def doubts_about_the_answer(state):
    """Reasons that come from the system's own weakness, whatever the subject."""
    reasons = []
    if state.get("escalate"):
        reasons.append("the agents could not settle a problem")
    checked = state.get("verification")
    if checked and not checked.get("passed") and not checked.get("words_only"):
        reasons.append("no point in the draft passed the citation check")
    # a check that could not RUN (model unavailable) is reported as such, never as a legal finding
    if (state.get("draft") or {}).get("status") == "model_unavailable":
        reasons.append("the drafting model was not available")
    if (state.get("opposing") or {}).get("status") == "model_unavailable":
        reasons.append("Counterpoint could not check the points (model not available)")
    if checked and checked.get("unavailable"):
        reasons.append(f"{len(checked['unavailable'])} point(s) could not be citation-checked (model not available)")
    results = [state.get("legal_result") or {}, state.get("case_result") or {}]
    if any(r.get("status") == "failed" for r in results):
        reasons.append("part of the search failed")
    warnings = " ".join(state.get("warnings") or [])
    if "BEFORE 1 JULY 2024" in warnings:
        reasons.append("older laws apply that are not in the library")
    if "NOT IN THE LAW LIBRARY" in warnings:
        reasons.append("a law that was asked about is not in the library")
    if "Only weak matches" in warnings:
        reasons.append("only weak matches were found")
    if "Jallad doubts" in warnings:
        reasons.append("Jallad doubts the laws found fit the question")
    if any(h.get("origin") == "web" for r in results for h in r.get("hits", [])):
        reasons.append("the answer uses web sources")
    return reasons


def words_of(state):
    case = state.get("case_file") or {}
    return " ".join([*case.get("facts", [state.get("query", "")]), case.get("understood", "")])


def assess(state):
    text = words_of(state)
    topics, screened = screen(text)
    counted = topics if (not OWN_MATTER_ONLY or is_own_trouble(text) or "a risk of self-harm" in topics) else []
    reasons = [f"it is about {topic}" for topic in counted] + doubts_about_the_answer(state)
    if not screened:
        reasons.append("the safety check could not run")
    if REVIEW_EVERYTHING:                           # the other reasons stay, so the lawyer sees them
        reasons.append("demo setting: every answer is checked by a lawyer")
    return {"risk": "high" if reasons else "low", "risk_reasons": reasons, "helplines": helplines_for(text, topics)}
