"""Step 6 (Counterpoint) fixes: a "different kind of person or situation" objection stands only when the model
also says the person does not fit the point's limit; a point whose condition the question leaves open ("maybe")
or whose limit matches the question ("yes") is kept. "off_topic" is unchanged. Offline: no Ollama.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_counterpoint_step6.py -q -p no:cacheprovider
"""
import opposing

WRONG = opposing.OBJECTIONS["wrong_situation"]
OFF = opposing.OBJECTIONS["off_topic"]


def reply_with(*verdicts):
    return lambda system, user, schema, temperature=0, agent="": {"verdicts": list(verdicts)}


def test_matching_limit_is_not_an_objection():
    assert opposing.objection({"number": 1, "limit": "only women", "fits": "yes", "label": "wrong_situation"}) == ""


def test_condition_left_open_by_the_question_is_not_an_objection():
    # e.g. default bail "for offences punishable with ten years or more" when the question does not name the offence
    assert opposing.objection({"number": 1, "limit": "offences punishable with ten years or more", "fits": "maybe",
                               "label": "wrong_situation"}) == ""


def test_person_outside_the_limit_is_still_an_objection():
    assert opposing.objection({"number": 1, "limit": "only public servants", "fits": "no",
                               "label": "wrong_situation"}) == WRONG


def test_off_topic_stands_whatever_fits_says():
    for fits in ("yes", "maybe", "no"):
        assert opposing.objection({"number": 1, "limit": "none", "fits": fits, "label": "off_topic"}) == OFF


def test_answers_and_related_are_never_objections():
    for label in ("answers", "related"):
        assert opposing.objection({"number": 1, "limit": "none", "fits": "no", "label": label}) == ""


def test_old_reply_without_fits_keeps_the_old_behaviour():
    assert opposing.objection({"number": 1, "limit": "only the media", "label": "wrong_situation"}) == WRONG
    assert opposing.objection(None) == ""


def test_judge_applies_fits_per_point(monkeypatch):
    monkeypatch.setattr(opposing, "ask_model", reply_with(
        {"number": 1, "limit": "only women", "fits": "yes", "label": "wrong_situation"},
        {"number": 2, "limit": "only media owners", "fits": "no", "label": "wrong_situation"},
        {"number": 3, "limit": "none", "fits": "yes", "label": "off_topic"}))
    got = opposing.judge("Can the police arrest a woman at night?",
                         [("Arrest how made", "No woman is arrested after sunset save in exceptional cases."),
                          ("Liability of media", "The owner of a media business is liable for employees."),
                          ("Search", "An arrested person may be searched.")])
    assert got == ["", WRONG, OFF]


def test_judge_still_reports_model_unavailable(monkeypatch):
    monkeypatch.setattr(opposing, "ask_model", lambda *a, **k: None)
    assert opposing.judge("q", [("h", "p"), ("h", "p2")]) == [None, None]


def test_prompt_and_schema_ask_for_fits():
    assert opposing.SCHEMA["properties"]["verdicts"]["items"]["properties"]["fits"]["enum"] == ["yes", "maybe", "no"]
    assert "fits" in opposing.SCHEMA["properties"]["verdicts"]["items"]["required"]
    assert "states its own condition" in opposing.SYSTEM


def test_limit_that_is_the_person_named_in_the_question():
    assert opposing.limit_in_question("a woman", "Can the police arrest a woman at night?")
    assert opposing.limit_in_question("only women", "Can the police arrest women at night?")
    assert not opposing.limit_in_question("only public servants", "My friend killed a man while defending himself.")
    assert not opposing.limit_in_question("none", "Can the police arrest a woman at night?")
    assert not opposing.limit_in_question("", "anything")


def test_a_stated_age_under_18_is_a_child():
    q = "My 17 year old son is charged with murder. Can he be tried as an adult?"
    assert opposing.limit_in_question("child found to be in conflict with law", q)
    assert opposing.limit_in_question("only minors", q)
    assert not opposing.limit_in_question("child found to be in conflict with law",
                                          "My 25 year old son is charged with murder.")
    assert not opposing.limit_in_question("child in conflict with law", "My 17 year old daughter wants to marry.")


def test_limit_in_question_overrides_a_no(monkeypatch):
    monkeypatch.setattr(opposing, "ask_model", reply_with(
        {"number": 1, "limit": "a woman", "fits": "no", "label": "wrong_situation"}))
    assert opposing.judge("Can the police arrest a woman at night?", [("Arrest how made", "p")]) == [""]


def test_foreign_law_points_are_objected_for_an_indian_question(monkeypatch):
    q = "Is adultery still a crime in India?"
    assert opposing.about_foreign_law("Adultery is a criminal offence in several countries including Nepal.", q)
    assert opposing.about_foreign_law("Several jurisdictions have removed adultery as a criminal offence.", q)
    assert not opposing.about_foreign_law("Section 497 IPC was struck down by the Supreme Court.", q)
    monkeypatch.setattr(opposing, "ask_model", reply_with(
        {"number": 1, "limit": "none", "fits": "yes", "label": "related"},
        {"number": 2, "limit": "none", "fits": "yes", "label": "answers"}))
    got = opposing.judge(q, [("court judgment", "Several jurisdictions have removed adultery as an offence."),
                             ("court judgment", "Section 497 IPC was struck down.")])
    assert got == [opposing.OBJECTIONS["foreign"], ""]


def test_foreign_law_points_kept_when_the_question_asks_about_it():
    assert not opposing.about_foreign_law("The Fifth Amendment of the U.S. Constitution protects silence.",
                                          "Can I plead the Fifth Amendment if the police in India question me?")
    assert not opposing.about_foreign_law("In Britain, murder carries a mandatory life sentence.",
                                          "What is the punishment for murder in the United Kingdom?")
