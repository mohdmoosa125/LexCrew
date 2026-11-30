"""A short log of who told whom what, so the 3D page can show real runs.

Kept in memory only. It holds the question people typed and short progress lines, never the
draft or final answer, and never API keys.
"""
import threading
from collections import deque

import llm

EVENTS = deque(maxlen=500)
_lock = threading.Lock()
_seq = 0

# who is in the room: id -> (name, what they do, which .env settings they use)
AGENTS = {
    "user": ("Person", "asks the question", None),
    "jallad": ("Nexus", "supervisor: understands, assigns, checks", "JALLAD"),
    "legal_researcher": ("LexScan", "searches the Acts", None),
    "case_researcher": ("CaseTrace", "searches the judgments", None),
    "legal_analysis": ("Insight", "writes the points", "ANALYSIS"),
    "opposing_counsel": ("Counterpoint", "attacks the points", "OPPOSING"),
    "citation_checker": ("CiteProof", "checks every quote", "CITATION"),
    "compliance": ("RiskShield", "decides the risk", "COMPLIANCE"),
    "explainer": ("Outline", "lays out the checked points", None),
    "answer_writer": ("Scribe", "writes it in plain words", "WRITER"),
    "lawyer": ("Lawyer Review", "approves or rejects", None),
}

# what Jallad says when handing over work
TASKS = {
    "legal_researcher": "Search the Acts for this question.",
    "case_researcher": "Find court judgments on this question.",
    "legal_analysis": "Write the points, each with an exact quote.",
    "opposing_counsel": "Attack these points. What does not fit?",
    "citation_checker": "Check every quote against its source.",
    "compliance": "How risky is this answer?",
    "explainer": "Lay out the points that survived.",
    "answer_writer": "Write the answer in plain words.",
    "human_review": "Please review this before the person sees it.",
}


def record(sender, receiver, kind, text):
    """kind: question | task | result | say | answer"""
    global _seq
    with _lock:
        _seq += 1
        EVENTS.append({"seq": _seq, "from": sender, "to": receiver, "kind": kind, "text": text[:300]})


def since(after):
    with _lock:
        return {"last": _seq, "events": [e for e in EVENTS if e["seq"] > after]}


def roster():
    out = []
    for agent, (name, role, setting) in AGENTS.items():
        if setting:
            s = llm.settings(setting)
            engine = f"{s['model']}" + ("" if llm.is_local(setting) else " (outside this computer)")
        elif agent.endswith("researcher"):
            outside = agent == "case_researcher" and not llm.is_local("CASE")
            engine = "local search, outside translation" if outside else "local search models"
        else:
            engine = "human" if agent in ("user", "lawyer") else "plain code"
        out.append({"id": agent, "name": name, "role": role, "engine": engine})
    return out
