"""Runs the search model (e5-base, which turns a question into numbers) on the processor's NPU (Intel AI Boost).

Why: the graphics card is nearly full with the answer model; e5 on the NPU frees about 0.5 GB of it.
Only question vectors move. The reranker stays on the graphics card: on the NPU it was 20 times slower
(measured 2026-12-02: 8.5 s against 0.4 s for 30 passages). Passage vectors (index building) are not touched:
embed_passages / count_passage_tokens still use (and would reload) the original model on the graphics card.

Safe by design:
- Off with LEXCREW_NPU_SEARCH=0. On by default only when OpenVINO (vendor/openvino) and an NPU are present.
- At start the NPU vector is compared with the original for three test questions (short, and one over 128 tokens,
  so both fixed lengths are checked); below MIN_AGREEMENT cosine the NPU is not used and its files are set aside.
- An error at question time answers that question with the original model; after MAX_FAILURES errors in a row the
  NPU is switched off for the rest of the run.
- Checked 2026-12-02 on 119 benchmark questions: cosine 0.99997+, the same first Act and first judgment every time.

The converted model is kept in library/npu_models/ (rebuilt from the local Hugging Face copy when missing).
"""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor" / "openvino"
FOLDER = ROOT / "library" / "npu_models"
QUERY_PREFIX = "query: "                    # the same prefix legal_rag's E5Embedder adds
LENGTHS = (128, 512)                        # fixed shapes the NPU needs; a question is padded to the first that fits
MIN_AGREEMENT = 0.9995
MAX_FAILURES = 3
CHECKS = ("warm-up",
          "punishment for cheating under section 318 of the Bharatiya Nyaya Sanhita",
          "My neighbour built a wall on the common passage of our housing society, blocking access to my flat, and when "
          "I complained to the secretary he threatened me, then the society passed a resolution without notice to me "
          "imposing a penalty for parking, and the police refused to register my complaint about the threat, saying it "
          "is a civil matter; the builder has also not handed over the occupancy certificate even after five years, "
          "and the municipal corporation has issued a notice for unauthorised construction to all flat owners. "
          "What remedies do I have against the neighbour, the society, the police, the builder and the corporation?")

log = logging.getLogger("lexcrew.npu")


def wanted() -> bool:
    return os.environ.get("LEXCREW_NPU_SEARCH", "1").strip().lower() not in ("0", "off", "no", "false")


def _openvino():
    if VENDOR.is_dir() and str(VENDOR) not in sys.path:
        sys.path.append(str(VENDOR))        # appended, so nothing already installed is shadowed
    import openvino
    return openvino


def _say(message):
    log.warning(message)
    print(f"[NPU] {message}", file=sys.stderr)


