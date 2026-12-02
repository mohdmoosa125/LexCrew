"""Scribe step 8 (2026-12-02): verified judgment points are not cut to two when there is room. No Ollama."""
import answer_writer as aw


def point(kind, n, text="a rule"):
    return {"summary": f"{text} {n}", "quote": f"quote {n}", "source": f"{kind} {n}", "heading": "",
            "type": kind, "notes": []}


def checked(laws, cases, text="a rule"):
    return {"points": [point("law", i, text) for i in range(laws)] + [point("case", i, text) for i in range(cases)],
            "figures": []}


def kinds(facts):
    return [f["type"] for f in facts]


def test_one_act_four_judgments_keeps_all():
    assert kinds(aw.facts_of(checked(1, 4))) == ["law"] + ["case"] * 4


def test_many_acts_still_keep_two_judgments():
    facts = aw.facts_of(checked(6, 3))
    assert kinds(facts) == ["law"] * 4 + ["case"] * 2
    assert len(facts) == aw.MAX_POINTS


def test_only_judgments_up_to_the_limit():
    assert kinds(aw.facts_of(checked(0, 8))) == ["case"] * aw.MAX_POINTS


def test_old_code_judgment_still_left_out_beside_current_law():
    facts = aw.facts_of(checked(2, 3, text="under the Indian Penal Code"))
    assert kinds(facts) == ["law", "law"]
