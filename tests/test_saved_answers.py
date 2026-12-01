"""Saved (lawyer-approved) answers: when one may be shown again, and when it must not be.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_saved_answers.py -q -p no:cacheprovider

No model, no network, no law library: the state folder is a temporary one and the library fingerprint is faked.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import saved_answers       # noqa: E402

LIBRARY = "acts:aaaaaaaaaaaa"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    folder = tmp_path / "saved_answers"
    monkeypatch.setattr(saved_answers, "FOLDER", folder)
    monkeypatch.setattr(saved_answers, "library_version", lambda: LIBRARY)
    return folder


def case(question, understood=None, place="", when="", replies=(), follow_up=False):
    return {"facts": [question, *replies], "understood": understood or question, "place": place, "date": when,
            "follow_up": follow_up}


def ticket(a_case, decided=None, **extra):
    return {"id": "t1", "question": " | ".join(a_case["facts"]), "case": a_case,
            "decided": decided or datetime.now().isoformat(timespec="seconds"),
            "written": {"version": 2, "text": "The approved answer."}, "warnings": [], "answer": "plain",
            "note": "checked", "helplines": [], **extra}


def approve(a_case, **extra):
    before = {e["id"] for e in saved_answers.entries()}
    assert saved_answers.save(ticket(a_case, **extra)) is True
    new = [e for e in saved_answers.entries() if e["id"] not in before]
    return new[0] if new else saved_answers.entries()[0]


def reasons(a_case):
    return [row["reason"] for row in saved_answers.explain(a_case)]


def log_lines(folder):
    return [json.loads(line) for line in (folder / "decisions.jsonl").read_text(encoding="utf-8").splitlines()]


# ------------------------------------------------------------------ the same question

def test_save_then_find_round_trip():
    asked = case("What is the punishment for theft?", "What is the punishment for theft under Indian law?")
    entry = approve(asked)
    found = saved_answers.find(asked)
    assert found is not None and found["id"] == entry["id"]
    assert found["written"]["text"] == "The approved answer." and found["note"] == "checked"
    assert found["library"] == LIBRARY and found["match"]["place"] == ""          # what webapp.py reads
    assert {"id", "question", "approved", "note"} <= set(found)


def test_exact_same_question_is_reused():
    approve(case("Can a tenant be evicted without notice?", place="delhi"))
    assert saved_answers.find(case("Can a tenant be evicted without notice?", place="delhi")) is not None


def test_different_punctuation_case_and_filler_words_are_reused():
    approve(case("Can a tenant be evicted without notice?", "reading one"))
    again = case("please, CAN the tenant be evicted -- without notice", "a different reading")
    assert saved_answers.find(again) is not None


def test_different_place_is_not_reused():
    approve(case("Can a tenant be evicted without notice?", place="delhi"))
    other = case("Can a tenant be evicted without notice?", place="kerala")
    assert saved_answers.find(other) is None
    assert reasons(other) == ["different place"]


def test_different_period_is_not_reused():
    approve(case("What is the punishment for theft?", when="2025-03-01"))
    before = case("What is the punishment for theft?", when="2023-03-01")
    assert saved_answers.find(before) is None
    assert reasons(before) == ["different side of 1 July 2024"]
    assert saved_answers.find(case("What is the punishment for theft?", when="2024-08-15")) is not None
    assert saved_answers.find(case("What is the punishment for theft?")) is not None      # no date: new codes


def test_a_different_question_is_not_reused():
    approve(case("What is the punishment for theft?"))
    other = case("What is the punishment for robbery?")
    assert saved_answers.find(other) is None
    assert reasons(other) == ["different question"]


# ------------------------------------------------------------------ same reading, different words

READING = "Can a young person be tried for theft?"


def test_same_reading_and_same_material_facts_is_reused():
    approve(case("Can a 17 year old boy be tried for theft?", READING))
    again = case("Is it possible to try a boy who is 17 years old for theft?", READING)
    assert saved_answers.find(again) is not None


def test_same_reading_but_a_number_differs_is_not_reused():
    approve(case("Can a 17 year old boy be tried for theft?", READING))
    other = case("Can a 19 year old boy be tried for theft?", READING)
    assert saved_answers.find(other) is None
    assert "a number" in reasons(other)[0]


def test_number_words_and_digits_are_the_same_number():
    reading = "Limitation for a cheque case"
    approve(case("Can I file a cheque case after two years?", reading))
    assert saved_answers.find(case("After 2 years can I file a cheque case?", reading)) is not None
    assert saved_answers.find(case("After three years can I file a cheque case?", reading)) is None


def test_same_reading_but_the_act_differs_is_not_reused():
    reading = "What is the punishment for murder?"
    approve(case("What is the punishment for murder under IPC?", reading))
    other = case("What is the punishment for murder under BNS?", reading)
    assert saved_answers.find(other) is None
    assert "an Act" in reasons(other)[0]
    assert saved_answers.find(case("Punishment for murder under the Arms Act?", reading)) is None
    assert saved_answers.find(case("Under the Indian Penal Code what is the punishment for murder", reading)) is not None


def test_same_reading_but_the_section_differs_is_not_reused():
    reading = "What does the section on cruelty say?"
    approve(case("What does section 498A say?", reading))
    assert saved_answers.find(case("What does section 498 say?", reading)) is None
    assert saved_answers.find(case("Tell me what sec 498a says", reading)) is not None
    assert saved_answers.find(case("What does article 498A say?", reading)) is None


def test_same_reading_but_negation_differs_is_not_reused():
    reading = "Can the police arrest with a warrant?"
    approve(case("Can the police arrest me with a warrant?", reading))
    other = case("Can the police arrest me without a warrant?", reading)
    assert saved_answers.find(other) is None
    assert "a negation" in reasons(other)[0]
    assert saved_answers.find(case("The police can't arrest me with a warrant?", reading)) is None
    assert saved_answers.find(case("Police mujhe warrant ke saath arrest nahi kar sakti?", reading)) is None


def test_same_reading_but_a_key_word_differs_is_not_reused():
    reading = "How do I get bail?"
    approve(case("How do I get bail in a cheating case?", reading))
    assert saved_answers.find(case("How do I get anticipatory bail in a cheating case?", reading)) is None


def test_same_reading_but_roles_swapped_is_not_reused():
    reading = "Can one spouse claim maintenance from the other?"
    approve(case("Can a wife claim maintenance from her husband?", reading))
    assert saved_answers.find(case("Can a husband claim maintenance from his wife?", reading)) is None


def test_material_facts_are_stored_with_the_entry():
    entry = approve(case("Can a 17 year old get bail under section 302 IPC without surety?"))
    assert {"num:17", "num:302", "act:ipc", "neg:without", "word:bail"} <= set(entry["match"]["material"])
    assert saved_answers.material_facts("NO, never") == ["neg:never", "neg:not"]
    assert "act:ndps" in saved_answers.material_facts("Narcotic Drugs and Psychotropic Substances Act")
    assert "act:transfer of property" in saved_answers.material_facts("what is the Transfer of Property Act")
    assert "num:100000" in saved_answers.material_facts("a loan of Rs 1,00,000")
    assert saved_answers.material_facts("is this act a crime") == []


# ------------------------------------------------------------------ replies to follow-up questions

def test_replies_that_only_give_place_and_date_do_not_block_reuse():
    approve(case("My landlord locked me out", place="telangana", when="2025-03-01", replies=["Hyderabad, March 2025"]))
    again = case("My landlord locked me out", place="telangana", when="2025-05-01",
                 replies=["in Telangana", "it happened in May 2025"])
    assert saved_answers.find(again) is not None


def test_a_reply_that_says_more_must_match():
    told = ["Hyderabad, March 2025, and he also took my deposit"]
    approve(case("My landlord locked me out", place="telangana", when="2025-03-01", replies=told))
    plain = case("My landlord locked me out", place="telangana", when="2025-03-01", replies=["Hyderabad, March 2025"])
    assert saved_answers.find(plain) is None
    assert reasons(plain) == ["different replies to the follow-up questions"]
    same = case("My landlord locked me out", place="telangana", when="2025-03-01", replies=told)
    assert saved_answers.find(same) is not None


def test_an_extra_reply_on_the_new_question_blocks_reuse():
    approve(case("My landlord locked me out", place="telangana"))
    more = case("My landlord locked me out", place="telangana", replies=["Hyderabad. He has a court order"])
    assert saved_answers.find(more) is None


# ------------------------------------------------------------------ expiry and library

def test_expired_entry_is_not_reused():
    asked = case("What is the punishment for theft?")
    old = (datetime.now() - timedelta(days=saved_answers.MAX_AGE_DAYS + 1)).isoformat(timespec="seconds")
    approve(asked, decided=old)
    assert saved_answers.find(asked) is None
    assert reasons(asked) == [f"approved more than {saved_answers.MAX_AGE_DAYS} days ago"]


def test_entry_just_inside_the_limit_is_reused():
    asked = case("What is the punishment for theft?")
    recent = (datetime.now() - timedelta(days=saved_answers.MAX_AGE_DAYS - 1)).isoformat(timespec="seconds")
    approve(asked, decided=recent)
    assert saved_answers.find(asked) is not None


def test_changed_library_is_not_reused(monkeypatch):
    asked = case("What is the punishment for theft?")
    approve(asked)
    monkeypatch.setattr(saved_answers, "library_version", lambda: "acts:bbbbbbbbbbbb")
    assert saved_answers.find(asked) is None
    assert reasons(asked) == ["the law library has changed since the answer was approved"]


def test_unknown_library_is_not_reused(monkeypatch):
    asked = case("What is the punishment for theft?")
    monkeypatch.setattr(saved_answers, "library_version", lambda: "acts:unknown")
    approve(asked)
    assert saved_answers.find(asked) is None
    assert reasons(asked) == ["the current law library could not be identified"]


def test_library_version_reads_the_index_fingerprint(tmp_path, monkeypatch):
    monkeypatch.undo()                                      # the real function, not the fake
    meta = tmp_path / "index_meta.json"
    monkeypatch.setattr(saved_answers, "LIBRARY_META", meta)
    assert saved_answers.library_version() == "acts:unknown"
    meta.write_text(json.dumps({"chunks_sha256": "0123456789abcdef0123"}), encoding="utf-8")
    assert saved_answers.library_version() == "acts:0123456789ab"
    meta.write_text("not json", encoding="utf-8")
    assert saved_answers.library_version() == "acts:unknown"


# ------------------------------------------------------------------ entries saved by the older code

def old_entry(folder, keys, with_library):
    entry = {"id": "0ld0ld0ld0", "match": {"keys": sorted(keys), "place": "", "period": "new codes"},
             "question": "q", "approved": datetime.now().isoformat(timespec="seconds"),
             "written": {"version": 2, "text": "old answer"}, "note": ""}
    if with_library:
        entry["library"] = LIBRARY
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "0ld0ld0ld0.json").write_text(json.dumps(entry), encoding="utf-8")


def test_old_format_entry_without_a_library_is_not_reused(store):
    old_entry(store, {"what is punishment for theft"}, with_library=False)
    asked = case("What is the punishment for theft?")
    assert saved_answers.find(asked) is None
    assert reasons(asked) == ["saved before library versions were recorded"]


def test_old_format_entry_never_matches_on_the_reading_alone(store):
    old_entry(store, {"what is punishment for theft", "punishment for stealing"}, with_library=True)
    assert saved_answers.find(case("What is the punishment for theft?")) is not None      # the exact original key
    other = case("Punishment if I steal 5 lakh?", "punishment for stealing")
    assert saved_answers.find(other) is None
    assert "old-format" in reasons(other)[0]


def test_answer_written_in_the_old_shape_is_not_reused():
    asked = case("What is the punishment for theft?")
    approve(asked, written={"version": 1, "text": "old shape"})
    assert saved_answers.find(asked) is None
    assert reasons(asked) == ["the saved answer is in an old format"]


# ------------------------------------------------------------------ the record of decisions

def test_decision_log_is_written_without_the_question_text(store):
    secret = "My neighbour Ramesh Kulkarni stole 17 goats"
    reading = "Theft of goats by a neighbour"
    asked = case(secret, reading, place="maharashtra")
    assert saved_answers.find(asked) is None                             # nothing saved yet
    entry = approve(asked)
    assert saved_answers.find(asked)["id"] == entry["id"]
    assert saved_answers.find(case(secret.replace("17", "19"), reading, place="maharashtra")) is None
    raw = (store / "decisions.jsonl").read_text(encoding="utf-8").casefold()
    for word in ("ramesh", "kulkarni", "goats", "neighbour", "maharashtra", "theft", "stole"):
        assert word not in raw
    first, second, third = log_lines(store)
    assert (first["entry"], first["reason"]) == (None, "no saved answers")
    assert second["entry"] == entry["id"] and second["decision"] == "reused" and second["reason"]
    assert third["entry"] is None and "a number" in third["reason"]
    assert first["question"] == second["question"] != third["question"]
    assert len(first["question"]) == 12 and int(first["question"], 16) >= 0
    assert all(set(line) == {"time", "question", "entry", "decision", "reason"} for line in (first, second, third))
    datetime.fromisoformat(first["time"])


def test_the_decision_log_is_not_read_as_an_entry(store):
    asked = case("What is the punishment for theft?")
    entry = approve(asked)
    saved_answers.find(asked)
    assert (store / "decisions.jsonl").is_file()
    assert [p.name for p in store.glob("*.json")] == [f"{entry['id']}.json"]      # pathlib: *.json is not *.jsonl
    assert [e["id"] for e in saved_answers.entries()] == [entry["id"]]


def test_a_damaged_file_does_not_stop_the_lookup(store):
    asked = case("What is the punishment for theft?")
    approve(asked)
    (store / "broken.json").write_text("{not json", encoding="utf-8")
    assert saved_answers.find(asked) is not None


def test_logging_failure_never_breaks_find(store, monkeypatch):
    asked = case("What is the punishment for theft?")
    entry = approve(asked)

    def refuse(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(saved_answers, "open", refuse, raising=False)
    assert saved_answers.find(asked)["id"] == entry["id"]
    assert not (store / "decisions.jsonl").exists()


def test_explain_gives_a_reason_for_every_entry():
    approve(case("What is the punishment for theft?"))
    approve(case("What is the punishment for theft?", place="delhi"))
    approve(case("How do I file an FIR?"))
    rows = saved_answers.explain(case("What is the punishment for theft?"))
    assert len(rows) == 3 and all(row["entry"] and row["reason"] for row in rows)
    assert sorted(row["decision"] for row in rows) == ["reused", "skipped", "skipped"]
    assert {row["reason"] for row in rows if row["decision"] == "skipped"} == {"different place", "different question"}


def test_explain_does_not_write_the_log(store):
    approve(case("What is the punishment for theft?"))
    saved_answers.explain(case("What is the punishment for theft?"))
    assert not (store / "decisions.jsonl").exists()


# ------------------------------------------------------------------ the rest of the public functions

def test_follow_up_matches_on_the_reading_only():
    first = case("and the punishment?", "What is the punishment for theft?", follow_up=True)
    approve(first)
    assert saved_answers.find(first) is not None
    other = case("and the punishment?", "What is the punishment for robbery?", follow_up=True)
    assert saved_answers.find(other) is None
    assert saved_answers.signature(first)["keys"] == ["what is punishment for theft"]


def test_signature_and_normalise_keep_their_shape():
    assert saved_answers.normalise("Please, tell me THE law!") == "tell me law"
    sig = saved_answers.signature(case("What is theft?", "Meaning of theft", place="goa", when="2020-01-01"))
    assert sig["keys"] == ["meaning of theft", "what is theft"]
    assert (sig["place"], sig["period"]) == ("goa", "old codes")


def test_save_refuses_a_ticket_without_a_case():
    assert saved_answers.save({"id": "t", "question": "q"}) is False
    assert saved_answers.entries() == []


def test_remove_still_works():
    asked = case("What is the punishment for theft?")
    entry = approve(asked)
    assert saved_answers.remove("../" + entry["id"]) is False
    assert saved_answers.remove("nosuchentry") is False
    assert saved_answers.remove(entry["id"]) is True
    assert saved_answers.entries() == [] and saved_answers.find(asked) is None
