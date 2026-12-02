"""Supreme Court of India judgments, through the AWS Open Data copy (s3://indian-supreme-court-judgments).

Why this source may be read automatically: it is published for programmatic use on the AWS Registry of Open Data
(https://registry.opendata.aws/indian-supreme-court-judgments/), licence CC-BY-4.0, no account needed. The library's
judgments were built from it (judgments_aws/fetch.py). It is a third-party copy of the court's PDFs: a finding
here is a discovery; for a judgment to be relied on, its text is checked against sci.gov.in (the Verifier).

How it works (few, small requests):
  1. list metadata/parquet/ : one file per year, with size, ETag and last-modified date (change detection);
  2. for the current year and any year whose file changed since the last scan, read that year's case details
     (a few hundred KB of parquet) and turn each judgment into an Observation keyed by its CNR.
The judgment PDFs (tar bundles, gigabytes) are never downloaded here.
"""
from __future__ import annotations

import io
import json
import re
from datetime import date

from .base import Observation, SourceAdapter

BUCKET = "indian-supreme-court-judgments"
HOST = f"{BUCKET}.s3.amazonaws.com"
LISTING = f"https://{HOST}/?list-type=2&prefix=metadata/parquet/&max-keys=1000"
ENTRY = re.compile(r"<Contents>.*?<Key>(?P<key>[^<]+)</Key>.*?<LastModified>(?P<modified>[^<]+)</LastModified>"
                   r".*?<ETag>(?P<etag>[^<]+)</ETag>.*?<Size>(?P<size>\d+)</Size>.*?</Contents>", re.S)
YEAR = re.compile(r"year=(\d{4})")


def clean(value):
    text = " ".join(str(value or "").split())
    return text if text and text.lower() not in ("none", "nan", "null") else None


def judgments_in(parquet_bytes, year, file_url):
    """One Observation per judgment in a year's case-details file (same columns as judgments_aws/process.py)."""
    import pyarrow.parquet as pq
    table = pq.read_table(io.BytesIO(parquet_bytes))
    wanted = [c for c in ("title", "petitioner", "respondent", "case_id", "cnr", "decision_date", "path", "citation")
              if c in table.column_names]
    out = []
    for row in table.select(wanted).to_pylist():
        cnr = clean(row.get("cnr"))
        neutral = clean(row.get("case_id"))
        neutral = neutral if neutral and "INSC" in neutral else None
        title = clean(row.get("title"))
        if title:
            title = re.sub(r"\s+versus\s+", " v. ", title, flags=re.IGNORECASE)
        elif row.get("petitioner") and row.get("respondent"):
            title = f"{clean(row['petitioner'])} v. {clean(row['respondent'])}"
        decided = row.get("decision_date")
        decided = decided.isoformat()[:10] if isinstance(decided, date) else clean(decided)
        key = cnr or neutral or clean(row.get("path"))
        if not key:
            continue
        out.append(Observation("sc_opendata", key, "judgment", title, act_number=neutral, year=year, enacted=decided,
                               url=file_url, evidence={"pages": [{"page": f"year={year}.parquet", "url": file_url}],
                                                       "neutral_citation": neutral, "cnr": cnr,
                                                       "report_citation": clean(row.get("citation"))}))
    return out


class ScOpenData(SourceAdapter):
    name = "sc_opendata"
    official_hosts = (HOST,)

    def __init__(self, previous_state=None, today=None):
        """previous_state: {year: etag} (JSON) from the last finished scan."""
        self.previous = json.loads(previous_state) if previous_state else {}
        self.today = today or date.today()
        self.files = {}

    def observe(self, transport):
        problems = []
        if not getattr(transport, "live", False):
            return [], ["sc_opendata reads the public bucket directly; saved pages are not used"]
        listing = transport.get(LISTING)
        listing = listing.decode("utf-8", "replace") if isinstance(listing, bytes) else listing
        for m in ENTRY.finditer(listing):
            year = YEAR.search(m["key"])
            if year and m["key"].endswith(".parquet"):
                self.files[int(year[1])] = {"key": m["key"], "etag": m["etag"].replace("&quot;", "").strip('"'), "size": int(m["size"]),
                                            "modified": m["modified"]}
        if not self.files:
            return [], ["the bucket listing showed no case-details files (layout changed?)"]
        observations = []
        for year in sorted(self.files):
            info = self.files[year]
            changed = str(year) in self.previous and self.previous[str(year)] != info["etag"]
            if year != self.today.year and not changed:
                continue                                     # past years are read only when their file changed
            file_url = f"https://{HOST}/{info['key']}"
            try:
                data = transport.get(file_url)
                observations += judgments_in(data if isinstance(data, bytes) else data.encode("latin-1"), year, file_url)
            except Exception as error:
                problems.append(f"year={year}: could not be read: {error!r}")
        return observations, problems

    def file_state(self):
        return json.dumps({str(y): f["etag"] for y, f in self.files.items()})
