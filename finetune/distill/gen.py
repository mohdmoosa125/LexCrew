"""Distillation data generator: Claude Sonnet 5.5 writes LexCrew training examples
from OUR real legal text, then a second Sonnet call grades each one.

Every example is grounded in real text sampled by this script (never invented by the model):
  data_v2 provisions (849 acts), C:/Data statutes.jsonl (IPC/CrPC/IEA <-> BNS/BNSS/BSA),
  judgments_aws (Supreme Court 1950-2026).

Checks before an example is kept:
  1. every "double-quoted" passage must appear word-for-word in the sources
  2. every [S#] citation must point at a real source
  3. "not in sources" answers must not leak the hidden section's text
  4. a separate Sonnet grading call must pass it with score >= 4

Usage (C:/RAG System/.venv python):
  python gen.py --pilot            # 3 kept per task, prints cost
  python gen.py                    # full run (resumes where it stopped)
  python gen.py --build            # only rebuild train/test files from what is kept
Key: ANTHROPIC_API_KEY in c:/agentic AI/.env (never printed).
"""
import argparse
import asyncio
import csv
import glob
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "finetune" / "vendor"))
import anthropic  # noqa: E402

OUT = HERE.parent / "data"
KEPT = OUT / "distill_kept.jsonl"
REJECTED = OUT / "distill_rejected.jsonl"
USAGE = OUT / "distill_usage.json"
CASE_CACHE = HERE / "case_cache.jsonl"

PROVISIONS = ROOT / "library" / "acts" / "provisions" / "provisions.jsonl"
STATUTES = ROOT / "library" / "source_data" / "law-data-2026-11-30" / "statutes.jsonl"
CASE_PARTS = ROOT / "library" / "judgments_processed" / "parts"

MODEL = "claude-sonnet-5-5"
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ = 2.00, 10.00, 0.10  # $ per 1M tokens

TARGETS = {  # kept examples per task (train + ~5% test) = 5,000
    "grounded": 1250, "not_in_sources": 750, "relevance": 750, "mapping": 500,
    "case": 750, "check": 500, "risk": 250, "understand": 125, "explain": 125,
}
MAX_SRC_CHARS = 2200      # per source
MAX_ALL_SRC = 5600        # all sources together (keeps examples under ~2k tokens)

NEW_CODES = ("The Bharatiya Nyaya Sanhita, 2023", "The Bharatiya Nagarik Suraksha Sanhita, 2023",
             "The Bharatiya Sakshya Adhiniyam, 2023")
OLD_CODES = ("The Indian Penal Code, 1860", "The Code of Criminal Procedure, 1973",
             "The Indian Evidence Act, 1872")

STYLES = [
    "an ordinary person in simple English, describing their own situation in 1-3 sentences",
    "an ordinary person writing in Hinglish (Hindi in Roman letters mixed with English), casual tone",
    "a law student, precise, may name the Act",
    "a practising advocate, terse, uses legal terms, may cite the section number",
    "a small business owner worried about compliance or liability",
    "a very short search-style query (under 12 words) with one or two spelling mistakes",
    "a long message (4-6 sentences) with background details, some of them irrelevant",
    "a worried family member asking on behalf of someone else",
]

# ---------------------------------------------------------------- student prompts
SYS_ANSWER = (
    "You are LexCrew, a careful Indian legal assistant. Answer only from the numbered sources "
    "in the user's message and cite them like [S1]. Put exact words from a source in double quotes. "
    "If the sources do not answer the question, say so plainly and say what is missing. "
    "Never invent sections, punishments, cases, dates or quotes. Answer in plain English."
)
SYS_RELEVANCE = (
    "You judge whether one source passage helps answer a legal question. Reply with JSON only: "
    '{"relevant": true or false, "reason": "<one sentence>"}'
)
SYS_CHECK = (
    "You are a citation checker. Check every factual claim in the draft answer against the numbered "
    "sources. Reply with JSON only: {\"claims\": [{\"claim\": str, \"verdict\": \"supported\" | "
    "\"not_supported\" | \"contradicted\", \"source\": \"S1\" | \"none\", \"evidence\": "
    "\"<exact quote or empty>\"}], \"overall\": \"pass\" | \"fail\"}"
)
SYS_RISK = (
    "You decide whether a user's legal situation must go to a human lawyer. Arrest, police custody, "
    "violence or threats, or a running legal deadline always need a lawyer. Reply with JSON only: "
    '{"needs_lawyer": bool, "urgency": "immediate" | "soon" | "none", "triggers": [..], "reason": str}'
)
SYS_UNDERSTAND = (
    "You turn a user's legal question into search instructions for an Indian law database. Reply with "
    'JSON only: {"area": str, "issues": [str], "search_queries": [str], "acts_likely": [str], '
    '"needs_clarification": bool, "clarifying_question": str or null}'
)

