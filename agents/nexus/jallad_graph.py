"""Indian legal RAG chatbot: Jallad (Supervisor) in the middle.

Every agent takes work from Jallad and returns it to Jallad.

REAL  : the two researchers (researchers.py), Jallad's understanding and check of the laws
          (jallad_brain.py), Legal Analysis and Citation Checker (analysis.py), Opposing Counsel
          (opposing.py) and Compliance (compliance.py), when build_graph() is given them.
          Answer Writer (answer_writer.py) and lawyer-approved saved answers (saved_answers.py).
STAND-IN: explainer (only lays out the checked points) and Jallad's final check.
          The `sim` key fakes outcomes to test routes.

Route tests (no models needed):
    "C:/RAG System/.venv/Scripts/python.exe" jallad_graph.py
"""
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

MAX_SEND_BACKS = 2       # per question; after that, unresolved work goes to the lawyer
MAX_REPAIRS = 2          # per question: rounds in which Insight mends single rejected points (not a redraft)
KEPT_IN_REPAIR = ("draft", "opposing", "verification")   # the other points keep the verdicts they have
WEB_NEEDS_LAWYER = True  # not yet decided by the project owner
NO_ANSWER_YET = "No answer written yet: the agents after research are still stand-ins."

RESEARCHERS = ["legal_researcher", "case_researcher"]
# the usual order after research: (state key still empty -> agent that fills it)
STEPS = [("draft", "legal_analysis"), ("opposing_done", "opposing_counsel"),
         ("citations_done", "citation_checker"), ("risk", "compliance"),
         ("plain_answer", "explainer"), ("written", "answer_writer")]
DOWNSTREAM = ["draft", "opposing", "opposing_done", "citations_done", "verification", "risk",
              "risk_reasons", "helplines",
              "plain_answer", "written", "final_ok", "lawyer"]
WORKERS = RESEARCHERS + [agent for _, agent in STEPS] + ["human_review", "ask_user"]


class State(TypedDict, total=False):
    query: str
    history: list          # earlier answers in this chat
    case_file: dict        # facts, missing facts, question in English, place, date
    past: list             # earlier questions in this chat, for follow-ups
    legal_result: dict     # separate keys, so the two researchers can write in parallel
    case_result: dict
    warnings: list
    draft: dict            # Legal Analysis: claims, what is not answered, the sources used
    verification: dict     # Citation Checker: passed and rejected claims
    feedback: list         # why claims were rejected, given back to Legal Analysis
    opposing: dict         # Opposing Counsel: objections and what was left out
    opposing_done: bool
    citations_done: bool
    risk: str
    risk_reasons: list     # Compliance: why a lawyer must see it
    helplines: list
    written: dict          # Answer Writer: the structured answer the person will read
    saved: dict            # a lawyer-approved answer found for this same question
    plain_answer: str
    final_ok: bool
    lawyer: dict
    problem: dict          # {"send_to": node, "why": text}, reported to Jallad
    repair: list           # points for Insight to mend: [{"id", "stage", "problem"}]
    repairs: int
    send_backs: int
    escalate: bool
    unresolved: list
    runs: dict             # how often each reviewer ran (used by the stand-ins)
    final: str
    sim: dict
    claude_tried: bool     # the optional Claude writer ran (or failed) for this research round
    writer_warnings: list  # why the Claude writer could not be used (shown with the local answer)


# ---------- Researcher subgraph: library search -> grade -> web only if nothing ----------
class BranchState(TypedDict, total=False):
    case_file: dict
    sim: dict
    hits: list
    errors: list
    notes: list
    legal_result: dict
    case_result: dict


class LegalOutput(TypedDict):
    legal_result: dict


class CaseOutput(TypedDict):
    case_result: dict


def stand_in_search(branch: str, origin: str):
    def search(s):
        outcome = s.get("sim", {}).get(f"{branch}_{origin}", "hit" if origin == "pdf" else "miss")
        if outcome == "error":
            return {"hits": [], "errors": s.get("errors", []) + [origin]}
        return {"hits": [{"origin": origin}] if outcome == "hit" else []}
    return search


