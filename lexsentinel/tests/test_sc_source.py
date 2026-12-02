"""The Supreme Court source (AWS Open Data copy): a simulated bucket, real parquet files built here."""
import io
import json
from datetime import date

import pytest

from lexsentinel import eye, store

pa = pytest.importorskip("pyarrow")
import pyarrow.parquet as pq                                                     # noqa: E402

from .conftest import UDE                                                         # noqa: E402

YEAR = date.today().year
HOST = "https://indian-supreme-court-judgments.s3.amazonaws.com"


def parquet(rows):
    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(rows), buffer)
    return buffer.getvalue()


def listing(etags):
    entries = "".join(f"<Contents><Key>metadata/parquet/year={y}/metadata.parquet</Key><LastModified>2026-11-01T00:00:00Z"
                      f"</LastModified><ETag>&quot;{e}&quot;</ETag><Size>1000</Size></Contents>" for y, e in etags.items())
    return f"<ListBucketResult>{entries}</ListBucketResult>".encode()


class Bucket:
    """Answers like the public bucket; records every request."""

    def __init__(self, etags, files):
        self.etags, self.files, self.asked = etags, files, []

    def __call__(self, url, timeout):
        self.asked.append(url)
        if "list-type=2" in url:
            return listing(self.etags)
        for year, data in self.files.items():
            if f"year={year}/" in url:
                if isinstance(data, Exception):
                    raise data
                return data
        raise ConnectionError("not found")


def current_year_rows():
    return [
        {"title": "NEW PARTY v. STATE OF KERALA", "cnr": "ESCR000000012026", "case_id": f"{YEAR} INSC 901",
         "decision_date": date(YEAR, 11, 20), "path": "a.pdf", "citation": None},
        {"title": "UDE SINGH & ORS. v. STATE OF HARYANA", "cnr": "CNR-HELD", "case_id": "2019 INSC 800",
         "decision_date": date(2019, 7, 25), "path": "b.pdf", "citation": None},
        {"title": "SOMEONE ELSE v. UNION OF INDIA", "cnr": "ESCR000000022026", "case_id": "2019 INSC 800",
         "decision_date": date(YEAR, 11, 21), "path": "c.pdf", "citation": None},
    ]


@pytest.fixture
def fast(monkeypatch):
    """No real waiting between simulated requests."""
    from lexsentinel.sources import base
    monkeypatch.setattr(base.time, "sleep", lambda s: None)


def test_new_held_and_conflicting_judgments(paths, fast):
    bucket = Bucket({YEAR: "e1", 2019: "old"}, {YEAR: parquet(current_year_rows())})
    result = eye.scan(paths, "sc_opendata", live_fetch=bucket)
    assert result["outcome"] == "finished" and result["observed"] == 3
    db = store.open_db(paths)
    rows = {r["item_id"]: dict(r) for r in db.execute("SELECT * FROM lexsentinel_source_items WHERE source='sc_opendata'")}
    db.close()
    assert rows["ESCR000000012026"]["classification"] == "new"
    assert rows["CNR-HELD"]["classification"] == "unchanged" and rows["CNR-HELD"]["library_doc"] == UDE   # matched by citation + names
    assert rows["ESCR000000022026"]["classification"] == "possible_duplicate"                            # citation of another judgment
    assert not any("year=2019" in url for url in bucket.asked)                   # a past year is not read on the first scan
    assert len(bucket.asked) == 2


def test_only_changed_years_are_read_again(paths, fast):
    files = {YEAR: parquet(current_year_rows()), 2019: parquet([])}
    eye.scan(paths, "sc_opendata", live_fetch=Bucket({YEAR: "e1", 2019: "old"}, files))
    same = Bucket({YEAR: "e1", 2019: "old"}, files)
    eye.scan(paths, "sc_opendata", live_fetch=same)
    assert not any("year=2019" in u for u in same.asked)                         # unchanged: not downloaded
    changed = Bucket({YEAR: "e1", 2019: "new-etag"}, files)
    eye.scan(paths, "sc_opendata", live_fetch=changed)
    assert any("year=2019" in u for u in changed.asked)                          # its file changed: read again
    db = store.open_db(paths)
    states = [json.loads(r[0]) for r in db.execute("SELECT done_pages FROM lexsentinel_source_scans WHERE source='sc_opendata' "
                                                   "ORDER BY scan_id")]
    db.close()
    assert states[-1] == {str(YEAR): "e1", "2019": "new-etag"}


def test_a_failed_year_is_recorded_and_the_rest_is_kept(paths, fast):
    bucket = Bucket({YEAR: "e1"}, {YEAR: ConnectionError("reset by peer")})
    result = eye.scan(paths, "sc_opendata", live_fetch=bucket)
    assert result["source_retrieval_failure"] == 1
    db = store.open_db(paths)
    row = db.execute("SELECT classification, evidence FROM lexsentinel_source_items WHERE source='sc_opendata'").fetchone()
    db.close()
    assert row[0] == "source_retrieval_failure" and "reset by peer" in row[1]


def test_only_the_buckets_own_host_is_used(paths, fast):
    def elsewhere(url, timeout):
        return listing({YEAR: "e1"}).replace(b"metadata/parquet", b"metadata/parquet")
    from lexsentinel.sources.base import LiveTransport, NotPermitted
    live = LiveTransport("sc_opendata", elsewhere)
    with pytest.raises(NotPermitted, match="not an official host"):
        live.get("https://example.com/metadata/parquet/x")