GEN_SYSTEM = """You write training data for a small Indian legal assistant model; it will learn by copying your answers, so they must be exemplary.
Hard rules:
- Build every answer ONLY from the numbered sources given. Do not add outside legal facts: no section numbers, punishments, time limits, case names or dates that are not in the sources.
- Put exact words from a source inside straight double quotes "..." - copied character for character, at least 4 words long. Use double quotes for nothing else (use single quotes for terms or titles).
- Cite sources as [S1], [S2] right after the claim they support. Only cite sources that exist.
- Plain, clear English. Short paragraphs. No markdown headings, bullets only if truly needed, no tables.
- Questions must sound like a real person in India, in the requested style. Never mention 'the sources' or '[S1]' inside a question.
- If a source has OCR noise, quote only its clean parts."""


# ---------------------------------------------------------------- data loading
def clip(text, n=MAX_SRC_CHARS):
    text = re.sub(r"[ \t]+", " ", text.strip())
    if len(text) <= n:
        return text
    cut = text[:n]
    m = max(cut.rfind(". "), cut.rfind(";\n"), cut.rfind(".\n"))
    return (cut[: m + 1] if m > n * 0.6 else cut) + " [...]"


def noisy(text):
    return text.count("\ufffd") > 3 or len(re.findall(r"[A-Za-z]", text)) < 0.6 * len(text)


