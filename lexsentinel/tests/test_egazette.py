"""The Eye on the Gazette of India: read from Gazette PDFs already downloaded (no live access), and an amending Act
is checked against the library's copy of the Act it amends."""
import pytest

from lexsentinel import eye, store
from lexsentinel.sources.base import LiveTransport, NotPermitted
from lexsentinel.sources.egazette import EGazette, read_gazette

from .test_safety import make_pdf

# the first page of a real Gazette copy (CG-DL-E-29032025-262126), shortened
AMENDING = """REGISTERED NO. DL-(N)04/0007/2003-25
EXTRAORDINARY
PART II — Section 1
PUBLISHED BY AUTHORITY
No. 10] NEW DELHI, SATURDAY, MARCH 29, 2025/CHAITRA 8, 1947 (Saka)
CG-DL-E-29032025-262126
MINISTRY OF LAW AND JUSTICE (Legislative Department)
New Delhi, the 29th March, 2025
THE GAZETTE OF INDIA EXTRAORDINARY
THE MOTOR VEHICLES (AMENDMENT) ACT, 2025
No. 10 OF 2025
[29th March, 2025.]
An Act to amend the Motor Vehicles Act, 1988.
BE it enacted by Parliament in the Seventy-sixth Year of the Republic of India as follows:-
"""


def test_a_gazette_copy_is_read_for_what_it_prints():
    seen = read_gazette(AMENDING)
    assert seen["title"] == "The Motor Vehicles (Amendment) Act, 2025" and seen["act_number"] == "10 of 2025"
    assert seen["published"] == "29-03-2025" and seen["enacted"] == "29-03-2025"
    assert seen["gazette_id"] == "CG-DL-E-29032025-262126" and seen["amends"] == {"title": "Motor Vehicles Act", "year": 1988}
    assert read_gazette("THE GAZETTE OF INDIA  PART II — Section 3  notification") is None      # not an Act


def test_there_is_no_live_access(paths):
    with pytest.raises(NotPermitted):
        LiveTransport("egazette", fetch=lambda url, timeout: b"")          # the policy does not permit it
    with pytest.raises(NotPermitted):
        EGazette().observe(type("Live", (), {"live": True})())


def test_an_amending_act_flags_the_library_copy_it_does_not_reach(paths, tmp_path):
    folder = tmp_path / "gazettes"
    folder.mkdir()
    make_pdf(folder / "mv-amendment-2025.pdf", AMENDING)
    make_pdf(folder / "not-a-gazette.pdf", "Some other document with no Gazette header.")
    done = eye.scan(paths, "egazette", snapshots=folder)
    assert done["outcome"] == "finished" and done["observed"] == 1 and done["potential_amendment"] == 1
    db = store.open_db(paths)
    row = db.execute("SELECT classification, library_doc, evidence FROM lexsentinel_source_items WHERE source='egazette'").fetchone()
    assert row[0] == "potential_amendment" and row[1] == "act:The_Motor_Vehicles_Act,_1988_EN.pdf"
    assert "nowhere names Act 10 of 2025" in row[2]
    db.close()
    # the library's copy is replaced by one that lists the amending Act: the finding becomes "unchanged"
    make_pdf(paths.corpus_dir / "The_Motor_Vehicles_Act,_1988_EN.pdf",
             "The Motor Vehicles Act, 1988 AMENDING ACTS 1. The Motor Vehicles (Amendment) Act, 2025 (10 of 2025).")
    assert eye.scan(paths, "egazette", snapshots=folder)["unchanged"] == 1


def test_the_gazette_copy_of_a_held_act_is_not_a_sign_of_change(paths, tmp_path):
    """Found on the real archive (2026-12-01): 248 Acts were flagged only because the Gazette's copy (the Act as passed)
    is a different file from the library's consolidated copy."""
    folder = tmp_path / "gazettes"
    folder.mkdir()
    make_pdf(folder / "mv-act-1988.pdf", AMENDING.replace("THE MOTOR VEHICLES (AMENDMENT) ACT, 2025", "THE MOTOR VEHICLES ACT, 1988")
             .replace("No. 10 OF 2025", "No. 59 OF 1988").replace("An Act to amend the Motor Vehicles Act, 1988.", "An Act."))
    done = eye.scan(paths, "egazette", snapshots=folder)
    assert done["observed"] == 1 and done.get("unchanged") == 1 and not done.get("potential_amendment")
