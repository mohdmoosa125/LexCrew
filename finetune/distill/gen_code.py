"""Build the MISSING training-example types with plain CODE (no AI model writes any answer).

Every quote is copied word-for-word from your own data, so nothing can be invented.
Free, offline, takes about a minute. Output (kept apart from the Sonnet-written files):
  data/code_kept.jsonl, code_train.jsonl, code_test.jsonl

Types built here: mapping (old law -> new law), relevance, check (draft checking),
case (what the Supreme Court decided / final order), risk (lawyer needed), understand.
NOT built here: "explain simply" (needs real paraphrasing, which code cannot do).

Usage (C:/RAG System/.venv python):  python gen_code.py
"""
import argparse
import datetime
import difflib
import hashlib
import json
import random
import re
from collections import Counter

import gen

OUT = gen.OUT
KEPT = OUT / "code_kept.jsonl"
TARGETS = {"mapping": 486, "relevance": 522, "check": 490, "case": 746, "risk": 240, "understand": 118}

SHORT = {
    "The Indian Penal Code, 1860": "IPC", "The Code of Criminal Procedure, 1973": "CrPC",
    "The Indian Evidence Act, 1872": "Indian Evidence Act", "The Bharatiya Nyaya Sanhita, 2023": "BNS",
    "The Bharatiya Nagarik Suraksha Sanhita, 2023": "BNSS", "The Bharatiya Sakshya Adhiniyam, 2023": "BSA",
}
BAD = re.compile(r'["\u201c\u201d?\ufffd]')
MARGIN = re.compile(r"(?<![A-Za-z'\u2019.])[B-H](?![A-Za-z'\u2019.])")


def sentences(text, limit=1300, lo=50, hi=280):
    t = re.sub(r"\s+", " ", text[:limit])
    out = []
    for p in re.split(r"(?<=[.;:])\s+(?=[A-Z(\[])", t):
        p = p.strip()
        if (lo <= len(p) <= hi and not BAD.search(p) and not re.match(r"^\d+[A-Z]?\.\s", p)
                and p.count("(") == p.count(")") and not p.endswith(":")):
            out.append(p)
    return out


def sname(act):
    return SHORT.get(act, re.sub(r"^The\s+", "", act))


# ------------------------------------------------------------------ mapping
def mk_mapping(rng, D):
    old, new, rel = rng.choice(D.pairs)
    so, sn = sentences(old["text"]), sentences(new["text"])
    if not so or not sn:
        return None
    qo, qn = so[0], sn[0]
    word = "nearly identical" if rel == "near-identical" else "closely similar, with changes"
    note = ("Correspondence table, old to new criminal laws",
            f"{gen.src_label(old)} corresponds to {gen.src_label(new)} (marked: {word}). The Bharatiya Nyaya "
            "Sanhita, 2023, the Bharatiya Nagarik Suraksha Sanhita, 2023 and the Bharatiya Sakshya Adhiniyam, 2023 "
            "replaced the Indian Penal Code, 1860, the Code of Criminal Procedure, 1973 and the Indian Evidence "
            "Act, 1872 with effect from 1 July 2024.")
    entries = [("note", note), ("old", (gen.src_label(old), old["text"])), ("new", (gen.src_label(new), new["text"]))]
    rng.shuffle(entries)
    pos = {k: i + 1 for i, (k, _) in enumerate(entries)}
    src = gen.sources_block([v for _, v in entries])
    ratio = difflib.SequenceMatcher(None, gen.norm(old["text"])[:1200], gen.norm(new["text"])[:1200]).ratio()
    diff = ("The two texts are worded almost the same." if ratio >= 0.9 else
            "The two texts are partly reworded, so compare them in full before relying on either." if ratio >= 0.6 else
            "The new text is substantially reworded, so compare the two in full before relying on either.")
    o, n = f"{sname(old['act'])} section {old['no']}", f"{sname(new['act'])} section {new['no']}"
    head = f" ({old['heading']})" if old.get("heading") else ""
    if rng.random() < 0.7:
        q = rng.choice([f"What replaced {o}?", f"{o} ab new law me kis section me hai?",
                        f"I have an old matter under {o}{head}. Which section applies now?",
                        f"Is there a new provision for {o}? How is it different?",
                        f"Which section of the new criminal laws corresponds to {o}?"])
        lead = f"{gen.src_label(new)} is the provision that replaced {gen.src_label(old)} [S{pos['note']}]."
    else:
        q = rng.choice([f"Which old section became {n}?", f"{n} pehle purane law me kaun si section thi?",
                        f"What was {n} called before the new criminal laws?"])
        lead = f"{gen.src_label(old)} is the old provision that {gen.src_label(new)} replaced [S{pos['note']}]."
    a = (f"{lead} The correspondence table marks the two as {word}.\n\n"
         f"The old section includes: \"{qo}\" [S{pos['old']}]. The new section includes: \"{qn}\" [S{pos['new']}]. {diff}")
    err = gen.quotes_ok(a, src, need=2) or gen.cites_ok(a, 3)
    if err:
        return None
    return [gen.example("mapping", gen.SYS_ANSWER, f"Sources:\n{src}\n\nQuestion: {q}", a,
                        new["act"] + new["no"], {"relation": rel})]