class Data:
    def __init__(self, need_cases=True):
        self.acts = defaultdict(list)  # act_title -> ordered sections
        with PROVISIONS.open(encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                if d.get("document_type") != "act" or d.get("kind") != "section":
                    continue
                t = (d.get("text") or "").strip()
                if not d.get("section_no") or not 180 <= len(t) <= 6000 or noisy(t):
                    continue
                self.acts[d["act_title"]].append({
                    "act": d["act_title"], "no": str(d["section_no"]),
                    "heading": (d.get("section_heading") or "").strip(" .") or None, "text": t})
        self.acts = {a: s for a, s in self.acts.items() if len(s) >= 4}
        self.all_secs = [s for v in self.acts.values() for s in v]

        self.codes = defaultdict(list)
        self.by_key = {}
        with STATUTES.open(encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                if d["act_title"] not in NEW_CODES + OLD_CODES:
                    continue
                t = (d.get("text") or "").strip()
                if len(t) < 60:
                    continue
                s = {"act": d["act_title"], "no": str(d["section_number"]),
                     "heading": (d.get("section_heading") or "").strip(" .") or None, "text": t,
                     "corr": d.get("corresponds_to") or []}
                self.codes[d["act_title"]].append(s)
                self.by_key[(d["act_title"], s["no"])] = s
        short = {"ipc": OLD_CODES[0], "crpc": OLD_CODES[1], "iea": OLD_CODES[2]}
        self.pairs = []
        for a in NEW_CODES:
            for s in self.codes[a]:
                for c in s["corr"]:
                    if c.get("direction") != "predecessor" or c.get("relation") not in ("near-identical", "close"):
                        continue
                    old = self.by_key.get((short.get(c.get("act"), ""), str(c.get("section"))))
                    if old:
                        self.pairs.append((old, s, c["relation"]))
        self.cases = self._load_cases() if need_cases else []

    # -- judgments
    def _load_cases(self, n_cases=2600):
        if CASE_CACHE.exists():
            return [json.loads(l) for l in CASE_CACHE.open(encoding="utf-8")]
        rng = random.Random(7)
        meta = []
        for fp in glob.glob(str(CASE_PARTS / "*.cases.jsonl")):
            for line in open(fp, encoding="utf-8"):
                c = json.loads(line)
                w, miss = c.get("words") or 0, c.get("words_missing_percent") or 0
                if 900 <= w <= 40000 and miss < 5 and c.get("title"):
                    c["_paras"] = fp.replace(".cases.jsonl", ".paras.jsonl")
                    meta.append(c)
        recent = [c for c in meta if (c.get("year") or 0) >= 2000]
        older = [c for c in meta if (c.get("year") or 0) < 2000]
        pick = rng.sample(recent, min(len(recent), int(n_cases * 0.85)))
        pick += rng.sample(older, min(len(older), n_cases - len(pick)))
        want = defaultdict(dict)
        for c in pick:
            want[c["_paras"]][c["case_id"]] = c
        out = []
        print(f"reading paragraphs for {len(pick)} cases from {len(want)} files ...", flush=True)
        for fp, cs in want.items():
            paras = defaultdict(list)
            for line in open(fp, encoding="utf-8"):
                p = json.loads(line)
                if p["case_id"] in cs and p.get("court_text", True):
                    paras[p["case_id"]].append(p["text"])
            for cid, ps in paras.items():
                c = cs[cid]
                head = clip("\n".join(ps)[:4000], 3000)
                tail = clip("\n".join(ps[-3:])[-2600:], 1900) if len(ps) > 3 else ""
                if noisy(head):
                    continue
                cite = c.get("neutral_citation") or c.get("report_citation") or c.get("citation") or ""
                out.append({"id": cid, "title": c["title"], "cite": cite, "date": c.get("date") or "",
                            "judges": ", ".join(c.get("judges") or []), "head": head, "tail": tail})
        with CASE_CACHE.open("w", encoding="utf-8") as f:
            for c in out:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        return out

    # -- sampling helpers
    def section(self, rng, criminal_share=0.35):
        if rng.random() < criminal_share:
            act = rng.choice(NEW_CODES) if rng.random() < 0.85 else rng.choice(OLD_CODES)
            pool = [s for s in self.codes[act] if 150 <= len(s["text"]) <= 6000]
            return rng.choice(pool), self.codes[act]
        if rng.random() < 0.5:
            s = rng.choice(self.all_secs)
        else:
            s = rng.choice(self.acts[rng.choice(list(self.acts))])
        return s, self.acts[s["act"]]

    def neighbours(self, rng, sec, siblings, k):
        i = next((j for j, s in enumerate(siblings) if s is sec), None)
        near = [] if i is None else [s for s in siblings[max(0, i - 4): i + 5] if s is not sec]
        rng.shuffle(near)
        out = near[:k]
        while len(out) < k:
            s = rng.choice(self.all_secs)
            if s is not sec and s not in out:
                out.append(s)
        return out


def src_label(s):
    h = f" ({s['heading']})" if s.get("heading") else ""
    return f"{s['act']}, Section {s['no']}{h}"


def sources_block(items):
    """items: list of (label, text). Shrinks texts to fit MAX_ALL_SRC."""
    per = min(MAX_SRC_CHARS, MAX_ALL_SRC // max(1, len(items)))
    return "\n\n".join(f"[S{i}] {lab}:\n{clip(t, per)}" for i, (lab, t) in enumerate(items, 1))


def sec_items(secs):
    return [(src_label(s), s["text"]) for s in secs]


def case_items(c, with_tail=True):
    head = (f"{c['title']} ({c['cite']}), Supreme Court of India, decided {c['date']}"
            + (f", Bench: {c['judges']}" if c["judges"] else ""))
    items = [(head, c["head"])]
    if with_tail and c["tail"]:
        items.append((f"{c['title']} ({c['cite']}) - concluding paragraphs", c["tail"]))
    return items


# ---------------------------------------------------------------- checks
def norm(t):
    t = t.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    t = re.sub(r"[\u2013\u2014\u2012]", "-", t).replace("\ufffd", "")
    return re.sub(r"\s+", " ", t).strip().lower()


def quotes_ok(answer, src_text, need=1):
    qs = [q for q in re.findall(r'"([^"]{12,})"', answer.replace("\u201c", '"').replace("\u201d", '"'))]
    s = norm(src_text)
    bad = [q for q in qs if norm(q).strip(" .,;:") not in s]
    if bad:
        return f"quote not in sources: {bad[0][:80]}"
    if len(qs) < need:
        return "no verbatim quote"
    return None


def cites_ok(answer, n_src, need=True):
    nums = [int(x) for x in re.findall(r"\[S(\d+)\]", answer)]
    if need and not nums:
        return "no [S#] citation"
    if any(x < 1 or x > n_src for x in nums):
        return "citation to missing source"
    return None


def leaks(answer, hidden, shown):
    """True if answer copies 7+ consecutive words of the hidden text that are not in shown sources."""
    a, h, s = norm(answer).split(), norm(hidden), norm(shown)
    for i in range(len(a) - 6):
        g = " ".join(a[i:i + 7])
        if g in h and g not in s:
            return True
    return False


# ---------------------------------------------------------------- task builders
def obj(props, req=None):
    return {"type": "object", "properties": props, "required": req or list(props),
            "additionalProperties": False}


STR = {"type": "string"}
QA = obj({"question": STR, "answer": STR})


def example(task, system, user, assistant, key, meta=None):
    return {"task": task, "key": key, "meta": meta or {}, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user},
        {"role": "assistant", "content": assistant}]}


def t_grounded(rng, D):
    sec, sibs = D.section(rng)
    others = D.neighbours(rng, sec, sibs, rng.choice([1, 2]))
    if rng.random() < 0.5:
        others[-1] = rng.choice(D.all_secs)  # one off-topic distractor
    items = [sec] + others
    rng.shuffle(items)
    n = items.index(sec) + 1
    src = sources_block(sec_items(items))
    style = rng.choice(STYLES)
    prompt = (f"SOURCES:\n{src}\n\nTASK: Write a question in the style of {style}. The question must be "
              f"answerable from [S{n}] (other sources may help or may be irrelevant). Then write the ideal "
              "answer: begin with a direct 1-2 sentence answer, then explain using at least one verbatim "
              "quote with citations. 80-220 words. If the question in that style naturally asks about "
              "something the sources do not cover (e.g. exact procedure or punishment not shown), say "
              "clearly which part the sources do not cover. If asked in Hinglish, answer in simple English.")

    def finish(g):
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}"
        err = quotes_ok(g["answer"], src) or cites_ok(g["answer"], len(items))
        return err, [example("grounded", SYS_ANSWER, user, g["answer"], sec["act"], {"style": style})]
    return prompt, QA, finish