def build_researcher(branch: str, output_schema, search=None, grade=None, web=None):
    """`search`, `grade` and `web` are the real functions; without them the stand-ins are used."""
    def package(s):
        hits = s.get("hits", [])
        status = "found" if hits else "failed" if s.get("errors") else "nothing_found"
        return {f"{branch}_result": {"status": status, "hits": hits, "notes": s.get("notes", [])}}

    g = StateGraph(BranchState, output_schema=output_schema)
    g.add_node("pdf_search", search or stand_in_search(branch, "pdf"))
    g.add_node("grade", grade or (lambda s: {}))
    g.add_node("web_search", web or stand_in_search(branch, "web"))
    g.add_node("package", package)
    g.add_edge(START, "pdf_search")
    g.add_edge("pdf_search", "grade")
    g.add_conditional_edges("grade", lambda s: "package" if s.get("hits") else "web_search",
                            ["package", "web_search"])
    g.add_edge("web_search", "package")
    g.add_edge("package", END)
    return g.compile()


# ---------- Jallad ----------
def research_warnings(s):
    warnings = []
    warnings += (s.get("case_file") or {}).get("warnings", [])
    for key, label in (("legal_result", "Acts and rules"), ("case_result", "Court judgments")):
        result = s[key]
        if not result["hits"]:
            why = {"failed": "could not be searched",
                   "none_applies": "found, but none applies to this question"}.get(result["status"], "returned nothing")
            warnings.append(f"PARTIAL ANSWER: {label} {why}.")
        warnings += [note for note in result.get("notes", []) if note not in warnings]
    if any(h["origin"] == "web" for k in ("legal_result", "case_result") for h in s[k]["hits"]):
        warnings.append("Some sources come from the web, not from the PDF library.")
    warnings += [w for w in (s.get("writer_warnings") or []) if w not in warnings]
    return warnings


def make_jallad(understand, validate, lookup, use_claude=False):
    def jallad(s) -> Command[Literal["ask_user", "legal_researcher", "case_researcher",
                                     "legal_analysis", "opposing_counsel", "citation_checker",
                                     "compliance", "explainer", "answer_writer", "saved_answer", "human_review",
                                     "cannot_answer", "deliver", "claude_writer"]]:
        # 1. understand the question; ask for missing facts
        case_file = s.get("case_file") or {"facts": [s["query"]],
                                           "missing": s.get("sim", {}).get("missing", [])}
        if not case_file["missing"] and "question" not in case_file:
            case_file = {**case_file, **understand(case_file, s.get("past") or [])}
        update = {"case_file": case_file}
        if case_file["missing"]:
            return Command(goto="ask_user", update=update)

        # 2. has a lawyer already approved an answer to this same question?
        if not s.get("legal_result") and not s.get("case_result"):
            saved = lookup(case_file)
            if saved:
                return Command(goto="saved_answer", update={**update, "saved": saved})

        # 3. assign both researchers at once
        if not s.get("legal_result") or not s.get("case_result"):
            return Command(goto=RESEARCHERS, update=update)

        # 3. check what came back from research
        legal = s["legal_result"]
        if not legal.get("checked"):                   # once per research round
            legal = {**validate(case_file, legal), "checked": True}
            update["legal_result"] = legal
        update["warnings"] = research_warnings({**s, **update})
        if not legal["hits"] and not s["case_result"]["hits"]:
            if not s.get("risk"):
                return Command(goto="compliance", update=update)
            if s["risk"] == "high" and not s.get("lawyer"):
                update["plain_answer"] = "I could not find anything reliable on this."
                return Command(goto="human_review", update=update)
            return Command(goto="deliver" if s.get("lawyer") else "cannot_answer", update=update)

        # 3b. optional Claude writer (LEXCREW_WRITER=claude): once per research round; on failure the local
        # agents below take over as usual
        if use_claude and not s.get("claude_tried"):
            return Command(goto="claude_writer", update=update)

        # 4. supervise: final check of the simple answer, then act on any reported problem
        problem = s.get("problem")
        if not problem and s.get("plain_answer") and not s.get("final_ok"):
            runs = s.get("runs", {})
            n = runs.get("final", 0) + 1
            update["runs"] = {**runs, "final": n}
            update["final_ok"] = True
            if n <= s.get("sim", {}).get("final_fail", 0):
                problem = {"send_to": "explainer", "why": "simple version lost a condition"}

        if problem and problem.get("repair"):          # mend single points; everything else stands
            update.update({key: None for key in DOWNSTREAM if key not in KEPT_IN_REPAIR})
            update.update(problem=None, repair=problem["repair"], repairs=s.get("repairs", 0) + 1)
            return Command(goto="legal_analysis", update=update)

        if problem:
            update["problem"] = None
            used = s.get("send_backs", 0)
            if used < MAX_SEND_BACKS:
                target = problem["send_to"]
                update["send_backs"] = used + 1
                if target == "ask_user":
                    update["case_file"] = {**case_file, "missing": [problem["why"]]}
                else:  # everything built on the old work is now stale
                    start = DOWNSTREAM.index("plain_answer") if target == "explainer" else 0
                    update.update({key: None for key in DOWNSTREAM[start:]})
                return Command(goto=target, update=update)
            update["escalate"] = True
            update["unresolved"] = s.get("unresolved", []) + [problem["why"]]

        # 5. otherwise assign the next step
        view = {**s, **update}
        for key, agent in STEPS:
            if not view.get(key):
                return Command(goto=agent, update=update)
        if (view["risk"] == "high" or view.get("escalate")) and not view.get("lawyer"):
            return Command(goto="human_review", update=update)
        return Command(goto="deliver", update=update)
    return jallad