# ------------------------------------------------------------------ relevance
def mk_relevance(rng, D):
    sec, sibs = D.section(rng, 0.35)
    nb = D.neighbours(rng, sec, sibs, 1)[0]
    h1, h2 = (sec.get("heading") or "").strip(), (nb.get("heading") or "").strip()
    if not h1 or not h2 or h1.lower() == h2.lower() or sec["act"] == nb["act"] and sec["no"] == nb["no"]:
        return None
    act = sname(sec["act"])
    if rng.random() < 0.5:
        q = rng.choice([f"What does Section {sec['no']} of the {act} say?",
                        f"Section {sec['no']} {act} kya kehta hai?",
                        f"Explain Section {sec['no']} of the {act}."])
        yes = f"[S1] is {gen.src_label(sec)}, the provision asked about."
        no = f"[S1] is {gen.src_label(nb)}, not Section {sec['no']} of the {sec['act']}."
    else:
        h = h1.lower().rstrip(".")
        q = rng.choice([f"What does the {act} say about {h}?", f"{h.capitalize()} - what is the rule under the {act}?",
                        f"{act} me {h} ke baare me kya likha hai?"])
        yes = f"[S1] is {gen.src_label(sec)}, which deals with {h}, the subject asked about."
        no = f"[S1] is {gen.src_label(nb)}, which deals with {h2.lower().rstrip('.')}, not {h}."
    tail = "\n\nIs [S1] relevant to the question?"
    out = []
    for piece, ok, why in ((sec, True, yes), (nb, False, no)):
        user = f"Question: {q}\n\nSource:\n{gen.sources_block(gen.sec_items([piece]))}{tail}"
        out.append(gen.example("relevance", gen.SYS_RELEVANCE, user,
                               json.dumps({"relevant": ok, "reason": why}, ensure_ascii=False), sec["act"]))
    return out


# ------------------------------------------------------------------ check
NUM_WORDS = ["one", "two", "three", "four", "five", "six", "seven", "ten", "fifteen", "thirty", "sixty", "ninety"]


def corrupt(s, rng):
    rules = []
    for w in NUM_WORDS:
        if re.search(rf"\b{w}\b", s):
            alt = rng.choice([x for x in NUM_WORDS if x != w])
            rules.append(lambda s=s, w=w, alt=alt: re.sub(rf"\b{w}\b", alt, s, count=1))
    if "not less than" in s:
        rules.append(lambda s=s: s.replace("not less than", "not more than", 1))
    if "not more than" in s:
        rules.append(lambda s=s: s.replace("not more than", "not less than", 1))
    for a, b in (("months", "years"), ("years", "months"), ("days", "months")):
        if re.search(rf"\b{a}\b", s):
            rules.append(lambda s=s, a=a, b=b: re.sub(rf"\b{a}\b", b, s, count=1))
    if not rules:
        return None
    out = rng.choice(rules)()
    return out if out != s else None