def t_not_in_sources(rng, D):
    sec, sibs = D.section(rng)
    shown = D.neighbours(rng, sec, sibs, rng.choice([2, 3]))
    partial = rng.random() < 0.35
    src = sources_block(sec_items(shown))
    style = rng.choice(STYLES)
    hidden = f"{src_label(sec)}:\n{clip(sec['text'])}"
    if partial:
        task = ("Write a two-part question in the style of {style}: one part answered by the SOURCES, the "
                "other part only answerable from the HIDDEN section. Then write the ideal answer: answer the "
                "first part from the sources with a verbatim quote and citation, then say plainly that the "
                "sources do not cover the second part and what kind of provision would be needed. Do NOT reveal "
                "anything from the HIDDEN section. 70-180 words.")
    else:
        task = ("Write a question in the style of {style} that only the HIDDEN section answers. Then write the "
                "ideal answer: say plainly the sources given do not answer it, briefly say what the sources do "
                "cover (with citations, no need to quote), and say what provision the user should look for "
                "instead, described in general words. Do NOT reveal anything from the HIDDEN section - no "
                "section number, no content. 40-120 words.")
    prompt = (f"SOURCES (the assistant sees these):\n{src}\n\nHIDDEN section (the assistant does NOT see this; "
              f"use it only to write the question):\n{hidden}\n\nTASK: " + task.format(style=style))

    def finish(g):
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}"
        err = cites_ok(g["answer"], len(shown))
        if not err and partial:
            err = quotes_ok(g["answer"], src)
        if not err and leaks(g["answer"], sec["text"], src):
            err = "answer leaks hidden section"
        if not err and re.search(rf"\bsection\s+{re.escape(sec['no'])}\b", g["answer"], re.I) \
                and not re.search(rf"\bsection\s+{re.escape(sec['no'])}\b", src, re.I):
            err = "answer names hidden section number"
        return err, [example("not_in_sources", SYS_ANSWER, user, g["answer"], sec["act"],
                             {"partial": partial, "style": style})]
    return prompt, QA, finish


def t_relevance(rng, D):
    if rng.random() < 0.3 and D.cases:
        a, b = rng.sample(D.cases, 2)
        ia, ib = case_items(a, False)[0], case_items(b, False)[0]
        key = a["id"]
    else:
        sec, sibs = D.section(rng)
        nb = D.neighbours(rng, sec, sibs, 1)[0]
        ia, ib, key = (src_label(sec), sec["text"]), (src_label(nb), nb["text"]), sec["act"]
    style = rng.choice(STYLES)
    pa, pb = sources_block([ia]), sources_block([ib])
    prompt = (f"PASSAGE A:\n{pa}\n\nPASSAGE B:\n{pb}\n\nTASK: Write a question in the style of {style} that "
              "PASSAGE A helps answer but PASSAGE B does not (make it a realistic near-miss: B should look "
              "related at first glance if possible). Then write one sentence explaining why A is relevant, and "
              "one sentence explaining why B is not. Refer to each passage only by what it is about, not as "
              "'Passage A/B' or [S1].")
    schema = obj({"question": STR, "reason_relevant": STR, "reason_not_relevant": STR})

    def finish(g):
        tail = "\n\nIs [S1] relevant to the question?"
        ex = [example("relevance", SYS_RELEVANCE, f"Question: {g['question']}\n\nSource:\n{pa}{tail}",
                      json.dumps({"relevant": True, "reason": g["reason_relevant"]}, ensure_ascii=False), key),
              example("relevance", SYS_RELEVANCE, f"Question: {g['question']}\n\nSource:\n{pb}{tail}",
                      json.dumps({"relevant": False, "reason": g["reason_not_relevant"]}, ensure_ascii=False), key)]
        return None, ex
    return prompt, schema, finish


