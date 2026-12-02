"""Step 4 (2026-12-02): CiteProof checks that rejected correct points, made exact. The strict checks (quote word for
word, numbers in the source, party argument, headnote) are unchanged. Offline: model replies are mocked.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_citeproof_step4.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in [ROOT, ROOT / "core", *(d for d in (ROOT / "agents").iterdir() if d.is_dir())]:
    sys.path.insert(0, str(p))
sys.dont_write_bytecode = True

import analysis            # noqa: E402


def reply(verdict, misleading=False, missing=""):
    return {"verdict": verdict, "missing": missing, "misleading_without_it": misleading, "reason": "r"}


# ---- "left out" that the point already says
def test_missing_part_already_in_the_point_passes():
    point = ("A confession made to a police officer cannot be used as evidence against the accused in court, unless "
             "it is made in the immediate presence of a Magistrate.")
    missing = ("that confessions made to police officers cannot be used as evidence against the accused in court "
               "unless made in the immediate presence of a Magistrate")
    assert analysis.support_verdict(reply("partially_supported", True, missing), point)[0]


def test_missing_condition_not_in_the_point_still_fails():
    point = "A landlord may evict a tenant who does not pay rent."
    ok, why, status = analysis.support_verdict(reply("partially_supported", True, "only after fifteen days' notice"),
                                               point)
    assert not ok and status == "PARTIALLY_SUPPORTED" and "fifteen days" in why


def test_unsupported_is_never_saved_by_the_words_of_the_point():
    point = "The court may grant bail."
    assert not analysis.support_verdict(reply("unsupported", True, "the court may grant bail"), point)[0]


# ---- topic words: the people in the story and plain verbs are not topics
LAW_101 = {"text": "Culpable homicide is not murder if the offender, in the exercise in good faith of the right of "
                   "private defence of person, causes the death.", "name": "The Bharatiya Nyaya Sanhita, 2023, section 101",
           "heading": "Murder"}


def test_friend_in_the_point_is_not_a_new_topic():
    q = "My friend killed a man while defending himself from an attack. Will he be punished for murder?"
    p = "If your friend acted in good faith in private defence, it may not be murder."
    assert analysis.topic_not_in_source(q, p, LAW_101) == ""


def test_plain_verbs_are_not_topics():
    src = {"text": "In appointing a guardian the court shall be guided by the welfare of the minor.", "name": "GWA s.17",
           "heading": "Matters to be considered"}
    assert analysis.topic_not_in_source("How do courts decide child custody?",
                                        "When deciding, the court is guided by the welfare of the minor.", src) == ""


def test_everyday_word_with_the_statute_word_in_source_passes():
    src = {"text": "She shall not be evicted or excluded from the shared household save in accordance with law.",
           "name": "DV Act s.17", "heading": "Right to reside"}
    assert analysis.topic_not_in_source("Can my in-laws throw me out of the house?",
                                        "Your in-laws cannot throw you out except in accordance with law.", src) == ""


def test_a_real_new_topic_is_still_caught():
    assert analysis.topic_not_in_source("What about sedition?", "Sedition is an offence.", LAW_101) == '"sedition"'


# ---- holding check: the court's own directions are its rule; strict kinds stay strict
PASSAGE = ("(4) The time, place of arrest and venue of custody of an arrestee must be notified by the police within "
           "a period of 8 to 12 hours after the arrest. We hold that these requirements shall be followed in all "
           "cases of arrest.")
CASE = {"kind": "case", "name": "D.K. BASU v. STATE OF WEST BENGAL (1996 INSC 1508)", "text": PASSAGE}


def holding_model(kind):
    def ask(system, user, schema, agent=None):
        if system is analysis.HOLDING_SYSTEM:
            return {"kind": kind, "answers": True, "reason": "r"}
        if system is analysis.ANSWERS_SYSTEM:
            return {"question_asks": "q", "point_tells": "p", "answers": "yes"}
        raise AssertionError("unexpected model call")
    return ask


def test_directions_count_as_the_courts_rule_in_the_prompt():
    assert "directions or" in analysis.HOLDING_SYSTEM and "guidelines" in analysis.HOLDING_SYSTEM


def test_description_overruled_when_the_sentence_has_holding_words(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", holding_model("description"))
    point = {"quote": "We hold that these requirements shall be followed in all cases of arrest", "point": "x"}
    assert analysis.fit_check("What must police do on arrest?", point, CASE) == ""


def test_description_stays_when_the_sentence_has_no_holding_words(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", holding_model("description"))
    point = {"quote": "The time, place of arrest and venue of custody of an arrestee must be notified", "point": "x"}
    assert analysis.fit_check("What must police do on arrest?", point, CASE).startswith("the judgment is only describing")


def test_argument_and_this_case_only_stay_rejected(monkeypatch):
    point = {"quote": "We hold that these requirements shall be followed in all cases of arrest", "point": "x"}
    for kind in ("argument", "this_case_only", "changed"):
        monkeypatch.setattr(analysis, "ask_model", holding_model(kind))
        assert analysis.fit_check("What must police do on arrest?", point, CASE) != ""
