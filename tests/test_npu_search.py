"""core/npu_search.py: the chatbot never breaks because of the NPU (offline; no NPU or model needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import npu_search  # noqa: E402


class FakeEmbedder:
    model_id, revision = "e5", "d128750597153bb5"

    class config:
        max_length = 512

    def __init__(self):
        self.unloaded = 0
        self.calls = 0

    def embed_query(self, text):
        self.calls += 1
        return [1.0, 0.0, 0.0]

    def unload(self):
        self.unloaded += 1


class Law:
    def __init__(self):
        self.embedder = FakeEmbedder()


def fake_npu(vector=(1.0, 0.0, 0.0), fail_at=None):
    class Npu:
        count = 0

        def __init__(self, *args):
            pass

        def embed(self, text):
            Npu.count += 1
            if fail_at is not None and Npu.count >= fail_at:
                raise RuntimeError("device lost")
            return list(vector)
    return Npu


def test_off_by_setting(monkeypatch):
    monkeypatch.setenv("LEXCREW_NPU_SEARCH", "0")
    law = Law()
    original = law.embedder.embed_query
    assert npu_search.apply(law) is False
    assert law.embedder.embed_query == original and law.embedder.unloaded == 0


def test_no_npu_keeps_original(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)

    def broken(*args):
        raise RuntimeError("no NPU found")
    monkeypatch.setattr(npu_search, "NpuE5", broken)
    law = Law()
    assert npu_search.apply(law) is False
    assert law.embedder.embed_query("x") == [1.0, 0.0, 0.0] and law.embedder.unloaded == 0


def test_disagreeing_npu_is_not_used(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)
    monkeypatch.setattr(npu_search, "NpuE5", fake_npu(vector=(0.0, 1.0, 0.0)))
    law = Law()
    assert npu_search.apply(law) is False
    assert law.embedder.unloaded == 0


def test_npu_used_and_gpu_model_freed(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)
    monkeypatch.setattr(npu_search, "NpuE5", fake_npu())
    law = Law()
    assert npu_search.apply(law) is True
    assert law.embedder.unloaded == 1
    before = law.embedder.calls
    assert law.embedder.embed_query("theft") == [1.0, 0.0, 0.0]
    assert law.embedder.calls == before                 # the original model was not asked
    assert npu_search.apply(law) is True and law.embedder.unloaded == 1     # second call changes nothing


def test_failure_at_question_time_falls_back(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)
    npu = fake_npu(fail_at=len(npu_search.CHECKS) + 1)                      # start-up checks pass, then it fails
    monkeypatch.setattr(npu_search, "NpuE5", npu)
    law = Law()
    assert npu_search.apply(law) is True
    before = law.embedder.calls
    for n in range(npu_search.MAX_FAILURES + 2):
        assert law.embedder.embed_query(f"q{n}") == [1.0, 0.0, 0.0]
    assert law.embedder.calls == before + npu_search.MAX_FAILURES + 2      # every one answered by the original
    assert npu.count == len(npu_search.CHECKS) + npu_search.MAX_FAILURES   # NPU no longer tried after 3 errors


def test_one_hiccup_does_not_switch_npu_off(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)
    calls = {"n": 0}

    class Npu:
        def __init__(self, *args):
            pass

        def embed(self, text):
            calls["n"] += 1
            if calls["n"] == len(npu_search.CHECKS) + 1:
                raise RuntimeError("busy")
            return [1.0, 0.0, 0.0]
    monkeypatch.setattr(npu_search, "NpuE5", Npu)
    law = Law()
    assert npu_search.apply(law) is True
    before = law.embedder.calls
    law.embedder.embed_query("a")                        # fails on the NPU, original answers
    law.embedder.embed_query("b")                        # NPU again
    assert law.embedder.calls == before + 1


def test_original_failure_is_raised(monkeypatch):
    monkeypatch.delenv("LEXCREW_NPU_SEARCH", raising=False)
    monkeypatch.setattr(npu_search, "NpuE5", fake_npu(fail_at=len(npu_search.CHECKS) + 1))
    import pytest

    class Breaking(FakeEmbedder):
        broken = False

        def embed_query(self, text):
            if self.broken:
                raise MemoryError("graphics card full")
            return super().embed_query(text)
    law = Law()
    law.embedder = Breaking()
    assert npu_search.apply(law) is True
    law.embedder.broken = True
    with pytest.raises(MemoryError):                     # researchers.py catches it; the error is not hidden
        law.embedder.embed_query("theft")