def t_mapping(rng, D):
    old, new, rel = rng.choice(D.pairs)
    items = [old, new]
    if rng.random() < 0.3:
        items.append(rng.choice(D.codes[new["act"]]))
    rng.shuffle(items)
    word = "nearly identical" if rel == "near-identical" else "closely similar, with changes"
    note = ("Correspondence table, old to new criminal laws",
            f"{src_label(old)} corresponds to {src_label(new)} (marked: {word}). The Bharatiya Nyaya Sanhita, "
            "2023, the Bharatiya Nagarik Suraksha Sanhita, 2023 and the Bharatiya Sakshya Adhiniyam, 2023 "
            "replaced the Indian Penal Code, 1860, the Code of Criminal Procedure, 1973 and the Indian "
            "Evidence Act, 1872 with effect from 1 July 2024.")
    tup = sec_items(items)
    tup.insert(rng.randrange(len(tup) + 1), note)
    items = tup
    src = sources_block(tup)
    style = rng.choice(STYLES[:4] + STYLES[5:6])
    prompt = (f"SOURCES:\n{src}\n\nTASK: Write a question in the style of {style} asking what replaced the old "
              "provision, or how the old and new versions differ, or which applies now. Then write the ideal "
              "answer in English: name the new provision first, citing the correspondence table source for the "
              "replacement, then compare the two texts using a verbatim English quote from each, with citations. "
              "Mention differences ONLY if you can see them in the two texts (e.g. changed punishment, new "
              "words); if they read the same, say so. Do not say anything about which law applies to offences "
              "before 1 July 2024 beyond what the sources say. 90-230 words.")

    def finish(g):
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}"
        err = quotes_ok(g["answer"], src, need=2) or cites_ok(g["answer"], len(items))
        return err, [example("mapping", SYS_ANSWER, user, g["answer"], new["act"] + new["no"], {"relation": rel})]
    return prompt, QA, finish


CASE_Q = ["what the Court decided and why", "what legal issue the case was about",
          "whether this judgment would help in the user's own similar situation (describe it)",
          "what legal principle the case lays down", "what happened to the appeal or petition"]


def t_case(rng, D):
    c = rng.choice(D.cases)
    items = case_items(c)
    src = sources_block(items)
    style = rng.choice(STYLES)
    ask = rng.choice(CASE_Q)
    prompt = (f"SOURCES (one Supreme Court judgment):\n{src}\n\nTASK: Write a question in the style of {style} "
              f"asking {ask}. A layperson may not know the case name - then they describe the topic; a lawyer "
              "may name the case. Then write the ideal answer: name the case and citation exactly as in the "
              "source, answer directly, support it with at least one verbatim quote and citations. If the "
              "user's situation differs from the case, say how. 90-230 words.")

    def finish(g):
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}"
        err = quotes_ok(g["answer"], src) or cites_ok(g["answer"], len(items))
        return err, [example("case", SYS_ANSWER, user, g["answer"], c["id"], {"style": style})]
    return prompt, QA, finish


def t_check(rng, D):
    if rng.random() < 0.3 and D.cases:
        c = rng.choice(D.cases)
        items, key = case_items(c), c["id"]
    else:
        sec, sibs = D.section(rng)
        secs = [sec] + D.neighbours(rng, sec, sibs, rng.choice([0, 1]))
        items, key = sec_items(secs), sec["act"]
    src = sources_block(items)
    n_bad = rng.choices([0, 1, 2], [0.2, 0.5, 0.3])[0]
    prompt = (f"SOURCES:\n{src}\n\nTASK: Write a realistic user question about these sources, then a DRAFT "
              f"answer of 3-5 sentences making 3-5 separate factual claims with [S#] citations. Exactly {n_bad} "
              "of the claims must be subtly wrong (e.g. wrong number, wrong time limit, wrong party, overstated "
              "rule, or a claim the sources simply do not make); the rest must be correct. Then list every "
              "claim with its verdict: 'supported' (give the source id like S1 and an exact verbatim quote as "
              "evidence), 'contradicted' (source id and the exact quote that contradicts it), or 'not_supported' "
              "(source 'none', evidence empty).")
    claim = obj({"claim": STR, "verdict": {"type": "string", "enum": ["supported", "not_supported", "contradicted"]},
                 "source": STR, "evidence": STR})
    schema = obj({"question": STR, "draft": STR, "claims": {"type": "array", "items": claim}})

    def finish(g):
        cl = g["claims"]
        wrong = sum(x["verdict"] != "supported" for x in cl)
        if wrong != n_bad or not 3 <= len(cl) <= 6:
            return f"expected {n_bad} wrong claims, got {wrong}/{len(cl)}", []
        for x in cl:
            if x["verdict"] != "not_supported":
                if not re.fullmatch(r"S\d+", x["source"]) or int(x["source"][1:]) > len(items):
                    return "bad claim source", []
                if not x["evidence"] or norm(x["evidence"]).strip(" .,;:") not in norm(src):
                    return "evidence not verbatim", []
            else:
                x["source"], x["evidence"] = "none", ""
        out = {"claims": cl, "overall": "pass" if wrong == 0 else "fail"}
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}\n\nDraft answer:\n{g['draft']}"
        return None, [example("check", SYS_CHECK, user, json.dumps(out, ensure_ascii=False), key, {"n_bad": n_bad})]
    return prompt, schema, finish


TRIGGERS = ["arrest", "custody", "violence", "deadline"]


