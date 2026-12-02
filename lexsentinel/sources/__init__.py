"""Official-source adapters for the Eye. Each adapter turns what a source shows into Observations.

    base.py       Observation, the Transport rules (permission, rate limit, retries, timeouts), SourceAdapter
    indiacode.py  India Code (Legislative Department): saved pages only until permission is recorded
    sc_opendata.py  Supreme Court judgments, AWS Open Data copy (permitted, live)
    egazette.py   the Gazette of India: Gazette PDFs already downloaded (no live access: see source_policy.json)

Adding e-Gazette, the Supreme Court or a High Court means one more module with one SourceAdapter subclass,
listed in ADAPTERS; the coordinator (eye.py) does not change.
"""
from .indiacode import IndiaCode
from .egazette import EGazette
from .sc_opendata import ScOpenData

ADAPTERS = {IndiaCode.name: IndiaCode, ScOpenData.name: ScOpenData, EGazette.name: EGazette}
