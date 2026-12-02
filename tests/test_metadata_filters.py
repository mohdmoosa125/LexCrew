"""The owner's metadata filter (agents/lexscan/metadata_filters.py) with the reviewed jurisdiction corrections.
Offline: a small fake chunk file and correction file, no models, no real store."""
import json

import pytest

import metadata_filters
from metadata_filters import MetadataFilter

CHUNKS = [
    # the Madras District Police Act: the store says Central, it governs Tamil Nadu (corrected by doc_id)
    {"chunk_id": "mad1", "doc_id": "docMadras", "jurisdiction": "Central", "status": "in_force", "document_type": "act"},
    {"chunk_id": "mad2", "doc_id": "docMadras", "jurisdiction": "Central", "status": "in_force", "document_type": "act"},
    {"chunk_id": "bns", "doc_id": "docBNS", "jurisdiction": "Central", "status": "in_force", "document_type": "act"},
    {"chunk_id": "ipc", "doc_id": "docIPC", "jurisdiction": "Central", "status": "repealed", "document_type": "act"},
    {"chunk_id": "kar", "doc_id": "docKar", "jurisdiction": "Karnataka", "status": "in_force", "document_type": "act"},
    {"chunk_id": "rule", "doc_id": "docRule", "jurisdiction": "Central", "status": "in_force", "document_type": "rule"},
    {"chunk_id": "circ", "doc_id": "docCirc", "jurisdiction": "Central", "status": "in_force", "document_type": "circular"},
    {"chunk_id": "judg", "doc_id": "docJ", "jurisdiction": "Central", "status": "decided", "document_type": "judgment"},
]


@pytest.fixture
def make(tmp_path, monkeypatch):
    chunk_file = tmp_path / "chunks.jsonl"
    chunk_file.write_text("\n".join(json.dumps(c) for c in CHUNKS) + "\n", encoding="utf-8")
    corr = tmp_path / "corrections.json"
    corr.write_text(json.dumps({"corrections": {"docMadras": "Tamil Nadu"}}), encoding="utf-8")

    def _make(central_default=True):
        monkeypatch.setenv("CENTRAL_DEFAULT", "1" if central_default else "0")
        return MetadataFilter(chunk_file, corrections_file=corr)
    return _make


def kept(f, question, **kw):
    return f.filter_ids([c["chunk_id"] for c in CHUNKS] + ["unknown"], question, **kw)[0]


def test_correction_is_a_side_table_only(make):
    f = make()
    assert f.table["mad1"][0] == "Tamil Nadu" and f.table["mad2"][0] == "Tamil Nadu"   # every chunk of the document
    assert f.table["bns"][0] == "Central"
    assert "Tamil Nadu" in f.states
    assert CHUNKS[0]["jurisdiction"] == "Central"                                     # the record itself untouched


def test_central_question_drops_corrected_madras_act(make):
    ids = kept(make(), "What is the punishment for theft?")
    assert "mad1" not in ids and "mad2" not in ids and "kar" not in ids
    assert "bns" in ids


def test_tamil_nadu_question_keeps_it(make):
    ids = kept(make(), "Police powers in Tamil Nadu to arrest without warrant")
    assert {"mad1", "mad2", "bns"} <= set(ids)
    assert "kar" not in ids
    assert {"mad1", "mad2"} <= set(kept(make(), "powers of police in Chennai"))


def test_central_default_off_keeps_it(make):
    ids = kept(make(central_default=False), "What is the punishment for theft?")
    assert {"mad1", "mad2", "kar", "bns"} <= set(ids)


def test_chunk_with_no_metadata_passes(make):
    f = make()
    assert "unknown" in kept(f, "What is the punishment for theft?")
    assert "unknown" in kept(f, "rules on theft in Tamil Nadu")


def test_repealed_dropped_unless_old_law(make):
    f = make()
    assert "ipc" not in kept(f, "punishment for cheating")
    assert "ipc" in kept(f, "punishment for cheating under the IPC")
    assert "ipc" in kept(f, "punishment for cheating", old_codes_apply=True)


def test_type_words_narrow_to_type_plus_acts(make):
    ids = kept(make(), "Which rules govern this?")
    assert "rule" in ids and "bns" in ids
    assert "circ" not in ids
    ids = kept(make(), "Is there a circular on this?")
    assert "circ" in ids and "rule" not in ids and "bns" in ids


def test_judgments_never_mix_in(make):
    assert "judg" not in kept(make(), "What is the punishment for theft?")


def test_missing_corrections_file_means_none(tmp_path):
    assert metadata_filters.load_corrections(tmp_path / "absent.json") == {}


def test_project_corrections_file_is_valid():
    corr = metadata_filters.load_corrections()
    assert len(corr) > 500
    assert all(v != "Central" for v in corr.values())