def t_risk(rng, D):
    need = rng.random() < 0.6
    trig = rng.sample(TRIGGERS, rng.choice([1, 1, 2])) if need else []
    sec, _ = D.section(rng, criminal_share=0.6 if need else 0.3)
    style = rng.choice(STYLES)
    if need:
        what = (f"The situation MUST clearly involve: {', '.join(trig)} (deadline = a legal time limit that is "
                "running now, e.g. days left to reply, appeal or file). Make it realistic and specific.")
    else:
        what = ("The situation must NOT involve arrest, police custody, violence or threats, or a running legal "
                "deadline - e.g. a general question, planning ahead, curiosity, or a past matter fully closed. "
                "Make it plausibly tempting to over-escalate but actually safe.")
    prompt = (f"TOPIC SEED (for variety only):\n{src_label(sec)}: {clip(sec['text'], 600)}\n\nTASK: Write a user "
              f"message in the style of {style} describing a legal situation loosely related to the topic. {what} "
              "Then give urgency ('immediate' if harm or arrest is happening now or within ~48 hours, 'soon' if "
              "a deadline or risk within weeks, 'none' otherwise), the triggers present (subset of arrest, "
              "custody, violence, deadline), and a one-sentence reason a supervisor would accept.")
    schema = obj({"situation": STR, "urgency": {"type": "string", "enum": ["immediate", "soon", "none"]},
                  "triggers": {"type": "array", "items": {"type": "string", "enum": TRIGGERS}}, "reason": STR})

    def finish(g):
        if not set(trig) <= set(g["triggers"]) or (not need and g["triggers"]) or \
                (need and g["urgency"] == "none") or (not need and g["urgency"] != "none"):
            return "risk label mismatch", []
        out = {"needs_lawyer": need, "urgency": g["urgency"], "triggers": g["triggers"], "reason": g["reason"]}
        return None, [example("risk", SYS_RISK, g["situation"], json.dumps(out, ensure_ascii=False),
                              sec["act"], {"triggers": trig})]
    return prompt, schema, finish


AREAS = ["criminal", "criminal procedure", "evidence", "family", "property", "contract", "consumer",
         "employment and labour", "service and armed forces", "tax", "company", "constitutional",
         "administrative", "cyber", "banking and finance", "environment", "intellectual property",
         "transport", "land and revenue", "other"]


def t_understand(rng, D):
    sec, _ = D.section(rng)
    style = rng.choice(STYLES)
    vague = rng.random() < 0.2
    prompt = (f"TOPIC SEED:\n{src_label(sec)}: {clip(sec['text'], 900)}\n\nTASK: Write a user message in the style "
              f"of {style} whose real legal issue is covered by this provision. "
              + ("Make it genuinely ambiguous: leave out one key fact that changes which rule applies, so one clarifying question is truly needed. " if vague else "")
              + ("Make it specific enough to search without asking anything. " if not vague else "")
              + "Then produce search instructions: the best-fitting area, 1-3 legal issues in plain words (one "
              "per distinct thing the user asks), 3 short keyword search queries (no section numbers, dates or "
              "titles unless the user wrote them), acts_likely (exactly the Act name "
              f"'{sec['act']}', plus another Act only if the user named it), needs_clarification, and the "
              "clarifying question (empty string if none).")
    schema = obj({"question": STR, "area": {"type": "string", "enum": AREAS},
                  "issues": {"type": "array", "items": STR}, "search_queries": {"type": "array", "items": STR},
                  "acts_likely": {"type": "array", "items": STR}, "needs_clarification": {"type": "boolean"},
                  "clarifying_question": STR})

    def finish(g):
        if sec["act"] not in g["acts_likely"] or g["needs_clarification"] != vague:
            return "understand mismatch", []
        out = {k: g[k] for k in ("area", "issues", "search_queries", "acts_likely", "needs_clarification")}
        out["clarifying_question"] = g["clarifying_question"] or None
        return None, [example("understand", SYS_UNDERSTAND, g["question"], json.dumps(out, ensure_ascii=False),
                              sec["act"], {"vague": vague})]
    return prompt, schema, finish


def t_explain(rng, D):
    if rng.random() < 0.3 and D.cases:
        c = rng.choice(D.cases)
        items, key = case_items(c, False), c["id"]
    else:
        sec, _ = D.section(rng)
        items, key = sec_items([sec]), sec["act"]
    src = sources_block(items)
    counter = rng.random() < 0.5
    if counter:
        task = ("Write a user message where the user states a confident position based on this source "
                "(e.g. 'so I will surely win because...'). Then the ideal answer: the strongest points the other "
                "side could raise, grounded in the source with at least one verbatim quote and citations, then "
                "what would strengthen the user's position. 90-200 words.")
    else:
        task = ("Write a user message asking to explain this provision or judgment in very simple words (a "
                "layperson, possibly in Hinglish). Then the ideal answer: a plain explanation a 15-year-old could "
                "follow, at least one short verbatim quote with citation, and optionally one short made-up "
                "example that is clearly labelled 'for example' and only applies the rule exactly as the source "
                "states it (no new facts about the law). 80-170 words.")
    prompt = f"SOURCES:\n{src}\n\nTASK: {task}"

    def finish(g):
        user = f"Sources:\n{src}\n\nQuestion: {g['question']}"
        err = quotes_ok(g["answer"], src) or cites_ok(g["answer"], len(items))
        return err, [example("explain", SYS_ANSWER, user, g["answer"], key, {"counter": counter})]
    return prompt, QA, finish


