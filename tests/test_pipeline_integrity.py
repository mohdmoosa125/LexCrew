"""Evidence preservation, claim-level verification and repair, passage roles, question coverage.
No Ollama, no library: the model is faked.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests -q -p no:cacheprovider
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import analysis            # noqa: E402
import answer_writer       # noqa: E402
import jallad_brain        # noqa: E402
import jallad_graph        # noqa: E402
import opposing            # noqa: E402
import step3_judgment_search as step3   # noqa: E402
from langgraph.types import Command     # noqa: E402


def law(n, chars=300, score=0.5):
    return {"origin": "pdf", "act": f"Act {n}", "section": str(n), "heading": f"Heading {n}", "page": n, "file": f"a{n}.pdf",
            "score": score, "exact_reference": False, "named_act": False, "cut": False,
            "text": (f"Section {n} says that every person shall do thing {n} within thirty days. " * 200)[:chars]}


def case(n, text=None, argument=False):
    return {"origin": "pdf", "title": f"A{n} v. B{n}", "citation": f"2020 INSC {n}", "date": "2020-01-01", "paragraph": n,
            "page_start": n, "source_file": f"c{n}.pdf", "paragraph_reliable": True, "segments": [], "score": 0.6,
            "quoted_share": 0, "cited_by": 0, "looks_like_argument": argument,
            "text": text or f"We hold that rule {n} applies to every tenant who has paid rent for twelve months."}


def state_with(laws, cases):
    return {"case_file": {"question": "q", "understood": "q"},
            "legal_result": {"hits": laws}, "case_result": {"hits": cases}}


# ------------------------------------------------------------------ Issue 1: evidence survives

def test_every_retrieved_source_reaches_insight():
    state = state_with([law(n) for n in range(1, 7)], [case(n) for n in range(1, 6)])
    evidence = analysis.evidence_of(state)
    assert [k for k in evidence if k[0] == "L"] == ["L1", "L2", "L3", "L4", "L5", "L6"]
    assert [k for k in evidence if k[0] == "C"] == ["C1", "C2", "C3", "C4", "C5"]
    assert not analysis.sources_left_out(state)


def test_evidence_record_is_structured_and_traceable():
    e = analysis.evidence_of(state_with([law(1)], [case(2)]))
    for label, kind in (("L1", "law"), ("C1", "case")):
        for field in ("id", "kind", "name", "page", "text", "score", "origin", "authority", "file"):
            assert field in e[label], (label, field)
        assert e[label]["id"] == label and e[label]["kind"] == kind
    assert e["C1"]["paragraph"] == 2 and e["C1"]["authority"]["court"]


def test_long_sources_share_the_budget_and_are_marked_shortened():
    state = state_with([law(n, chars=9000) for n in range(1, 7)], [])
    evidence = analysis.evidence_of(state)
    assert len(evidence) == 6                                   # none dropped
    assert sum(len(e["text"]) for e in evidence.values()) <= analysis.LAW_BUDGET
    assert all(e["shortened"] for e in evidence.values())
    short = analysis.evidence_of(state_with([law(1, 200), law(2, 9000)], []))
    assert len(short["L1"]["text"]) == 200 and not short["L1"]["shortened"]     # a short source is never cut


def test_a_source_left_out_is_recorded_with_its_reason(monkeypatch):
    state = state_with([law(1)], [case(1), case(2, argument=True)])
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: {"claims": [], "not_answered": ""})
    draft = analysis.analyse(state)
    assert len(draft["left_out"]) == 1 and "argument" in draft["left_out"][0]["why"]
    assert len(draft["evidence"]) + len(draft["left_out"]) == 3


def test_claim_keeps_its_source_through_every_agent(monkeypatch):
    """Insight -> Counterpoint -> CiteProof -> view -> Scribe: the final citation is the retrieved source."""
    state = state_with([law(1)], [])
    quote = "every person shall do thing 1 within thirty days"
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: {"claims": [{"source": "L1", "quote": quote,
                        "point": "Every person must do thing 1 within thirty days."}], "not_answered": ""})
    state["draft"] = analysis.analyse(state)
    monkeypatch.setattr(opposing, "ask_model", lambda *a, **k: {"verdicts": [{"number": 1, "limit": "none", "label": "answers"}]})
    state["opposing"] = opposing.attack(state)
    monkeypatch.setattr(analysis, "check_claim", lambda c, ev, q="": ({**c, "source": "L1", "voice": ""}, ""))
    state["verification"] = analysis.check(state)
    point = analysis.view(state)["points"][0]
    assert point["source"] == "Act 1, section 1" and point["page"] == 1 and quote in point["quote"]
    monkeypatch.setattr(answer_writer, "ask_model", lambda *a, **k: None)
    monkeypatch.setattr(answer_writer, "answers_question", lambda q, t: True)
    written = answer_writer.rewrite({**state, "warnings": []})
    assert written["citations"][0]["name"].startswith("Act 1") and quote in written["citations"][0]["quotes"][0]


# ------------------------------------------------------------------ Issue 3: five verdicts

def reply(verdict, misleading=False, missing=""):
    return {"verdict": verdict, "missing": missing, "misleading_without_it": misleading, "reason": "r"}


@pytest.mark.parametrize("answer,passes,status", [
    (reply("supported"), True, "SUPPORTED"),
    (reply("partially_supported", False, "the reasons the court gave"), True, "SUPPORTED"),
    (reply("partially_supported", True, "only after fifteen days' notice"), False, "PARTIALLY_SUPPORTED"),
    (reply("unsupported"), False, "UNSUPPORTED"),
    (reply("contradicted"), False, "CONTRADICTED"),
    (reply("insufficient_evidence"), False, "INSUFFICIENT_EVIDENCE"),
])
def test_support_verdicts(answer, passes, status):
    ok, why, got = analysis.support_verdict(answer)
    assert ok == passes and got == status
    if not passes:
        assert analysis.status_of(why) == status


def test_missing_condition_is_named_so_it_can_be_repaired():
    ok, why, _ = analysis.support_verdict(reply("partially_supported", True, "only after fifteen days' notice"))
    assert not ok and "fifteen days" in why


def test_rejected_claims_carry_a_status(monkeypatch):
    src = analysis.evidence_of(state_with([law(1)], []))
    claims = [{"id": "P1", "source": "L1", "quote": "every person shall do thing 1 within thirty days", "point": "x y z."},
              {"id": "P2", "source": "L9", "quote": "every person shall do thing 1 within thirty days", "point": "x."}]
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: reply("contradicted"))
    out = analysis.check({"draft": {"claims": claims, "evidence": src}, "case_file": {"question": ""}})
    assert {r["id"]: r["status"] for r in out["rejected"]} == {"P1": "CONTRADICTED", "P2": "INCORRECT_CITATION"}


# ------------------------------------------------------------------ Issues 2 and 3: claim-level repair

def draft_of(points):
    src = analysis.evidence_of(state_with([law(1), law(2)], []))
    return {"claims": [{"id": f"P{n}", "source": "L1", "quote": "every person shall do thing 1 within thirty days",
                        "point": p} for n, p in enumerate(points, 1)], "evidence": src, "status": "ok", "history": []}


def test_repair_changes_only_the_named_points_and_keeps_an_audit_trail(monkeypatch):
    draft = draft_of(["Good point.", "Bad point.", "Hopeless point."])
    fixes = {"repairs": [{"id": "P2", "action": "repair", "source": "L2",
                          "quote": "every person shall do thing 2 within thirty days", "point": "Mended point."},
                         {"id": "P3", "action": "remove", "source": "", "quote": "", "point": ""}]}
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: fixes)
    state = {"draft": draft, "case_file": {"question": "q"},
             "repair": [{"id": "P2", "stage": "CiteProof", "problem": "it leaves out the time limit"},
                        {"id": "P3", "stage": "Counterpoint", "problem": "it does not answer your question"}]}
    new = analysis.repair_claims(state)
    assert [c["id"] for c in new["claims"]] == ["P1", "P2r"]
    assert new["claims"][0] == draft["claims"][0]                       # untouched
    assert new["claims"][1]["replaces"] == "P2" and new["claims"][1]["point"] == "Mended point."
    trail = {h["id"]: h for h in new["history"]}
    assert trail["P2"]["outcome"] == "repaired" and trail["P2"]["before"]["point"] == "Bad point."
    assert trail["P3"]["outcome"] == "removed" and trail["P3"]["problem"]


def test_a_repair_naming_no_real_source_is_excluded(monkeypatch):
    draft = draft_of(["Bad point."])
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: {"repairs": [
        {"id": "P1", "action": "repair", "source": "L7", "quote": "made up words that are nowhere", "point": "Invented."}]})
    new = analysis.repair_claims({"draft": draft, "case_file": {"question": "q"},
                                  "repair": [{"id": "P1", "stage": "CiteProof", "problem": "x"}]})
    assert new["claims"] == [] and new["history"][0]["outcome"] == "removed"


def test_repair_when_the_model_is_down_changes_nothing(monkeypatch):
    draft = draft_of(["Bad point."])
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: None)
    new = analysis.repair_claims({"draft": draft, "case_file": {"question": "q"},
                                  "repair": [{"id": "P1", "stage": "CiteProof", "problem": "x"}]})
    assert new["claims"] == draft["claims"] and new["history"][0]["outcome"] == "repair unavailable"


def test_verdicts_already_given_are_kept_and_only_new_points_are_checked(monkeypatch):
    draft = draft_of(["Good point.", "Mended point."])
    draft["claims"][1]["id"] = "P2r"
    asked = []
    monkeypatch.setattr(analysis, "check_claim", lambda c, ev, q="": (asked.append(c["id"]) or ({**c, "voice": ""}, "")))
    earlier = {"passed": [{**draft["claims"][0], "voice": "", "status": "SUPPORTED", "drafted": "Good point."}],
               "rejected": [], "unavailable": [], "words_only": []}
    out = analysis.check({"draft": draft, "verification": earlier, "case_file": {"question": ""}})
    assert asked == ["P2r"] and [c["id"] for c in out["passed"]] == ["P1", "P2r"]


def test_counterpoint_judges_only_the_new_point_after_a_repair(monkeypatch):
    draft = draft_of(["Good point.", "Mended point."])
    draft["claims"][1]["id"] = "P2r"
    seen = []

    def model(system, user, schema, temperature=0, agent=""):
        seen.append(user)
        return {"verdicts": [{"number": 1, "limit": "none", "label": "off_topic"}]}
    monkeypatch.setattr(opposing, "ask_model", model)
    before = {"objections_by_id": {}, "judged": ["P1", "P2"], "objections": {}}
    out = opposing.attack({"draft": draft, "case_file": {"question": "q"}, "opposing": before})
    assert len(seen) == 1 and "Mended point." in seen[0] and "Good point." not in seen[0]
    assert out["objections_by_id"] == {"P2r": opposing.OBJECTIONS["off_topic"]} and set(out["judged"]) == {"P1", "P2r"}


def run_graph(check_results, attack_results=None, repaired=None, max_steps=80):
    """The real graph with faked agents. Returns (path of agents, final state)."""
    calls = {"check": 0, "repair": 0, "analyse": 0}
    base = draft_of(["One.", "Two.", "Three."])

    def analyse(s):
        calls["analyse"] += 1
        return {**base, "claims": [dict(c) for c in base["claims"]]}

    def repair(s):
        calls["repair"] += 1
        ids = {r["id"] for r in s["repair"]}
        claims = [c if c["id"] not in ids else {**c, "id": c["id"] + "r", "replaces": c["id"]} for c in s["draft"]["claims"]]
        return {**s["draft"], "claims": (repaired or (lambda c: c))(claims),
                "history": s["draft"]["history"] + [{"id": i, "outcome": "repaired"} for i in sorted(ids)]}

    def check(s):
        calls["check"] += 1
        return check_results(s, calls["check"])

    legal = {"search": lambda st: {"hits": [law(1)], "notes": []}, "grade": lambda st: {}, "web": lambda st: {}}
    cases = {"search": lambda st: {"hits": [case(1)], "notes": []}, "grade": lambda st: {}, "web": lambda st: {}}
    app = jallad_graph.build_graph(
        legal=legal, case=cases, analyse=analyse, repair=repair, check=check,
        attack=attack_results or (lambda s: {"objections": {}, "objections_by_id": {}, "conditions": [], "figures": []}),
        assess=lambda s: {"risk": "low", "risk_reasons": [], "helplines": []},
        write=lambda s: "draft text", rewrite=lambda s: {"version": 2, "short": "s", "points": []}, as_text=lambda w: "text")
    config, path = {"configurable": {"thread_id": "t"}, "recursion_limit": max_steps}, []
    for update in app.stream({"query": "q"}, config, stream_mode="updates"):
        path.extend(k for k in update if k not in ("jallad", "new_turn", "__interrupt__"))
    return path, app.get_state(config).values, calls


def verdicts(passed_ids, rejected_ids):
    def result(s, n):
        claims = {c["id"]: c for c in s["draft"]["claims"]}
        return {"passed": [{**claims[i], "voice": ""} for i in passed_ids(n) if i in claims],
                "rejected": [{**claims[i], "why": "it leaves out something a person needs: the notice"} for i in rejected_ids(n) if i in claims],
                "unavailable": [], "words_only": []}
    return result


def test_partial_citeproof_rejection_triggers_one_claim_repair_not_a_redraft():
    path, state, calls = run_graph(verdicts(lambda n: ["P1", "P3", "P2r"] if n > 1 else ["P1", "P3"],
                                            lambda n: ["P2"] if n == 1 else []))
    assert calls == {"check": 2, "repair": 1, "analyse": 1}            # mended, not drafted again
    assert state["repairs"] == 1 and state["send_backs"] == 0
    assert [c["id"] for c in state["verification"]["passed"]] == ["P1", "P3", "P2r"]
    assert path.count("legal_analysis") == 2 and path[-1] == "deliver"


def test_partial_counterpoint_objection_triggers_repair():
    def attack(s):
        ids = [c["id"] for c in s["draft"]["claims"]]
        objected = {"P3": "it does not answer your question"} if "P3" in ids else {}
        return {"objections": {}, "objections_by_id": objected, "judged": ids, "conditions": [], "figures": []}
    path, state, calls = run_graph(verdicts(lambda n: ["P1", "P2", "P3", "P3r"], lambda n: []), attack)
    assert calls["repair"] == 1 and "P3r" in [c["id"] for c in state["draft"]["claims"]]
    assert state["opposing"]["objections_by_id"] == {}                  # the mended point was judged again


def test_repair_is_bounded_and_a_failed_repair_ends_in_exclusion():
    """A point that never passes: at most MAX_REPAIRS rounds, no endless loop, and it never reaches the answer."""
    always_bad = verdicts(lambda n: ["P1"], lambda n: [f"P2{'r' * k}" for k in range(0, 6)] + ["P3" + "r" * k for k in range(0, 6)])
    path, state, calls = run_graph(always_bad)
    assert calls["repair"] == jallad_graph.MAX_REPAIRS and state["repairs"] == jallad_graph.MAX_REPAIRS
    assert [c["id"] for c in state["verification"]["passed"]] == ["P1"]
    assert path[-1] == "deliver" and len(state["draft"]["history"]) >= 2


def test_a_check_that_could_not_run_is_not_sent_for_repair():
    def result(s, n):
        return {"passed": [], "rejected": [], "words_only": [],
                "unavailable": [{**c, "why": analysis.UNAVAILABLE} for c in s["draft"]["claims"]]}
    path, state, calls = run_graph(result)
    assert calls["repair"] == 0 and calls["analyse"] == 1


# ------------------------------------------------------------------ Issue 7: argument, facts, holding

LATE_ARGUMENT = ("The appeal arises from a judgment of the High Court of Bombay. The facts are not in dispute and need "
                 "no repetition here beyond what is strictly necessary for the decision of this appeal by this Court. "
                 "Learned counsel for the appellant submitted that the notice was bad in law. He further contended that "
                 "no tenant can be evicted without six months' notice. According to him the statute admits no exception.")


def test_argument_late_in_a_passage_is_found():
    roles = [r for _, r in step3.sentence_roles(LATE_ARGUMENT)]
    assert roles[-3:] == ["argument", "argument", "argument"]          # the old check read only the first 250 characters
    assert step3.passage_roles({"text": LATE_ARGUMENT, "section": None})["argument_share"] > 0.4


def test_holding_facts_order_and_dissent_are_told_apart():
    def role(text):
        return step3.passage_roles({"text": text, "section": None})["role"]
    assert role("We hold that a tenant who has paid rent cannot be evicted without notice.") == "holding"
    assert role("The appeal is allowed. The order of the High Court is set aside.") == "order"
    assert role("The prosecution case is that on 12.03.2019 the deceased was attacked. PW-1 lodged the report.") == "facts"
    assert role("I respectfully dissent from the view taken by my learned brother on this question.") == "dissent"
    assert step3.passage_roles({"text": "In our considered view the section is mandatory.", "section": None})["has_holding"]


def test_a_quote_from_a_partys_argument_is_rejected_even_when_the_passage_has_the_courts_words(monkeypatch):
    text = ("We are of the view that notice is required. Learned counsel for the appellant submitted that the rule "
            "does not apply to shops. He further contended that every shopkeeper may be evicted at once without notice.")
    src = {"C1": {"kind": "case", "name": "A v. B", "heading": "", "page": 1, "text": text, "segments": []}}
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: pytest.fail("the model must not be needed"))
    claim = {"source": "C1", "quote": "every shopkeeper may be evicted at once without notice",
             "point": "Every shopkeeper may be evicted at once."}
    verified, why = analysis.check_claim(claim, src, "")
    assert verified is None and "argument" in why


def test_argument_passages_are_left_out_of_the_evidence_with_a_reason():
    hit = {**case(1, text=LATE_ARGUMENT + " " + LATE_ARGUMENT.split("Learned")[1] * 2)}
    hit["looks_like_argument"] = step3.looks_like_argument(hit)
    state = state_with([], [hit, case(2)])
    assert hit["looks_like_argument"] and list(analysis.evidence_of(state)) == ["C1"]
    assert len(analysis.sources_left_out(state)) == 1


# ------------------------------------------------------------------ Issue 10: every part of the question

def test_nexus_splits_a_two_part_question_and_drops_invented_parts(monkeypatch):
    monkeypatch.setattr(jallad_brain, "ask_model", lambda *a, **k: {"parts": [
        "What punishment can I face for a bounced cheque?", "Can the court order compensation?",
        "Is section 138 of the Negotiable Instruments Act bailable?"]})             # the last adds a law: dropped
    q = "A cheque I gave bounced. What punishment can I face and can the court order compensation?"
    assert jallad_brain.question_parts(q, q) == ["What punishment can I face for a bounced cheque?",
                                                "Can the court order compensation?"]


def test_one_question_has_no_parts(monkeypatch):
    monkeypatch.setattr(jallad_brain, "ask_model", lambda *a, **k: {"parts": ["Is privacy a fundamental right?"]})
    assert jallad_brain.question_parts("Is privacy a fundamental right?", "Is privacy a fundamental right?") == []


def test_an_unanswered_part_is_named_in_the_answer(monkeypatch):
    parts = ["What punishment can I face?", "Can the court order compensation?"]
    monkeypatch.setattr(answer_writer, "answers_question", lambda q, a: "compensation" not in q)
    coverage = answer_writer.parts_covered({"parts": parts}, "You may be jailed for up to two years.")
    assert coverage == [{"part": parts[0], "covered": True}, {"part": parts[1], "covered": False}]


def test_scribe_writes_the_limitation_into_the_notes(monkeypatch):
    fact = {"summary": "The drawer may be punished with up to two years in prison.", "quote": "may be punished with imprisonment for a term which may extend to two years",
            "source": "Some Act, 1881, section 138", "heading": "Dishonour", "type": "law", "notes": []}
    monkeypatch.setattr(answer_writer, "view", lambda s: {"points": [], "figures": [], "conditions": [],
                                                          "may_not_answer": False, "set_aside": [], "rejected": {}})
    monkeypatch.setattr(answer_writer, "facts_of", lambda checked, *_: [fact])
    monkeypatch.setattr(answer_writer, "ask_model", lambda *a, **k: None)
    monkeypatch.setattr(answer_writer, "answers_question", lambda q, a: "compensation" not in q)
    written = answer_writer.rewrite({"case_file": {"question": "q", "parts": ["What punishment can I face?",
                                                                             "Can the court order compensation?"]}, "warnings": []})
    assert written["important"][0] == 'This does not answer: "Can the court order compensation?"'
    assert written["coverage"][1]["covered"] is False


def test_insight_is_told_the_parts():
    text = analysis.question_block({"question": "q", "understood": "q", "parts": ["First?", "Second?"]})
    assert "1. First?" in text and "2. Second?" in text


def test_a_question_about_consequences_of_killing_also_searches_the_punishment():
    assert "punishment for murder" in " ".join(jallad_brain.statute_words("What if I kill someone and hide?"))
    assert "punishment for murder" not in " ".join(jallad_brain.statute_words("My son is charged with murder. Can he be tried as an adult?"))
    assert jallad_brain.statute_words("he threatened to kill me") == ["criminal intimidation"]