def mk_check(rng, D):
    sec, sibs = D.section(rng, 0.4)
    nb = D.neighbours(rng, sec, sibs, 1)[0]
    items = [sec, nb]
    rng.shuffle(items)
    src = gen.sources_block(gen.sec_items(items))
    pool = [(i, s) for i, it in enumerate(items, 1) for s in sentences(it["text"], 1300)]
    if len(pool) < 3:
        return None
    k = min(len(pool), rng.choice([3, 3, 4]))
    picks = rng.sample(pool, k)
    n_bad = min(rng.choices([0, 1, 2], [0.25, 0.45, 0.30])[0], k - 1)
    bad = set(rng.sample(range(k), n_bad))
    claims, draft = [], []
    for j, (i, sent) in enumerate(picks):
        if j in bad:
            c = corrupt(sent, rng) if rng.random() < 0.65 else None
            if c:
                claims.append({"claim": c, "verdict": "contradicted", "source": f"S{i}", "evidence": sent})
                draft.append(f"{c} [S{i}]")
                continue
            for _ in range(20):
                o = rng.choice(D.all_secs)
                if o["act"] in (sec["act"], nb["act"]):
                    continue
                cand = [x for x in sentences(o["text"], 1300) if gen.norm(x) not in gen.norm(src)]
                if cand:
                    c = rng.choice(cand)
                    ci = rng.randint(1, len(items))
                    claims.append({"claim": c, "verdict": "not_supported", "source": "none", "evidence": ""})
                    draft.append(f"{c} [S{ci}]")
                    break
            else:
                return None
        else:
            claims.append({"claim": sent, "verdict": "supported", "source": f"S{i}", "evidence": sent})
            draft.append(f"{sent} [S{i}]")
    for c in claims:
        if c["evidence"] and gen.norm(c["evidence"]).strip(" .,;:") not in gen.norm(src):
            return None
    q = rng.choice([f"What does Section {sec['no']} of the {sname(sec['act'])} say?",
                    f"Explain Section {sec['no']} ({sec.get('heading') or 'this provision'}) in the {sname(sec['act'])}."])
    wrong = sum(c["verdict"] != "supported" for c in claims)
    out = {"claims": claims, "overall": "pass" if wrong == 0 else "fail"}
    user = f"Sources:\n{src}\n\nQuestion: {q}\n\nDraft answer:\n{' '.join(draft)}"
    return [gen.example("check", gen.SYS_CHECK, user, json.dumps(out, ensure_ascii=False), sec["act"],
                        {"n_bad": wrong})]


# ------------------------------------------------------------------ case
def fmt_date(d):
    try:
        return datetime.date.fromisoformat(d).strftime("%d %B %Y").lstrip("0")
    except ValueError:
        return d


def held(head):
    m = re.search(r"\bHeld\b\s*[:\-\u2013\u2014]+\s*", head)
    if not m or m.end() > 1700:
        return None
    rest = re.sub(r"\s+", " ", head[m.end():m.end() + 700])
    out = ""
    for p in re.split(r"(?<=[.;])\s+(?=[A-Z(\[])", rest):
        if len(out) + len(p) > 380 and out:
            break
        out = (out + " " + p).strip()
    if not 60 <= len(out) <= 420 or BAD.search(out) or MARGIN.search(out):
        return None
    return out


def outcome(tail):
    t = re.sub(r"\s+", " ", tail)
    m = re.search(r"Result of the case:\s*([^.]{8,160}\.)", t)
    if m and not MARGIN.search(m.group(1)) and not BAD.search(m.group(1)):
        return "Result of the case: " + m.group(1).strip()
    best = None
    for x in sentences(tail, 1900, 40, 300):
        if re.search(r"pending|stand disposed", x, re.I) or MARGIN.search(x):
            continue
        if re.search(r"(appeals?|petitions?|writ|SLP|application)", x, re.I) and                 re.search(r"(allowed|dismissed|set aside|quashed)", x, re.I):
            best = x
    return best


def mk_case(rng, D):
    c = rng.choice(D.cases)
    title = re.sub(r"\s+", " ", c["title"]).strip()
    if not c["cite"] or not c["date"]:
        return None
    items = gen.case_items(c)
    src = gen.sources_block(items)
    ident = f"{title} ({c['cite']}), decided on {fmt_date(c['date'])}"
    if rng.random() < 0.6:
        h = held(gen.clip(c["head"], 2200))
        if not h:
            return None
        q = rng.choice([f"What did the Supreme Court decide in {title}?", f"Summarise the outcome in {title}.",
                        f"{title} me court ne kya decide kiya?", f"What is the main point of the judgment in {title}?"])
        a = (f"In {ident}, the summary printed at the start of the judgment states: \"{h}\" [S1]. "
             "For the full reasoning, read the judgment itself.")
    else:
        if len(items) < 2:
            return None
        o = outcome(gen.clip(c["tail"], 1900))
        if not o:
            return None
        q = rng.choice([f"What happened to the appeal in {title}?", f"What was the final order in {title}?",
                        f"{title} ka final order kya tha?"])
        a = f"In {ident}, the concluding part of the judgment says: \"{o}\" [S2]."
    err = gen.quotes_ok(a, src) or gen.cites_ok(a, len(items))
    if err:
        return None
    return [gen.example("case", gen.SYS_ANSWER, f"Sources:\n{src}\n\nQuestion: {q}", a, c["id"])]