# ---------- Other agents (STAND-INS) ----------
def new_turn(s):  # chat memory: keep past answers, clear the previous question's work
    history = s.get("history", []) + ([s["final"]] if s.get("final") else [])
    before = s.get("case_file") or {}
    past = s.get("past") or []
    if "question" in before:
        keep = ("question", "place", "date", "date_words", "own", "criminal")
        past = past + [{k: before[k] for k in keep if k in before}]
    cleared = {k: None for k in ["case_file", "legal_result", "case_result",
                                 "problem", "final", "feedback", "saved", "claude_tried", "writer_warnings"]
               + DOWNSTREAM}
    return {**cleared, "history": history, "past": past, "warnings": [], "send_backs": 0, "repairs": 0,
            "repair": None,
            "escalate": False, "unresolved": [], "runs": {}}


def review(s, name, sim_key, send_to, why):
    """Stand-in: reports a problem on its first sim[sim_key] runs."""
    runs = s.get("runs", {})
    n = runs.get(name, 0) + 1
    problem = {"send_to": send_to, "why": why} if n <= s.get("sim", {}).get(sim_key, 0) else None
    return {"runs": {**runs, name: n}, "problem": problem}


def legal_analysis(s):
    return {"draft": "draft",
            **review(s, "analysis", "needs_fact", "ask_user", "date of payment")}


def opposing_counsel(s):
    return {"opposing_done": True,
            **review(s, "opposing", "objections", "legal_analysis", "missed exception")}


def citation_checker(s):
    target = s.get("sim", {}).get("citation_send_to", "legal_analysis")
    return {"citations_done": True,
            **review(s, "citation", "bad_citation", target, "citation does not match source")}


def compliance(s):
    web = any(h["origin"] == "web" for k in ("legal_result", "case_result") for h in s[k]["hits"])
    high = s.get("escalate") or (web and WEB_NEEDS_LAWYER) or s.get("sim", {}).get("high_risk")
    return {"risk": "high" if high else "low"}


def explainer(s):
    return {"plain_answer": NO_ANSWER_YET}


def ask_user(s):  # chat pauses until the user replies
    case_file = s["case_file"]
    lines = [case_file.get("urgent", ""),
             f"I understood: {case_file['understood']}" if case_file.get("understood") else "",
             "Please tell me: " + " ".join(case_file["missing"])]
    reply = interrupt({"question": "\n".join(line for line in lines if line)})
    facts = s["case_file"]["facts"] + [reply]
    stale = {k: None for k in ["legal_result", "case_result", "repair", "claude_tried", "writer_warnings"]
             + DOWNSTREAM}
    return {**stale, "case_file": {"facts": facts, "missing": [], "asked": True}}  # research again


