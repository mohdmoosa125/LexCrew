"""Nexus search words: a model phrase may not name a code the person never wrote, the list is stable, and the
law's own words lead. Offline: the model call is replaced; no Ollama.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_nexus_terms.py -q -p no:cacheprovider
"""
import pytest

import jallad_brain as jb


def fake_model(monkeypatch, terms, reading=None):
    def ask(system, user, schema, temperature=0, agent="JALLAD"):
        if system == jb.TERMS_SYSTEM:
            return None if terms is None else {"terms": terms}
        if system == jb.READ_SYSTEM:
            return reading
        return None
    monkeypatch.setattr(jb, "ask_model", ask)


@pytest.mark.parametrize("term", ["right to private defence under ipc", "private defence under the Indian Penal Code",
                                  "private defence under I.P.C.", "bail under crpc", "admission under evidence act",
                                  "private defence under the Penal Code"])
def test_code_named_only_by_model_is_dropped(term):
    q = "Someone attacked me with a knife and I hit back. Am I protected?"
    assert jb.model_terms([term], q, q) == []


def test_code_kept_when_person_names_it():
    q = "Does the right of private defence under IPC protect me?"
    assert jb.model_terms(["right to private defence under ipc"], q, "x") == ["right to private defence under ipc"]


def test_one_code_named_does_not_allow_another():
    q = "What does BNS say about private defence?"
    assert jb.model_terms(["private defence under ipc"], q, "x") == []


def test_unnamed_act_dropped():
    q = "my landlord wants me out"
    assert jb.model_terms(["eviction under the Rent Control Act", "eviction of tenant act 1958",
                           "eviction of tenant"], q, q) == ["eviction of tenant"]


def test_terms_deduped_sorted_capped():
    q = "my neighbour keeps threatening me"
    raw = ["criminal intimidation", "Criminal Intimidation", "public nuisance", "breach of peace",
           "annoyance to neighbours", "word"]
    out = jb.model_terms(raw, q, q)
    assert out == sorted(out, key=str.casefold)[:3] and len(out) == 3
    assert len({t.casefold() for t in out}) == 3
    assert jb.model_terms(list(reversed(raw)), q, q) == out     # same set, same list


def test_model_terms_skip_what_code_already_gave():
    assert jb.model_terms(["murder, culpable homicide", "punishment for murder"], "x", "x",
                          ["Murder, culpable homicide"]) == ["punishment for murder"]


def test_statute_words_lead(monkeypatch):
    q = "what if I kill someone and hide the body"
    law = jb.statute_words(q)
    assert law
    terms = jb.ordered_terms(q, q, ["zzz hiding a dead body", "aaa disposal of corpse"], q)
    assert terms[:len(law)] == law
    assert terms[len(law):] == ["aaa disposal of corpse", "zzz hiding a dead body"]


def test_understand_drops_unasked_ipc(monkeypatch):
    q = "Someone attacked me with a knife in 2026 and I hit back. Am I protected?"
    fake_model(monkeypatch, ["right to private defence under ipc", "right of private defence of the body"],
               {"english_question": q, "follow_up": False, "own_incident": True, "criminal_or_police": True})
    text = jb.understand({"facts": [q]}, [])["question"]
    assert "ipc" not in text.casefold()
    assert "right of private defence of the body" in text


def test_understand_without_model_still_maps_lay_words(monkeypatch):
    fake_model(monkeypatch, None, None)
    q = "what if I kill someone and hide the body"
    out = jb.understand({"facts": [q]}, [])
    for word in jb.statute_words(q):
        assert word in out["question"]
    assert any("searched as typed" in w for w in out.get("warnings", []))