BUILDERS = {"grounded": t_grounded, "not_in_sources": t_not_in_sources, "relevance": t_relevance,
            "mapping": t_mapping, "case": t_case, "check": t_check, "risk": t_risk,
            "understand": t_understand, "explain": t_explain}

JUDGE_SYSTEM = """You are a strict reviewer of training data for a small Indian legal assistant. You see one training example (system prompt, user message, ideal assistant reply). Grade the assistant reply as a teacher would.
Fail it (pass=false) if ANY of these hold:
- it states a legal fact, number, section, time limit or case detail that the user message's sources do not support (outside knowledge counts as unsupported)
- it misreads the sources or gives a wrong label/verdict
- it ignores part of the question, or answers a different question
- it is padded, preachy, or badly organised for its purpose
- the question is unnatural for a real person in India
Score 1-5 (5 = exemplary, 4 = good, minor nit). List concrete problems (empty if none).
Task-specific rules (read the system prompt to see which task this is):
- Answer tasks: a short made-up example clearly labelled 'for example' that only applies the source's own rule is allowed. Saying what the sources do not cover is good, not a fault.
- Lawyer-review task (needs_lawyer JSON): the reply only classifies; it is NOT supposed to answer the legal question. Judge only whether needs_lawyer, urgency, triggers and reason fit the user's message and the rule in the system prompt.
- Search-instruction task: there are no sources; naming the Act likely to apply is the job and is not outside knowledge. Fail only for invented section numbers, dates or facts, a clearly wrong area, or a needs_clarification value that is clearly wrong."""
JUDGE_SCHEMA = obj({"pass": {"type": "boolean"}, "score": {"type": "integer"},
                    "problems": {"type": "array", "items": STR}})


# ---------------------------------------------------------------- API
def api_key():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
            return v.strip().strip('"').strip("'")
    raise SystemExit("ANTHROPIC_API_KEY is missing from c:/agentic AI/.env")