# ------------------------------------------------------------------ risk
P = {"brother": ("he", "him"), "father": ("he", "him"), "husband": ("he", "him"), "son": ("he", "him"),
     "uncle": ("he", "him"), "cousin": ("he", "him"), "friend": ("he", "him"), "mother": ("she", "her"),
     "sister": ("she", "her"), "wife": ("she", "her"), "daughter": ("she", "her")}
CITY = ["Pune", "Lucknow", "Jaipur", "Indore", "Patna", "Hyderabad", "Kolkata", "Nagpur", "Surat", "Ranchi", "Bhopal"]
HI = ["bhai", "pita ji", "pati", "beta", "chacha", "dost"]
TRIG_TEXT = {
    "arrest": [
        "Police came to our house last night and arrested my {rel}. Nobody has told us what the charge is. What should we do now?",
        "My {rel} was arrested in {city} this morning after a complaint was filed. Can {obj} get bail?",
        "Kal raat police ne mere {hi} ko arrest kar liya, kuch bataya bhi nahi. Ab hum kya karein?"],
    "custody": [
        "My {rel} has been in police custody for {n} days and we have not been allowed to meet {obj}.",
        "My {rel} has been in judicial custody in {city} for {n} weeks. How can we get {obj} released?",
        "Mera {hi} {n} din se police custody me hai, milne bhi nahi de rahe."],
    "violence": [
        "My {rel} beat me badly last night and threatened to kill me if I told anyone. I am scared to go home.",
        "A group of men came to our shop in {city} and threatened to hurt my staff if we do not pay them.",
        "Mere {hi} ne mujhe bahut maara aur jaan se maarne ki dhamki di hai."],
    "deadline": [
        "I received a legal notice {n} days ago. It says I must reply within {m} days or a case will be filed against me.",
        "The court gave us {m} days to file our appeal and {n} days are already over.",
        "Mujhe legal notice mila hai, {m} din me jawab nahi diya to case kar denge. Abhi kya karoon?"],
}
SAFE_TEXT = [
    "I am a law student. Can you explain in simple words what the {topic} says, for my assignment?",
    "My landlord and I want to renew our rent agreement for another {n} months. What points should it include?",
    "We settled our old property dispute last year and a registered settlement deed was signed by both families. Is there anything else we should keep ready?",
    "I am planning to start a small {biz} business in {city} next year. Which registrations and laws should I look at?",
    "What is the difference between a bailable and a non-bailable offence? I read about it in the news.",
    "Mera dost ek company start karna chahta hai, uske liye kaun se laws dekhne padenge?",
    "I bought a mobile phone online last month and it works fine. What are my general rights as a consumer if something goes wrong later?",
    "I read that an arrested person has certain rights. In general, what are they? This is only for my own knowledge.",
]
TOPIC = ["Consumer Protection Act", "Indian Contract Act", "Right to Information Act", "Hindu Succession Act"]
BIZ = ["tailoring", "bakery", "tiffin service", "stationery", "online clothing"]


def mk_risk(rng, D):
    rel = rng.choice(list(P))
    fill = dict(rel=rel, obj=P[rel][1], city=rng.choice(CITY), hi=rng.choice(HI), n=rng.randint(2, 20),
                m=rng.randint(5, 30), topic=rng.choice(TOPIC), biz=rng.choice(BIZ))
    if rng.random() < 0.6:
        trig = rng.sample(list(TRIG_TEXT), rng.choice([1, 1, 2]))
        text = " Also, ".join(rng.choice(TRIG_TEXT[t]).format(**fill) for t in trig)
        urgency = "immediate" if set(trig) & {"arrest", "custody", "violence"} else "soon"
        out = {"needs_lawyer": True, "urgency": urgency, "triggers": trig,
               "reason": f"The message mentions {' and '.join(trig)}, and these always need a lawyer."}
    else:
        text = rng.choice(SAFE_TEXT).format(**fill)
        out = {"needs_lawyer": False, "urgency": "none", "triggers": [],
               "reason": "No arrest, custody, violence or running deadline is mentioned, so a general explanation is enough."}
    return [gen.example("risk", gen.SYS_RISK, text, json.dumps(out, ensure_ascii=False), text)]


