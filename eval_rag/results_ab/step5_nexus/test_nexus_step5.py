"""Step 5 (Nexus) fixes: statute words for default bail, settling a criminal case, dowry cruelty and "arrest
straight away"; "death penalty" counts as asking the punishment; facts and conditions are not question parts;
the fit check keeps sections of an Act that already fits; "N years ago" is a date. Offline: no Ollama.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_nexus_step5.py -q -p no:cacheprovider
"""
from datetime import date

import jallad_brain as jb


def words(text):
    return " | ".join(jb.statute_words(text))


def test_default_bail_has_bnss_187_heading():
    assert "procedure when investigation cannot be completed in twenty-four hours" in words(
        "My brother was arrested 100 days ago and the police still have not filed the chargesheet. Can he get bail?")


def test_settling_a_criminal_case():
    w = words("Can a criminal case be closed if both sides settle, even if the offence is not compoundable?")
    assert "compounding of offences" in w and "inherent powers of High Court" in w
    assert "compounding" not in words("Can I settle the property dispute with my brother?")


def test_dowry_cruelty_but_not_when_divorce_is_asked():
    assert "subjecting her to cruelty" in words("My wife filed a dowry harassment case against me.")
    assert "subjecting her to cruelty" in words("My in-laws harass me for dowry. What can I do?")
    divorce = words("My husband is beating me for dowry, can I get a divorce?")
    assert "subjecting her to cruelty" not in divorce and "ground of cruelty" in divorce


def test_arrest_straight_away():
    assert "when police may arrest without warrant" in words("Will the police arrest me straight away?")
    assert "when police may arrest without warrant" not in words("Can police arrest a woman at night?")


def test_death_penalty_asks_the_punishment():
    assert "punishment for murder" in words("When can a court give the death penalty for murder?")


def fake_parts(monkeypatch, parts):
    monkeypatch.setattr(jb, "ask_model", lambda system, user, schema, temperature=0, agent="JALLAD":
                        {"parts": parts} if system == jb.PARTS_SYSTEM else None)


def test_a_told_fact_is_not_a_part(monkeypatch):
    q = "My father died in 2010. Do I, as a daughter, get a share in our Hindu joint family property?"
    fake_parts(monkeypatch, ["My father died in 2010.", "Do I, as a daughter, get a share in our Hindu joint family property?"])
    assert jb.question_parts(q, q) == []
    q = "I lived with my partner for five years without marriage and he beats me. Can I get protection under the law?"
    fake_parts(monkeypatch, ["Can I get protection under the law if my partner beats me?",
                             "I lived with my partner for five years without marriage."])
    assert jb.question_parts(q, q) == []


def test_a_condition_is_not_a_part(monkeypatch):
    q = "Can a criminal case be closed if both sides settle, even if the offence is not compoundable?"
    fake_parts(monkeypatch, ["Can a criminal case be closed if both sides settle?", "Is the offence not compoundable?"])
    assert jb.question_parts(q, q) == []


def test_real_parts_stay(monkeypatch):
    q = "A cheque I gave to a supplier bounced. What punishment can I face and can the court order compensation?"
    parts = ["What punishment can I face for a bounced cheque?", "Can the court order compensation for a bounced cheque?"]
    fake_parts(monkeypatch, parts)
    assert jb.question_parts(q, q) == parts


def hit(act, section, text="powers under this Act"):
    return {"origin": "pdf", "act": act, "section": section, "text": text, "heading": "h", "score": 0.5}


def test_fit_check_keeps_sections_of_an_act_that_fits(monkeypatch):
    # the model says section 17 fits and section 2 does not: the Act is on the subject, so section 2 stays
    verdicts = {"17": {"fits": True, "reason": "ok"}, "2": {"fits": False, "reason": "definitions only"},
                "50": {"fits": False, "reason": "armed forces only"}}
    monkeypatch.setattr(jb, "ask_model", lambda system, user, schema, temperature=0, agent="JALLAD":
                        next(v for s, v in verdicts.items() if f"HEADING: s.{s}|" in user))
    dv, ssb = "The Protection of Women from Domestic Violence Act, 2005", "The Sashastra Seema Bal Act, 2007"
    hits = [{**hit(dv, 17), "heading": "s.17|"}, {**hit(dv, 2), "heading": "s.2|"}, {**hit(ssb, 50), "heading": "s.50|"}]
    out = jb.validate({"question": "Can my mother-in-law throw me out?", "facts": ["x"]},
                      {"hits": hits, "status": "ok", "notes": []})
    assert sorted(h["section"] for h in out["hits"]) == [2, 17]
    assert [h["section"] for h in out["set_aside"]] == [50]
    assert all("why" not in h for h in out["hits"])


def test_years_ago_is_a_date():
    when, said = jb.find_date("I was arrested 3 years ago for theft")
    today = date.today()
    assert said == "3 years ago" and when.year == today.year - 3 and when < jb.NEW_CODES_FROM
    when, _ = jb.find_date("two months ago the police took my bike")
    assert (today - when).days in range(55, 65)
    assert jb.find_date("arrested 100 days ago")[0] == today          # days stay as before
