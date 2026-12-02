"""Scribe step 9 (2026-12-02): verified points are never dropped silently; leading cases are not cut; the law's
spelling is kept; an overruled judgment never leads. Fixtures are the real benchmark records (Step 6 runs:
lay_20261202-215001 L10/L11, dev_20261202-220449 D01/D03/D11). No Ollama."""
import answer_writer as aw


def pt(kind, source, notes=(), leading="", summary="a rule"):
    return {"summary": f"{summary} ({source})", "quote": f"quote of {source}", "source": source, "heading": "",
            "type": kind, "notes": list(notes), "leading_for": leading}


def checked(points):
    return {"points": points, "figures": []}


COARSE = "Paragraph number may be coarse; check the page."
OVERRULED = "LATER JUDGMENTS: State (NCT of Delhi) v. Navjot Sandhu (2005): later judgments say it was overruled."


def sources(facts):
    return [f["source"] for f in facts]


def test_L10_leading_case_kept_and_overruled_judgment_last():
    points = [pt("law", "The Constitution of India, 1950, section 20"),
              pt("case", "NAVJOT SANDHU (2005 INSC 333)", [OVERRULED, COARSE]),
              pt("case", "TOFAN SINGH (2020 INSC 620)", [COARSE]),
              pt("case", "NANDINI SATPATHY (1978 INSC 80)", [COARSE], leading="right to silence"),
              pt("case", "KATHI KALU OGHAD (1961 INSC 229)", [COARSE])]
    left = []
    got = sources(aw.facts_of(checked(points), left))
    assert "NANDINI SATPATHY (1978 INSC 80)" in got                      # was cut by the 2-judgment limit
    assert got[1] == "NANDINI SATPATHY (1978 INSC 80)"                   # the leading case comes first
    assert got[-1] == "NAVJOT SANDHU (2005 INSC 333)"                    # the overruled one comes last
    assert left == []


def test_D01_bachan_singh_kept_beside_two_act_points():
    points = [pt("law", "BNS, 2023, section 103"), pt("law", "BNS, 2023, section 103 group"),
              pt("case", "SATISH (2005 INSC 68) a"), pt("case", "SATISH (2005 INSC 68) b"),
              pt("case", "MUKESH (2017 INSC 450)"), pt("case", "BACHAN SINGH (1980 INSC 117)", leading="death penalty")]
    got = sources(aw.facts_of(checked(points)))
    assert "BACHAN SINGH (1980 INSC 117)" in got and len(got) == aw.MAX_POINTS
    assert got.index("BACHAN SINGH (1980 INSC 117)") == 2                # first judgment


def test_D11_indra_sarma_kept_beside_three_act_points():
    points = [pt("law", "PWDV 2005, section 18 a"), pt("law", "PWDV 2005, section 18 b"), pt("law", "PWDV 2005, section 3"),
              pt("case", "S. VANITHA (2020 INSC 701)"), pt("case", "INDRA SARMA (2013 INSC 786)")]
    assert "INDRA SARMA (2013 INSC 786)" in sources(aw.facts_of(checked(points)))


def test_D03_mapped_old_code_judgment_kept_beside_current_law():
    arnesh = pt("case", "ARNESH KUMAR (2014 INSC 463)",
                ["NOW: Section 498A of the Indian Penal Code, 1860 is now Section 85 of the Bharatiya Nyaya Sanhita",
                 COARSE], summary="Police should not arrest automatically for an offence under section 498A IPC")
    points = [pt("law", "BNS, section 85")] + [pt("law", f"BNSS, section 35 {i}") for i in range(4)] + [arnesh]
    assert "ARNESH KUMAR (2014 INSC 463)" in sources(aw.facts_of(checked(points)))


def test_unmapped_old_code_judgment_left_out_with_a_reason():
    old = pt("case", "OLD CASE", summary="under the Indian Penal Code")
    left = []
    assert sources(aw.facts_of(checked([pt("law", "BNS"), old]), left)) == ["BNS"]
    assert left == [{"source": "OLD CASE", "why": "it is about the old criminal codes, beside current law"}]


def test_points_over_the_limit_are_recorded_not_silently_dropped():
    points = [pt("law", f"law {i}") for i in range(6)] + [pt("case", f"case {i}") for i in range(3)]
    left = []
    used = aw.facts_of(checked(points), left)
    assert len(used) + len(left) == len(points)
    assert all("more than" in x["why"] for x in left)


def test_L11_statutory_spelling_kept():
    text = "If someone uses private defense in good faith, it is not an offense. Self-Defense Rights."
    assert aw.indian_spelling(text) == "If someone uses private defence in good faith, it is not an offence. " \
                                       "Self-Defence Rights."
    assert aw.indian_spelling("DEFENSES") == "DEFENCES"
    assert aw.indian_spelling("defenseless") == "defenseless"           # whole words only


def test_short_answer_never_borrows_from_an_overruled_judgment_when_another_fits():
    points = [{"text": "The law is based on the Miranda rule."}, {"text": "No accused person can be forced to "
                                                                          "be a witness against himself."}]
    assert aw.best_point(points, [0.97, 0.94], [True, True], [True, False]) == 1
    assert aw.best_point(points, [None, None], [True, True], [True, False]) == 1
    assert aw.best_point(points, [0.97, 0.94], [True, True]) == 0           # unchanged without the mark
    assert aw.best_point(points[:1], [0.97], [True], [True]) == 0           # the only one still serves
