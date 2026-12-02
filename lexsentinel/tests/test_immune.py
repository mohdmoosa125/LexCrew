"""The Immune System: treatment words become alerts with evidence; only a person records a judgment's standing."""
import sqlite3

import pytest

from lexsentinel import immune, store, team
from lexsentinel.collection import NotAllowed

from .conftest import BACHAN, add_case


@pytest.fixture
def treated(paths):
    library = sqlite3.connect(paths.judgments_db)
    add_case(library, "sc:2019_1_1_9_EN", "K v. L", "2019-02-02", None, "2019 INSC 77",
             ["We hold that Bachan Singh v. State of Punjab, (1980) 2 SCC 684 is no longer good law on this point."])
    add_case(library, "sc:2021_2_1_9_EN", "M v. N", "2021-03-03", None, "2021 INSC 88",
             ["The principle in Bachan Singh v. State of Punjab, (1980) 2 SCC 684 was relied upon by the High Court.",
              "In Ram v. Shyam, (1999) 2 SCC 10, the Court, overruling Gopal v. Hari, (1990) 1 SCC 5, held otherwise. "
              "That view has not been overruled."])
    library.commit()
    library.close()
    team.run(paths, workers=1)
    db = store.open_db(paths)
    yield db, paths
    db.close()


def test_treatment_words_become_alerts_with_evidence(treated):
    db, _ = treated
    alert = {a["library_doc"]: a for a in immune.alerts(db)}[BACHAN]
    assert alert["level"] == "single judgment" and alert["said_by"] == 1 and alert["first_said"] == 2019
    assert alert["treatments"] == {"not_good_law": 1, "followed": 1}
    assert alert["decision"] is None                                          # nothing is decided by the machine
    gopal = [a for a in immune.alerts(db) if a["authority"].startswith("scc|1990|1||5")]
    assert gopal and gopal[0]["treatments"] == {"overruled": 1}               # "overruling X" names X
    assert not any(a["authority"].startswith("scc|1999|2||10") for a in immune.alerts(db))   # "has not been overruled"


def test_impact_lists_who_relied_on_it_afterwards(treated):
    db, _ = treated
    found = immune.impact(db, BACHAN)
    assert [s["doc"] for s in found["said_by"]] == ["sc:2019_1_1_9_EN"] and found["said_since"] == 2019
    first = found["affected"][0]
    assert first["doc"] == "sc:2021_2_1_9_EN" and first["risk"] == "relied on it after it was said to be overruled"
    assert first["first_place"].startswith("piece ")                          # the passage the chatbot would retrieve
    assert any(a["risk"] == "cites it" for a in found["affected"])            # the 2020 judgment that only cites it


def test_only_a_person_records_a_standing_and_history_keeps_every_decision(treated):
    db, _ = treated
    authority = {a["library_doc"]: a for a in immune.alerts(db)}[BACHAN]["authority"]
    with pytest.raises(NotAllowed):
        immune.review(db, authority, "overruled", "ai:qwen2.5")
    with pytest.raises(NotAllowed):
        immune.review(db, authority, "probably bad", "Asha")
    immune.review(db, authority, "partly_overruled", "Asha", "2019-02-02", "only on sentencing")
    immune.review(db, authority, "not_overruled", "Ravi", note="a later larger bench restored it")
    lines = db.execute("SELECT actor, old, new FROM lexsentinel_history WHERE entity='precedent' ORDER BY id").fetchall()
    assert [tuple(r) for r in lines] == [("Asha", None, "partly_overruled"), ("Ravi", "partly_overruled", "not_overruled")]
    assert {a["library_doc"]: a for a in immune.alerts(db)}[BACHAN]["decision"]["status"] == "not_overruled"


def test_a_case_named_without_a_citation_is_linked_only_to_a_judgment_the_same_document_cites():
    """Puttaswamy (2017): "ADM Jabalpur must be and is accordingly overruled." names the case without citing it."""
    from lexsentinel import extract
    f = extract.Findings()
    f.add("piece 1", "In ADM Jabalpur v. Shivakant Shukla (1976) 2 SCC 521 : [1976] Suppl. SCR 172 the majority held otherwise.")
    f.add("piece 2", "The judgments of the majority in ADM Jabalpur are seriously flawed. ADM Jabalpur must be and is "
                     "accordingly overruled. This Court overruled it. Golak Nath must be overruled.")
    rows = {(k, t): w for k, t, _, w in f.treatment_rows()}
    assert rows == {("case|scr|1976|S|172|ADM JABALPUR~SHIVAKANT SHUKLA", "overruled"): "by name 'ADM JABALPUR': piece 2"}
    # "This Court" is not a case name; "Golak Nath" is not cited in this document, so nothing is linked to it


def test_a_supplementary_volume_does_not_end_the_sentence():
    from lexsentinel import extract
    _, _, treated = extract.find("Para 115 [1976] Suppl. SCR 172 overruled Para 118 [1977] 2 SCR 719 overruled",
                                 with_treatments=True)
    assert ("case|scr|1976|S|172|", "overruled") in treated and ("case|scr|1977|2|719|", "overruled") in treated


def test_the_case_that_did_the_overruling_is_not_flagged():
    """Found by hand-checking real alerts (2026-12-01): "Gian Kaur's case has overruled the view taken in P. Rathinam"
    flagged Gian Kaur; "the doctrine of prospective overruling in Bimlesh Tanwar" flagged Bimlesh Tanwar."""
    from lexsentinel import extract
    f = extract.Findings()
    f.add("p1", "See Gian Kaur v. State of Punjab (1996) 2 SCC 648 and P. Rathinam v. Union of India (1994) 3 SCC 394. "
                "Also Bimlesh Tanwar v. State of Haryana (2003) 5 SCC 604.")
    f.add("p2", "The Constitution Bench of this Court in Gian Kaur's case has overruled the view taken in P. Rathinam. "
                "This Court did not apply the doctrine of prospective overruling in Bimlesh Tanwar (supra) in express terms.")
    f.add("p3", "In Ram v. Shyam (1999) 2 SCC 10 this Court had overruled Gopal v. Hari (1990) 1 SCC 5.")
    flagged = {k.split("|")[-1] for k, t, _, _ in f.treatment_rows() if t == "overruled"}
    assert flagged == {"RATHINAM~UNION INDIA", "GOPAL~HARI"}


def test_an_overruled_objection_or_a_denial_flags_no_case():
    """Found on the real library (2026-12-01): "had overruled the preliminary objection ... relying upon X" flagged X."""
    from lexsentinel import extract
    for sentence in ("The Tribunal had overruled the preliminary objection raised by the appellant relying upon "
                     "Ram v. Shyam (1999) 2 SCC 10.",
                     "It cannot be deemed to have overruled the proposition laid down in Gopal v. Hari (1990) 1 SCC 5.",
                     "Gopal v. Hari (1990) 1 SCC 5 cannot be said to have been overruled."):
        assert not [t for t in extract.find(sentence, with_treatments=True)[2] if t[1] == "overruled"], sentence
    assert extract.find("The Court, overruling its earlier decision in Gopal v. Hari (1990) 1 SCC 5, held otherwise.",
                        with_treatments=True)[2] == [("case|scc|1990|1||5|GOPAL~HARI", "overruled")]