def answer_writer(s):  # stand-in
    return {"written": {"stand_in": True}}


def saved_answer(s):  # approved before: no research, no model rewriting, no second review
    saved, case_file = s["saved"], s.get("case_file") or {}
    body = (saved.get("written") or {}).get("text") or saved.get("answer") or ""
    note = [f"Note from the lawyer: {saved['note']}"] if saved.get("note") else []
    lines = [f"Approved by a lawyer on {saved['approved'][:10]}.", body, *note]
    urgent = [case_file["urgent"]] if case_file.get("urgent") else []
    return {"final": "\n".join(lines + urgent), "warnings": saved.get("warnings") or [],
            "helplines": list(dict.fromkeys(urgent + (saved.get("helplines") or [])))}


def human_review(s):  # pauses until a lawyer decides
    case_file = s.get("case_file") or {}
    return {"lawyer": interrupt({"answer": s["plain_answer"], "warnings": s["warnings"],
                                 "written": s.get("written"),
                                 "case": {k: case_file.get(k) for k in
                                          ("facts", "understood", "place", "date", "follow_up")},
                                 "unresolved": s.get("unresolved", []),
                                 "reasons": s.get("risk_reasons") or ["high risk"],
                                 "helplines": s.get("helplines") or []})}


def cannot_answer(s):
    return {"final": "\n".join(s["warnings"] + ["I cannot answer this reliably."] + (s.get("helplines") or []))}


def deliver(s):  # code, not a model, attaches the warnings
    if s.get("lawyer") and not s["lawyer"]["approved"]:
        return {"final": "The reviewing lawyer did not approve this answer."}
    written = s.get("written") or {}
    body = written.get("text") or s["plain_answer"]
    return {"final": "\n".join(([] if written.get("text") else s["warnings"]) + [body] + (s.get("helplines") or []))}


def real_analysis(analyse, repair=None):
    def legal_analysis(s):
        if repair and s.get("repair") and s.get("draft"):     # mend the named points only
            return {"draft": repair(s), "problem": None, "repair": None}
        return {"draft": analyse(s), "problem": None, "repair": None}
    return legal_analysis


def real_opposing(attack):
    def opposing_counsel(s):
        result = attack(s)
        claims, problem, feedback = s["draft"]["claims"], None, None
        by_id = result.get("objections_by_id") or {}
        why = (lambda c: by_id.get(c["id"])) if by_id and all(c.get("id") for c in claims) else \
              (lambda c: result["objections"].get(c["point"]))           # older drafts without claim ids
        if claims and all(why(c) for c in claims):                         # nothing left standing
            feedback = [f"- source {c['source']}: {why(c)}; use a different source" for c in claims]
            problem = {"send_to": "legal_analysis", "why": "Opposing Counsel objected to every point"}
        return {"opposing_done": True, "opposing": result, "problem": problem, "feedback": feedback}
    return opposing_counsel


def points_to_mend(s, result):
    """Points that failed a check and can go back to Insight one by one: what Counterpoint objected to and what
    CiteProof rejected. Points whose check could not RUN are not here (nothing is known to be wrong with them)."""
    current = {c.get("id") for c in s["draft"]["claims"]}
    mend = {r["id"]: {"id": r["id"], "stage": "CiteProof", "problem": r["why"]}
            for r in result["rejected"] if r.get("id") and r["id"] in current}
    for claim_id, why in ((s.get("opposing") or {}).get("objections_by_id") or {}).items():
        if claim_id in current and claim_id not in mend:
            mend[claim_id] = {"id": claim_id, "stage": "Counterpoint", "problem": why}
    return list(mend.values())


