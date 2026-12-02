"""A tiny law library with the same layout as the real one, built fresh for each test in a temp folder.

    "C:/RAG System/.venv/Scripts/python.exe" -B -m pytest lexsentinel/tests -q -p no:cacheprovider

Needs neither Ollama nor the real 5 GB library. It does need the chatbot's own Python (for legal_rag).
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import sqlite3

import pytest

pytest.importorskip("legal_rag")
from legal_rag.shared.models import Chunk          # noqa: E402

from lexsentinel import config                     # noqa: E402

HASH = "testhash0001"
BACHAN, UDE, CITING, OLD_DOC = "sc:1980_3_100_150_EN", "sc:2019_9_1_20_EN", "sc:2020_5_1_30_EN", "sc:1970_1_1_9_EN"
OLDER_DOC, PUNNAYYA = "sc:1965_1_1_9_EN", "sc:1977_1_601_615_EN"
PIECES = {
    BACHAN: ["BACHAN SINGH v. STATE OF PUNJAB (1980) was heard by five judges. The sentence was upheld."],
    UDE: ["The appeal concerns abetment of suicide under Section 306 IPC. Rule 3 of the Central Civil Services (Conduct) "
          "Rules, 1964 was noted. State of A.P. v. Rayavarapu Punnayya, (1976) 4 SCC 382 was followed."],
    CITING: [
        "In Bachan Singh v. State of Punjab, (1980) 2 SCC 684 : AIR 1980 SC 898 this Court upheld the death penalty under "
        "Section 302 of the Indian Penal Code. Article 21 of the Constitution was considered.",
        "Similar view was taken in Ude Singh versus State of Haryana.[fn4] on abetment.",
        "Reliance was placed on Kalyan Chandra Sarkar v. Rajesh Ranjan, (2004) 7 SCC 528 and on Ram v. Shyam, AIR 1967 All 334. "
        "See also (1999) 5 SCC 77.",
        "Under Section 5 of the Limitation Act, 1963 the delay was condoned; Section 99 of the Limitation Act, 1963 does not exist. "
        "Rule 3 of the Central Civil Services (Conduct) Rules, 1964 and S.O. 1234(E) dated 12th June, 2019 were cited.",
        "In Ram Singh v. State of Punjab, (1995) 3 SCC 10 it was held otherwise.",
        "The view in State of Punjab v. Gurmeet Singh, (1996) 2 SCC 384 was followed. The said Act and Section 13 were noted.",
        "D State of A.P. v. Rayavarapu Pu1111ayya, (1976) 4 SCC 382 was cited, and Xyz Pu1111ay v. State of Goa, (2001) 3 SCC 99. "
        "The Kerala Fisheries Act, 1955 was noted, with the Disputes Act, 1947 and the Industrial Disputes Act, 1947.",
        "Section 12A of the Commercial Courts, Commercial Division and Commercial Appellate Division of High Courts Act, 2015 applies. "
        "See Anmol v. Union of India, 2025 INSC 256 and Transmission Corporation of A.P. Ltd. v. Rain Calcining Ltd., (2021) 13 SCC 674.",
    ],
    OLD_DOC: ["Under section 10 of the Companies Act the company was wound up."],
    OLDER_DOC: ["Winding up was ordered under section 433 of the Companies Act. The Industrial Disputes Act, 1947 did not apply."],
}
FOOTNOTES = {(CITING, 2): {"4": "(2019) 17 SCC 301"}}
CASES = [
    (BACHAN, "BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC.", "1980-05-09", "[1983] 1 S.C.R. 145", "1980 INSC 111"),
    (UDE, "UDE SINGH & ORS. v. STATE OF HARYANA", "2019-07-25", None, "2019 INSC 800"),
    (CITING, "A LTD. v. B LTD.", "2020-03-03", None, "2020 INSC 300"),
    (OLD_DOC, "C LTD. v. OFFICIAL LIQUIDATOR", "1970-02-02", "[1970] 1 S.C.R. 1", "1970 INSC 20"),
    ("sc:1995_1_1_5_EN", "RAM SINGH v. STATE OF PUNJAB", "1995-01-10", None, "1995 INSC 5"),
    ("sc:1995_2_1_5_EN", "RAM SINGH v. STATE OF PUNJAB", "1995-06-10", None, "1995 INSC 9"),
    ("sc:1996_1_532_556_EN", "THE STATE OF PUNJAB v. GURMIT SINGH ANR ORS.", "1996-01-16", None, "1996 INSC 44"),
    (OLDER_DOC, "D LTD. v. REGISTRAR OF COMPANIES", "1965-04-04", "[1965] 1 S.C.R. 1", "1965 INSC 60"),
    (PUNNAYYA, "STATE OF ANDHRA PRADESH v. RAYAVARAPU PUNNAYYA & ANOTHER", "1976-09-15", None, "1976 INSC 210"),
    ("sc:2025_2_1142_1173_EN", "ANMOL v. UNION OF INDIA & ORS.", "2025-02-21", None, "2025 INSC 256"),
    ("sc:2025_2_1785_1789_EN", "THE STATE OF CHATTISGARH v. ASHOK BHOI ETC.", "2025-02-27", None, "2025 INSC 256"),
    ("sc:2019_17_474_526_EN", "TRANSMISSION CORPORATION OF ANDHRA PRADESH LIMITED v. M/S RAIN CALCINING LIMITED", "2019-11-29", None, "2019 INSC 1300"),
]
ACTS = [("Limitation_Act_1963_EN.pdf", "The Limitation Act, 1963", 1963, ["3", "5"]),
        ("Companies_Act_2013_EN.pdf", "The Companies Act, 2013", 2013, ["2"]),
        ("Commercial_Courts_Act_2015_EN.pdf", "The Commercial Courts Act, 2015", 2015, ["2", "12A"]),
        ("The_Motor_Vehicles_Act,_1988_EN.pdf", "The Motor Vehicles Act, 1988", 1988, ["1"]),
        ("The_Bankers'_Books_Evidence_Act,_1891_EN.pdf", "The Bankers' Books Evidence Act, 1891", 1891, ["1"])]


def build_library(root):
    """Write the three stores under `root` and return the Paths that point at them."""
    db = sqlite3.connect(root / "judgments.db")
    db.executescript("""CREATE TABLE cases (case_id TEXT PRIMARY KEY, court_level TEXT, year INT, data TEXT);
                        CREATE TABLE chunks (id INTEGER PRIMARY KEY, case_id TEXT, court_text INT, data TEXT);
                        CREATE TABLE bundles (name TEXT PRIMARY KEY, chunks INT, finished TEXT);""")
    for case_id, title, date, report, neutral in CASES:
        add_case(db, case_id, title, date, report, neutral, PIECES.get(case_id, ["Nothing is cited here."]))
    db.execute("INSERT INTO bundles VALUES('sc_1980', 1, 'yes')")
    db.commit()
    db.close()
    acts = root / "data_v2"
    (acts / "documents").mkdir(parents=True)
    (acts / "chunks" / HASH).mkdir(parents=True)
    (acts / "manifest.json").write_text('{"corpus_snapshot": "2026-06-01"}', encoding="utf-8")   # when the copies were taken
    with open(acts / "documents" / "documents.jsonl", "w", encoding="utf-8") as docs, \
            open(acts / "chunks" / HASH / "chunks.jsonl", "w", encoding="utf-8") as chunks:
        for file, title, year, sections in ACTS:
            docs.write(json.dumps({"source_file": file, "sha256": f"sha-{file}", "document_type": "act",
                                   "act_title": title, "act_year": year, "status": "ok"}) + "\n")
            for n, section in enumerate(sections):
                chunks.write(Chunk(chunk_id=f"{file}::{n}", source_file=file, document_type="act", act_title=title,
                                   act_year=year, section_no=section, provision_path=f"{title} > Section {section}",
                                   page_start=1, page_end=1, heading_context=title, schema_version="1.0.0", chunker_hash=HASH,
                                   text=f"{section}. This Act may be called {title}.").model_dump_json() + "\n")
    old = root / "judgments_all"
    old.mkdir()
    with open(old / "cases.jsonl", "w", encoding="utf-8") as out:
        out.write(json.dumps({"case_id": "2019 INSC 800", "neutral_citation": "2019 INSC 800", "date": "2019-07-25",
                              "title": "UDE SINGH & ORS. v. STATE OF HARYANA", "paragraphs": 1, "pages": 1}) + "\n")
        out.write(json.dumps({"case_id": "2026 INSC 7", "neutral_citation": "2026 INSC 7", "date": "2026-02-01",
                              "title": "X LTD. v. Y LTD.", "paragraphs": 1, "pages": 2}) + "\n")
        out.write("{ this line is damaged\n")
    with open(old / "paragraphs.jsonl", "w", encoding="utf-8") as out:
        out.write(json.dumps({"case_id": "2026 INSC 7", "paragraph": 1, "page_start": 1, "footnotes": {},
                              "text": "We follow 2019 INSC 800 on this point."}) + "\n")
    (root / "corpus").mkdir()
    (root / "pdfs").mkdir()
    return config.Paths(acts_dir=acts, corpus_dir=root / "corpus", judgments_db=root / "judgments.db",
                        old_judgments=old, judgment_pdfs=root / "pdfs", chunker_hash=HASH)


def add_case(db, case_id, title, date, report, neutral, pieces):
    """What the library's own ingestion would write for one judgment."""
    db.execute("INSERT INTO cases VALUES(?,?,?,?)", (case_id, "Supreme Court", int(date[:4]), json.dumps(
        {"case_id": case_id, "title": title, "date": date, "report_citation": report, "neutral_citation": neutral,
         "year": int(date[:4]), "words": 100})))
    for number, text in enumerate(pieces, 1):
        db.execute("INSERT INTO chunks(case_id, court_text, data) VALUES(?,?,?)", (case_id, 1, json.dumps(
            {"case_id": case_id, "text": text, "paragraph": number, "page_start": 1,
             "footnotes": FOOTNOTES.get((case_id, number), {})})))


@pytest.fixture
def paths(tmp_path):
    return build_library(tmp_path)


@pytest.fixture
def lib():
    config.use_law_project(config.Paths())
    return config.pattern_library()