# ------------------------------------------------------------------ understand
AREA_BY_KEYWORD = [
    ("Nagarik Suraksha", "criminal procedure"), ("Criminal Procedure", "criminal procedure"),
    ("Sakshya", "evidence"), ("Evidence", "evidence"), ("Penal", "criminal"), ("Nyaya Sanhita", "criminal"),
    ("Motor Vehicles", "transport"), ("Income-tax", "tax"), ("Customs", "tax"), ("Excise", "tax"),
    ("Companies", "company"), ("Consumer", "consumer"), ("Marriage", "family"), ("Succession", "family"),
    ("Guardian", "family"), ("Maintenance", "family"), ("Information Technology", "cyber"),
    ("Environment", "environment"), ("Forest", "environment"), ("Wild Life", "environment"),
    ("Copyright", "intellectual property"), ("Patent", "intellectual property"), ("Trade Marks", "intellectual property"),
    ("Industrial Disputes", "employment and labour"), ("Workmen", "employment and labour"),
    ("Employees", "employment and labour"), ("Army", "service and armed forces"),
    ("Air Force", "service and armed forces"), ("Border Security", "service and armed forces"),
    ("Negotiable Instruments", "banking and finance"), ("Banking", "banking and finance"),
    ("Contract", "contract"), ("Transfer of Property", "property"), ("Registration", "property"),
    ("Land", "land and revenue"),
]
VAGUE = [
    ("I have a legal problem and I don't know what to do. Please help.", "Can you tell me what happened and what kind of problem it is (for example money, property, family or police)?"),
    ("Mujhe court se kuch aaya hai, kya karna chahiye?", "What exactly did you receive from the court (a notice, summons or order), and what does it say?"),
    ("Someone cheated me. What can I do?", "How were you cheated (money, property or documents), and roughly when did it happen?"),
    ("My neighbour is troubling me a lot.", "What is your neighbour doing, and has it involved threats, damage or only noise or disputes?"),
]


def mk_understand(rng, D):
    if rng.random() < 0.18:
        q, ask = rng.choice(VAGUE)
        out = {"area": "other", "issues": ["the user's problem is not clear yet"], "search_queries": [],
               "acts_likely": [], "needs_clarification": True, "clarifying_question": ask}
        return [gen.example("understand", gen.SYS_UNDERSTAND, q, json.dumps(out, ensure_ascii=False), q)]
    sec, _ = D.section(rng, 0.2)
    area = next((a for k, a in AREA_BY_KEYWORD if k in sec["act"]), None)
    h = (sec.get("heading") or "").strip().rstrip(".").lower()
    if not area or len(h) < 8:
        return None
    act = sname(sec["act"])
    q = rng.choice([f"What does the {act} say about {h}?", f"Can someone explain {h} under the {act}?",
                    f"{h} ke baare me kanoon kya kehta hai?", f"{h}?"])
    out = {"area": area, "issues": [f"what the law says about {h}"],
           "search_queries": [h, f"{act} {h}", f"{h} provision"], "acts_likely": [sec["act"]],
           "needs_clarification": False, "clarifying_question": None}
    if q.startswith(h) or "kanoon" in q:
        out["acts_likely"] = [sec["act"]]
    return [gen.example("understand", gen.SYS_UNDERSTAND, q, json.dumps(out, ensure_ascii=False), sec["act"])]


BUILDERS = {"mapping": mk_mapping, "relevance": mk_relevance, "check": mk_check, "case": mk_case,
            "risk": mk_risk, "understand": mk_understand}


def main():
    argparse.ArgumentParser().parse_args()
    D = gen.Data()
    rng = random.Random(2026)
    seen, kept, tried = set(), [], Counter()
    for task, target in TARGETS.items():
        have = 0
        while have < target and tried[task] < target * 40:
            tried[task] += 1
            exs = BUILDERS[task](rng, D)
            if not exs:
                continue
            h = hashlib.md5("".join(e["messages"][1]["content"] for e in exs).encode()).hexdigest()
            if h in seen:
                continue
            seen.add(h)
            for e in exs:
                if have >= target:
                    break
                e["id"] = f"{task}-code-{have}"
                e["judge"] = {"method": "code"}
                e["writer"] = "code"
                e["split"] = "test" if gen.is_test(e["key"]) else "train"
                kept.append(e)
                have += 1
        print(f"{task:10} {have}/{target}  (tries {tried[task]})")
    with KEPT.open("w", encoding="utf-8") as f:
        for e in kept:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    rng.shuffle(kept)
    for split in ("train", "test"):
        rows = [e for e in kept if e["split"] == split]
        with (OUT / f"code_{split}.jsonl").open("w", encoding="utf-8") as f:
            for e in rows:
                f.write(json.dumps({"task": e["task"], "messages": e["messages"]}, ensure_ascii=False) + "\n")
        print(split, len(rows), dict(Counter(e["task"] for e in rows)))


if __name__ == "__main__":
    main()