def real_citation_check(check, can_repair=False):
    def citation_checker(s):
        result = check(s)
        problem, feedback = None, None
        mend = points_to_mend(s, result) if can_repair and s.get("repairs", 0) < MAX_REPAIRS else []
        if mend:                        # partial failure: those points go back, the sound ones stay
            problem = {"send_to": "legal_analysis", "why": f"{len(mend)} point(s) need mending", "repair": mend}
            return {"citations_done": True, "verification": result, "problem": problem, "feedback": None}
        if s["draft"]["claims"] and not result["passed"] and not result.get("words_only") \
                and result["rejected"]:         # nothing usable; checks that could not RUN are no reason to redraft
            feedback = [f"- {r['point']} ({r['why']})" for r in result["rejected"]]
            problem = {"send_to": "legal_analysis", "why": "no point passed the citation check"}
        return {"citations_done": True, "verification": result, "problem": problem, "feedback": feedback}
    return citation_checker


def real_compliance(assess):
    def compliance(s):
        return assess(s)
    return compliance


def real_answer_writer(rewrite, as_text):
    def answer_writer(s):
        if not s.get("verification"):           # nothing was drafted
            return {"written": {"none": True}}
        written = rewrite(s)
        if s.get("writer_warnings"):            # the Claude writer was asked for but could not be used
            written = {**written, "important": list(written.get("important") or []) + list(s["writer_warnings"])}
        return {"written": {**written, "text": as_text(written)}}
    return answer_writer


CLAUDE_FELL_BACK = "The Claude answer-writer could not be used ({why}), so the local agents wrote this answer."


def real_claude_writer(write, as_text=None):
    """Claude writes the answer from the retrieved sources (claude_writer.write_with_claude). On success the local
    draft/objection/citation steps are marked done, so Jallad goes on to RiskShield and delivery. On ANY failure
    nothing is marked done: the local agents run as before, with a warning."""
    def claude_writer(s):
        try:
            written = write(s)
            if not isinstance(written, dict) or "short" not in written:
                raise ValueError("no written answer")
        except Exception as error:      # never the error's own text: it is ours, or only its kind
            why = str(error) if type(error).__name__ == "ClaudeWriterError" else type(error).__name__
            return {"claude_tried": True, "writer_warnings": [CLAUDE_FELL_BACK.format(why=why[:120])]}
        text = as_text(written) if as_text else written.get("short", "")
        return {"claude_tried": True, "written": {**written, "text": text},
                "draft": {"status": "claude_writer", "claims": []}, "opposing_done": True, "citations_done": True,
                "plain_answer": text}
    return claude_writer


def real_writer(write):
    def explainer(s):
        return {"plain_answer": write(s)}
    return explainer


def build_graph(legal=None, case=None, understand=None, validate=None, analyse=None, check=None, write=None,
                attack=None, assess=None, rewrite=None, as_text=None, lookup=None, repair=None,
                checkpointer=None, claude_write=None):
    """legal / case: dicts with 'search', 'grade', 'web'.
    understand(case_file, past) -> additions to the case file; validate(case_file, legal_result) -> result.
    claude_write(state) -> written answer: the optional Claude writer; None (the default) = never used."""
    g = StateGraph(State)
    g.add_node("jallad", make_jallad(
        understand or (lambda case_file, past: {"question": " ".join(case_file["facts"])}),
        validate or (lambda case_file, result: result),
        lookup or (lambda case_file: None), use_claude=claude_write is not None))
    # always present (Jallad's routes name it), but Jallad sends work to it only when claude_write is given
    g.add_node("claude_writer", real_claude_writer(claude_write, as_text) if claude_write is not None
               else (lambda s: {"claude_tried": True}))
    g.add_edge("claude_writer", "jallad")
    g.add_node("legal_researcher", build_researcher("legal", LegalOutput, **(legal or {})))
    g.add_node("case_researcher", build_researcher("case", CaseOutput, **(case or {})))
    for fn in (new_turn, real_analysis(analyse, repair) if analyse else legal_analysis,
               real_opposing(attack) if attack else opposing_counsel,
               real_citation_check(check, can_repair=bool(repair)) if check else citation_checker,
               real_compliance(assess) if assess else compliance,
               real_writer(write) if write else explainer,
               real_answer_writer(rewrite, as_text) if rewrite else answer_writer,
               saved_answer, ask_user, human_review, cannot_answer, deliver):
        g.add_node(fn.__name__, fn)

    g.add_edge(START, "new_turn")
    g.add_edge("new_turn", "jallad")
    for worker in WORKERS:
        g.add_edge(worker, "jallad")  # everyone reports back to Jallad
    g.add_edge("cannot_answer", END)
    g.add_edge("deliver", END)
    g.add_edge("saved_answer", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())   # jallad.build() passes a saver kept on disk


