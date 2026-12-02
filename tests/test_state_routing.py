"""Question-based routing to the owner's State-law store (researchers.StateStore, 2026-12-02).
Offline: no model, no store is opened; the store's search is a stub."""
import pytest

researchers = pytest.importorskip("researchers")        # needs legal_rag from C:\RAG System (no model is loaded)
from metadata_filters import place_rules                 # noqa: E402

LAW_HITS = researchers.LAW_HITS


def law_hit(n, score, exact=False):
    return {"origin": "pdf", "act": f"Central Act {n}", "section": str(n), "score": score, "exact_reference": exact}


def state_hit(n, score=0.5):
    return {"origin": "state_store", "act": f"Maharashtra Act {n}", "section": str(n), "score": score,
            "exact_reference": False, "jurisdiction": "Maharashtra"}


@pytest.fixture
def team(monkeypatch, tmp_path):
    """A researcher with the feature on and the store's search stubbed (records every call)."""
    monkeypatch.setenv("LEXCREW_STATE_STORE", str(tmp_path))
    r = object.__new__(researchers.Researchers)
    r.state_store = researchers.StateStore()
    calls = []

    def fake_search(question, rules):
        calls.append(rules)
        return [state_hit(1), state_hit(2), state_hit(3)]
    monkeypatch.setattr(r.state_store, "search", fake_search)
    monkeypatch.setattr(r.state_store, "_open", lambda: pytest.fail("the store must not be opened"))
    return r, calls


CENTRAL = [law_hit(i, 0.9 - i / 10) for i in range(LAW_HITS)]


@pytest.mark.parametrize("question", [
    "What is the punishment for theft?", "How do I set up a company?", "Which rules apply to a road accident?",
    "Is there a circular on GST refunds?", "I scored a goal and was assaulted"])
def test_no_state_named_never_searches(team, question):
    r, calls = team
    hits = r._with_state_store(question, question, list(CENTRAL), [])
    assert calls == [] and hits == CENTRAL


def test_state_named_merges_at_most_two_after_central(team):
    r, calls = team
    notes = []
    q = "What are the rules on shop timings in Maharashtra?"
    hits = r._with_state_store(q, q, list(CENTRAL), notes)
    assert len(calls) == 1 and calls[0]["states"] == {"Maharashtra"} and calls[0]["types"] == {"rule"}
    assert len(hits) == LAW_HITS
    assert [h["origin"] for h in hits[-2:]] == ["state_store", "state_store"]
    assert all(h["origin"] == "pdf" for h in hits[:-2])
    assert hits[:-2] == CENTRAL[:-2]                       # the two weakest library hits made room
    assert all(h["jurisdiction"] == "Maharashtra" for h in hits[-2:])
    assert notes and "Maharashtra" in notes[0]


def test_few_central_hits_keep_all(team):
    r, _ = team
    hits = r._with_state_store("rent law in Pune", "rent law in Pune", CENTRAL[:3], [])
    assert hits[:3] == CENTRAL[:3] and len(hits) == 5


def test_named_section_never_replaced():
    exact = [law_hit(i, 0.1, exact=True) for i in range(LAW_HITS)]
    assert researchers.merge_state_hits(exact, [state_hit(1)]) == exact
    some = [law_hit(0, 0.05, exact=True)] + [law_hit(i, 0.5) for i in range(1, LAW_HITS)]
    merged = researchers.merge_state_hits(some, [state_hit(1), state_hit(2)])
    assert merged[0]["exact_reference"] and len(merged) == LAW_HITS
    assert sum(h["origin"] == "state_store" for h in merged) == 2


def test_env_unset_feature_off(monkeypatch):
    monkeypatch.delenv("LEXCREW_STATE_STORE", raising=False)
    r = object.__new__(researchers.Researchers)
    r.state_store = researchers.StateStore()
    assert not r.state_store.enabled()
    monkeypatch.setattr(r.state_store, "search", lambda *a: pytest.fail("feature is off"))
    q = "Shop timings in Maharashtra"
    assert r._with_state_store(q, q, list(CENTRAL), []) == CENTRAL


def test_search_failure_switches_off(team, monkeypatch):
    r, _ = team

    def broken(question, rules):
        raise MemoryError("no room")
    monkeypatch.setattr(r.state_store, "search", broken)
    q = "Kerala rules on tree felling"
    assert r._with_state_store(q, q, list(CENTRAL), []) == CENTRAL
    assert not r.state_store.enabled()


def test_allowed_is_that_states_documents_of_the_asked_type(tmp_path, monkeypatch):
    import json
    from metadata_filters import MetadataFilter
    rows = [("c1", "Central", "act"), ("m1", "Maharashtra", "act"), ("m2", "Maharashtra", "rule"),
            ("m3", "Maharashtra", "circular"), ("m4", "Maharashtra", "judgment"), ("k1", "Karnataka", "rule")]
    f = tmp_path / "chunks.jsonl"
    f.write_text("\n".join(json.dumps({"chunk_id": i, "doc_id": i, "jurisdiction": j, "status": "in_force",
                                       "document_type": t}) for i, j, t in rows), encoding="utf-8")
    store = researchers.StateStore(folder=str(tmp_path))
    store._filter = MetadataFilter(f, corrections_file=None)
    assert store.allowed(place_rules("rules on shops in Mumbai")) == {"m1", "m2"}
    assert store.allowed(place_rules("shops in Maharashtra")) == {"m1", "m2", "m3"}


def test_place_rules():
    assert place_rules("set up a shop, pick up the goods")["states"] == set()
    assert place_rules("Is gambling legal in Goa?")["states"] == {"Goa"}
    assert place_rules("land law in UP")["states"] == {"Uttar Pradesh"}
    assert place_rules("tenancy in Pondicherry")["states"] == {"Puducherry"}
    assert place_rules("liquor permit in Daman")["states"] == {"Dadra and Nagar Haveli and Daman and Diu"}
    r = place_rules("notification on stamp duty in West Bengal")
    assert r["states"] == {"West Bengal"} and r["types"] == {"notification"}