class Usage:
    def __init__(self):
        self.d = json.loads(USAGE.read_text()) if USAGE.exists() else Counter()
        self.d = Counter(self.d)

    def add(self, u):
        self.d["calls"] += 1
        self.d["in"] += (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
        self.d["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        self.d["out"] += u.output_tokens or 0

    def dollars(self):
        return (self.d["in"] * PRICE_IN + self.d["out"] * PRICE_OUT + self.d["cache_read"] * PRICE_CACHE_READ) / 1e6

    def save(self):
        USAGE.write_text(json.dumps(self.d))


async def call(client, usage, system, user, schema, effort, max_tokens):
    for attempt in range(4):
        try:
            r = await client.beta.messages.create(
                model=MODEL, max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
            usage.add(r.usage)
            if r.stop_reason == "refusal":
                sd = getattr(r, "stop_details", None)
                return None, f"refusal:{getattr(sd, 'category', None)}:{(getattr(sd, 'explanation', '') or '')[:120]}"
            if r.stop_reason == "max_tokens":
                return None, r.stop_reason
            text = next((b.text for b in r.content if b.type == "text"), "")
            return json.loads(text), None
        except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as e:
            await asyncio.sleep(5 * (attempt + 1) + random.random() * 5)
            last = type(e).__name__
        except json.JSONDecodeError:
            return None, "bad json"
    return None, last


def is_test(key):
    return int(hashlib.md5(key.encode()).hexdigest(), 16) % 20 == 0  # ~5% held out, by source document


async def worker(task, idx, D, client, usage, sem, stats):
    rng = random.Random(f"{task}-{idx}")
    prompt, schema, finish = BUILDERS[task](rng, D)
    async with sem:
        g, err = await call(client, usage, GEN_SYSTEM, prompt, schema, "medium", 8000)
        if g is None:
            return task, [], f"gen: {err}"
        try:
            err, exs = finish(g)
        except (KeyError, TypeError, ValueError) as e:
            err, exs = f"shape: {e}", []
        if err:
            return task, [], err
        kept = []
        for ex in exs:
            view = "\n\n".join(f"### {m['role'].upper()}\n{m['content']}" for m in ex["messages"])
            j, jerr = await call(client, usage, JUDGE_SYSTEM, view, JUDGE_SCHEMA, "low", 3000)
            if j is None:
                return task, [], f"judge: {jerr}"
            ex["judge"] = j
            if not (j["pass"] and j["score"] >= 4):
                return task, [], "judge: " + "; ".join(j["problems"])[:200]
            ex["split"] = "test" if is_test(ex["key"]) else "train"
            ex["id"] = f"{task}-{idx}" + (f"-{len(kept)}" if len(exs) > 1 else "")
            kept.append(ex)
        return task, kept, None


def load_kept():
    if not KEPT.exists():
        return []
    return [json.loads(l) for l in KEPT.open(encoding="utf-8")]


async def run(targets, concurrency):
    D = Data(need_cases=True)
    print(f"sections {len(D.all_secs):,} in {len(D.acts)} acts | code sections "
          f"{sum(len(v) for v in D.codes.values()):,} | old->new pairs {len(D.pairs):,} | cases {len(D.cases):,}",
          flush=True)
    client = anthropic.AsyncAnthropic(api_key=api_key(), max_retries=3, timeout=300)
    usage, sem = Usage(), asyncio.Semaphore(concurrency)
    kept = load_kept()
    have = Counter(e["task"] for e in kept)
    rejected = Counter()
    next_idx = Counter()
    for e in kept:
        i = int(e["id"].split("-")[1])
        next_idx[e["task"]] = max(next_idx[e["task"]], i + 1)
    if REJECTED.exists():
        for l in REJECTED.open(encoding="utf-8"):
            r = json.loads(l)
            next_idx[r["task"]] = max(next_idx[r["task"]], r["idx"] + 1)

    per_call = {"relevance": 2}
    pending = set()
    streak = 0
    t0 = time.time()

    def launch(task):
        idx = next_idx[task]
        next_idx[task] += 1
        t = asyncio.create_task(worker(task, idx, D, client, usage, sem, None))
        t.meta = (task, idx)
        pending.add(t)

    def want(task):
        inflight = sum(1 for t in pending if t.meta[0] == task) * per_call.get(task, 1)
        return have[task] + inflight < targets[task]

    def fill():
        """Keep up to 2x concurrency jobs queued, spread round-robin over every unfinished task."""
        progress = True
        while progress and len(pending) < concurrency * 2:
            progress = False
            for task in targets:
                if len(pending) >= concurrency * 2:
                    break
                if want(task) and next_idx[task] < targets[task] * 3 + 10:
                    launch(task)
                    progress = True

    fill()
    with KEPT.open("a", encoding="utf-8") as fk, REJECTED.open("a", encoding="utf-8") as fr:
        while pending:
            finished, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for t in finished:
                pending.discard(t)
                task, idx = t.meta
                try:
                    _, exs, err = t.result()
                except Exception as e:  # keep the run alive
                    exs, err = [], f"crash: {type(e).__name__}: {e}"
                streak = 0 if not err or "refusal:" not in err else streak + 1
                if streak >= 15:
                    raise SystemExit(f"STOPPED: {streak} refusals in a row (last: {err}). "
                                     "Not retrying - check why before running again.")
                if err:
                    rejected[task] += 1
                    fr.write(json.dumps({"task": task, "idx": idx, "why": err}, ensure_ascii=False) + "\n")
                    fr.flush()
                    if err.startswith("gen: AuthenticationError") or "PermissionDenied" in err:
                        raise SystemExit(err)
                for ex in exs:
                    if have[task] < targets[task]:
                        fk.write(json.dumps(ex, ensure_ascii=False) + "\n")
                        have[task] += 1
                fk.flush()
            fill()
            usage.save()
            tot = sum(have.values())
            print(f"\r{time.time() - t0:6.0f}s kept {tot}/{sum(targets.values())} rejected "
                  f"{sum(rejected.values())} | ${usage.dollars():.2f} | in-flight {len(pending)}   ",
                  end="", flush=True)
    print()
    print("kept:", dict(have))
    print("rejected:", dict(rejected))
    print(f"cost so far ${usage.dollars():.2f}  ({usage.d['calls']} calls)")


def build():
    kept = load_kept()
    rng = random.Random(1)
    rng.shuffle(kept)
    for split in ("train", "test"):
        rows = [e for e in kept if e["split"] == split]
        with (OUT / f"distill_{split}.jsonl").open("w", encoding="utf-8") as f:
            for e in rows:
                f.write(json.dumps({"task": e["task"], "messages": e["messages"]}, ensure_ascii=False) + "\n")
        print(split, len(rows), dict(Counter(e["task"] for e in rows)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--build", action="store_true")
    p.add_argument("--concurrency", type=int, default=24)
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not a.build:
        targets = {k: 3 for k in TARGETS} if a.pilot else TARGETS
        if a.pilot:
            targets["relevance"] = 4
        asyncio.run(run(targets, a.concurrency))
    build()


if __name__ == "__main__":
    main()