class NpuE5:
    """e5 question vectors on the NPU: the same tokenizer, mean pooling and normalisation as sentence-transformers."""

    def __init__(self, model_id: str, revision: str, max_length: int = 512):
        ov = _openvino()
        self.core = ov.Core()
        if "NPU" not in self.core.available_devices:
            raise RuntimeError("no NPU found")
        from transformers import AutoTokenizer
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, revision=revision, local_files_only=True)
        self.max_length = max_length
        self.lengths = tuple(n for n in LENGTHS if n < max_length) + (max_length,)
        FOLDER.mkdir(parents=True, exist_ok=True)
        self.core.set_property({"CACHE_DIR": str(FOLDER / "cache")})
        self.xml = FOLDER / f"e5_{model_id.split('/')[-1]}_{revision[:12]}.xml"
        if not self.xml.exists():
            self._convert(model_id, revision, self.xml)
        self.compiled = {}
        self.lock = threading.Lock()

    @staticmethod
    def _convert(model_id, revision, xml):
        import openvino as ov
        from transformers import AutoModel, AutoTokenizer
        model = AutoModel.from_pretrained(model_id, revision=revision, local_files_only=True).eval()
        tokenizer = AutoTokenizer.from_pretrained(model_id, revision=revision, local_files_only=True)
        example = tokenizer(["warm-up"], padding="max_length", max_length=16, return_tensors="pt")
        converted = ov.convert_model(model, example_input={"input_ids": example["input_ids"],
                                                           "attention_mask": example["attention_mask"]})
        converted = ov.Model([converted.outputs[0]], converted.get_parameters())    # last_hidden_state only
        temp = xml.with_name(f"{xml.stem}.{os.getpid()}.partial.xml")               # unique per process
        ov.save_model(converted, str(temp))                                         # fp16 weights
        try:
            if xml.exists():                                    # another process finished first: keep its files
                return
            temp.with_suffix(".bin").replace(xml.with_suffix(".bin"))
            temp.replace(xml)
        finally:
            for leftover in (temp, temp.with_suffix(".bin")):
                try:
                    leftover.unlink()
                except OSError:
                    pass

    def set_aside(self):
        """Move the converted files out of the way so the next start rebuilds them."""
        for path in (self.xml, self.xml.with_suffix(".bin")):
            try:
                path.replace(path.with_name(path.name + ".rejected"))
            except OSError:
                pass

    def _model_for(self, length):
        if length not in self.compiled:
            model = self.core.read_model(str(self.xml))
            model.reshape({"input_ids": [1, length], "attention_mask": [1, length]})
            self.compiled[length] = self.core.compile_model(model, "NPU")
        return self.compiled[length]

    def embed(self, text: str):
        import numpy as np
        with self.lock:                     # the fast tokenizer is not safe to share between threads
            encoded = self.tokenizer([text], truncation=True, max_length=self.max_length, return_tensors="np")
            ids, mask = encoded["input_ids"], encoded["attention_mask"]
            length = next(n for n in self.lengths if ids.shape[1] <= n)
            pad = length - ids.shape[1]
            ids = np.pad(ids, ((0, 0), (0, pad)), constant_values=self.tokenizer.pad_token_id)
            mask = np.pad(mask, ((0, 0), (0, pad)), constant_values=0)
            hidden = self._model_for(length)({"input_ids": ids, "attention_mask": mask})[0]
        weights = mask[..., None].astype("float32")
        vector = (hidden * weights).sum(1)[0] / max(float(weights.sum()), 1.0)
        norm = float(np.linalg.norm(vector))
        if not norm or not np.isfinite(norm):
            raise RuntimeError("NPU returned an empty vector")
        return (vector / norm).astype("float32").tolist()


def _cosine(a, b):
    import numpy as np
    a, b = np.asarray(a, dtype="float32"), np.asarray(b, dtype="float32")
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def apply(law) -> bool:
    """Make law.embedder.embed_query run on the NPU. Returns True when it does. Call before anything copies
    law.embedder.embed_query (Researchers passes it to the judgment search)."""
    if not wanted():
        return False
    embedder = getattr(law, "embedder", None)
    if embedder is None or getattr(embedder, "_npu", None):
        return bool(embedder and embedder._npu)
    original = embedder.embed_query
    npu = None
    try:
        npu = NpuE5(embedder.model_id, embedder.revision, getattr(embedder.config, "max_length", 512))
        for text in CHECKS:
            agreement = _cosine(npu.embed(QUERY_PREFIX + text), original(text))
            if agreement < MIN_AGREEMENT:
                npu.set_aside()
                raise RuntimeError(f"NPU vectors differ from the original (cosine {agreement:.5f})")
    except Exception as error:                          # noqa: BLE001 - any failure keeps the original model
        _say(f"search model stays on the graphics card: {error}")
        return False

    state = {"failures": 0}

    def embed_query(text: str):
        if state["failures"] < MAX_FAILURES:
            try:
                vector = npu.embed(QUERY_PREFIX + text)
                state["failures"] = 0
                return vector
            except Exception as error:                  # noqa: BLE001
                state["failures"] += 1
                off = " - switched off for this run" if state["failures"] >= MAX_FAILURES else ""
                _say(f"NPU failed ({error}); this question uses the graphics card{off}")
        try:
            return original(text)                       # reloads e5 on the graphics card if it was unloaded
        except Exception as error:                      # noqa: BLE001
            _say(f"the original search model failed too: {error}")
            raise

    embedder.embed_query = embed_query
    embedder._npu = npu
    try:
        embedder.unload()                               # frees its graphics-card memory; reloads itself if needed
    except Exception:                                   # noqa: BLE001
        pass
    _say("search model (e5) runs on the NPU")
    return True