# ---------- Route tests ----------
def run(app, name, sim, thread=None, approve=True):
    config = {"configurable": {"thread_id": thread or name}, "recursion_limit": 80}
    path, pauses = [], []
    payload = {"query": "q", "sim": sim}
    while True:
        for update in app.stream(payload, config, stream_mode="updates"):
            path.extend(k for k in update if k != "__interrupt__")
        snapshot = app.get_state(config)
        if not snapshot.next:
            break
        asked = snapshot.tasks[0].interrupts[0].value
        pauses.append("user" if "question" in asked else "lawyer")
        payload = Command(resume="12 March 2024" if "question" in asked else {"approved": approve})
    s = snapshot.values
    print(f"{name:26} send_backs={s['send_backs']} pauses={pauses}")
    return path, pauses, s


def route_tests():
    app = build_graph()
    edges = app.get_graph().edges
    for worker in WORKERS:  # the hub rule: a worker can only return to Jallad
        assert {e.target for e in edges if e.source == worker} == {"jallad"}, worker

    path, pauses, s = run(app, "normal", {})
    assert not pauses and not s["warnings"]
    assert [n for n in path if n not in ("jallad", "new_turn")] == [
        *path[2:4], *[agent for _, agent in STEPS], "deliver"]
    assert set(path[2:4]) == set(RESEARCHERS)

    path, pauses, s = run(app, "facts_missing", {"missing": ["state"]})
    assert pauses == ["user"] and path.index("ask_user") < path.index("legal_researcher")

    path, pauses, s = run(app, "asks_user_midway", {"needs_fact": 1})
    assert pauses == ["user"] and path.count("legal_researcher") == 2

    path, pauses, s = run(app, "case_empty", {"case_pdf": "miss"})
    assert "returned nothing" in s["final"] and "legal_analysis" in path

    path, pauses, s = run(app, "case_search_failed", {"case_pdf": "error", "case_web": "error"})
    assert "could not be searched" in s["final"]

    path, pauses, s = run(app, "nothing_anywhere", {"legal_pdf": "miss", "case_pdf": "miss"})
    assert "legal_analysis" not in path and "cannot answer" in s["final"]

    path, pauses, s = run(app, "web_source_used", {"legal_pdf": "miss", "legal_web": "hit"})
    assert pauses == ["lawyer"] and "web" in s["final"]

    path, pauses, s = run(app, "opposing_objects_once", {"objections": 1})
    assert not pauses and path.count("legal_analysis") == 2

    path, pauses, s = run(app, "citation_needs_research",
                          {"bad_citation": 1, "citation_send_to": "legal_researcher"})
    assert path.count("legal_researcher") == 2 and path.count("case_researcher") == 1
    assert path.count("legal_analysis") == 2

    path, pauses, s = run(app, "objection_never_settled", {"objections": 99})
    assert path.count("legal_analysis") == 1 + MAX_SEND_BACKS and pauses == ["lawyer"]
    assert "citation_checker" in path and s["unresolved"]

    path, pauses, s = run(app, "final_check_fails_once", {"final_fail": 1})
    assert path.count("explainer") == 2 and path.count("legal_analysis") == 1 and not pauses

    path, pauses, s = run(app, "lawyer_rejects", {"high_risk": True}, approve=False)
    assert "did not approve" in s["final"]

    run(app, "chat_turn_1", {"case_pdf": "miss"}, thread="chat")
    path, pauses, s = run(app, "chat_turn_2", {}, thread="chat")
    assert len(s["history"]) == 1 and not s["warnings"] and "legal_researcher" in path

    print("\nAll routes behaved as expected.")


if __name__ == "__main__":
    route_tests()
