"""Finding references in text, and writing them in one comparable form. No library needed."""
from lexsentinel import extract, normalize


def keys(text, lib=None, footnotes=None):
    found, stats = extract.find(text, footnotes, lib)
    return {f["key"]: f for f in found}, stats


def one(found, start):
    """The single reference whose key starts with `start`."""
    hits = [f for key, f in found.items() if key.startswith(start)]
    assert len(hits) == 1, (start, list(found))
    return hits[0]


def test_judgment_with_parallel_reports_is_one_reference():
    found, _ = keys("In Bachan Singh v. State of Punjab, (1980) 2 SCC 684 : AIR 1980 SC 898 it was held so.")
    assert list(found) == ["case|scc|1980|2||684|BACHAN SINGH~STATE PUNJAB"]        # the report, then this spelling of the parties
    detail = one(found, "case|scc|1980|2||684|")["detail"]
    assert detail["names"] == ["In Bachan Singh", "State of Punjab"]
    assert [c["key"] for c in detail["cites"]] == ["scc|1980|2||684", "air|1980|SC|898"]


def test_every_spelling_of_the_parties_is_kept_for_the_same_report():
    clean, _ = keys("State of A.P. v. Rayavarapu Punnayya, (1976) 4 SCC 382 was followed.")
    garbled, _ = keys("D State of A.P. v. Rayavarapu Pu1111ayya, (1976) 4 SCC 382 was cited.")
    assert list(clean) != list(garbled)                                              # two spellings, two forms ...
    assert all(k.startswith("case|scc|1976|4||382|") for k in list(clean) + list(garbled))      # ... of one report
    assert normalize.damaged("Rayavarapu Pu1111ayya") and not normalize.damaged("M/s. Sudarsan Trading Co.")


def test_two_judgments_in_a_row_are_not_merged():
    found, _ = keys("K Gopal Reddy v. State of Andhra Pradesh (1979) 1 SCC 365 : [1979] 2 SCR 265; "
                    "Chandrappa v. State of Karnataka (2007) 4 SCC 415 - relied on.")
    assert len(found) == 2
    assert one(found, "case|scr|1979|2|265|") and one(found, "case|scc|2007|4||415|")       # S.C.R. names a judgment best


def test_report_in_a_footnote_is_joined_to_the_names():
    found, _ = keys("as held in Ude Singh versus State of Haryana.[fn4] on abetment", footnotes={"4": "(2019) 17 SCC 301"})
    assert one(found, "case|scc|2019|17||301|")["detail"]["names"][0] == "Ude Singh"


def test_reports_standing_alone_and_other_courts():
    found, _ = keys("See [1978] 2 S.C.R. 621, 2019 INSC 123 and Ram v. Shyam AIR 1967 All 334; "
                    "Moonshee Buzloor Ruheem v. Shumsunnissa Begum (1867) 11 M.I.A. 551.")
    assert {"case|scr|1978|2|621|", "case|insc|2019|123|"} <= set(found)             # no names: the report alone
    assert normalize.court_of(one(found, "case|air|1967|ALL|334|")["detail"]["cites"]) == "hc"
    assert normalize.court_of(one(found, "case|foreign|1867|11|MIA|551|")["detail"]["cites"]) == "foreign"


def test_names_without_a_report_and_garbled_names_are_set_aside_not_stored():
    found, stats = keys("Ram Lal v. State of Punjab (supra) was cited. Ltd. C v. Venturetech Solutions (P) Ltd. (2000) was not.")
    assert not found
    assert stats["names_without_citation"] == 1 and stats["unreadable_names"] == 1


def test_acts_sections_and_what_names_nothing(lib):
    found, stats = keys("He was convicted under Section 302 of the Indian Penal Code. Section 5 of the Limitation Act, 1963 "
                        "applies. The said Act and Section 13 were noted. Subject to the provisions of this Act, the Code governs. "
                        "The Bombay Act and the Madras Act, 1959 were also read.", lib)
    assert "sec|limitation act|1963|5" in found
    assert any(k.startswith("sec|indian penal code") and k.endswith("|302") for k in found)
    assert found["sec|limitation act|1963|5"]["detail"]["section"] == "5"
    assert not any("provisions" in k or "bombay" in k or "madras" in k or k in ("act|code|", "act|act|") for k in found)
    assert stats["contextual"] >= 4


def test_stray_words_and_margin_letters_are_cleaned_from_act_names():
    clean = normalize.clean_hint
    assert clean("the F Insurance Act") == "Insurance Act"
    assert clean("Land A Acquisition Act") == "Land Acquisition Act"
    assert clean("Subject to the provisions of this Act") == "Act"
    assert clean("Act and the Indian Penal Code") == "Indian Penal Code"              # two names run together
    assert clean("Act-Evidence Act") == "Evidence Act"
    assert clean("Act') to the Income Tax Act") == "Income Tax Act"
    assert clean("Code of Criminal Procedure") == "Code of Criminal Procedure"        # one name: left alone
    assert clean("Indian Penal Code (Amendment) Act") == "Indian Penal Code (Amendment) Act"
    assert clean("Protection of Women from Domestic Violence Act") == "Protection of Women from Domestic Violence Act"
    assert clean("Income-tax Act") == "Income-tax Act"
    assert clean("N of the Industrial Disputes Act") == "Industrial Disputes Act"
    assert normalize.act_name("The Limitation Act, 1963") == "limitation act"


def test_constitution_rules_and_notifications():
    found, stats = keys("Articles 14, 19 and 21 of the Constitution. Article 113 of the Limitation Act is not of the Constitution. "
                        "Rule 3 of the Central Civil Services (Conduct) Rules, 1964; the Rules, 1964; "
                        "S.O. 1234(E) dated 12th June, 2019; G.S.R. 77(E).")
    assert {"art|14", "art|19", "art|21"} <= set(found) and "art|113" not in found
    assert "rule|central civil services conduct rules|1964" in found
    assert "notif|so|1234|2019" in found and "notif|gsr|77|" in found
    assert stats["articles_not_of_constitution"] == 1


def test_same_reference_twice_is_counted_not_repeated():
    findings = extract.Findings()
    for where in ("piece 1", "piece 2"):
        findings.add(where, "Maneka Gandhi v. Union of India, (1978) 1 SCC 248 was followed.")
    (key, kind, count, where, raw, detail), = findings.rows()
    assert (key, kind, count, where) == ("case|scc|1978|1||248|MANEKA GANDHI~UNION INDIA", "case", 2, "piece 1")


def test_party_names_agree_strictly_or_only_loosely():
    def sides(a, b):
        return normalize.side(a), normalize.side(b)

    title = normalize.title_sides("THE STATE OF PUNJAB v. GURMIT SINGH ANR ORS.")
    assert normalize.agree(sides("State of Punjab", "Gurmit Singh"), title)
    assert not normalize.agree(sides("State of Punjab", "Gurmeet Singh"), title)             # another spelling: not "is"
    assert normalize.agree(sides("State of Punjab", "Gurmeet Singh"), title, loose=True)     # but "looks like"
    assert not normalize.agree(sides("State of U.P.", "Ram Lal"), normalize.title_sides("STATE OF PUNJAB v. RAM SINGH"), loose=True)
    assert normalize.agree(sides("Bharat Sanchar Nigam Limited", "Bhurumal"), normalize.title_sides("B.S.N.L. v. BHURUMAL"))
    assert normalize.agree(sides("Coelho", "State of Tamilnadu"),
                           normalize.title_sides("I.R. COELHO (DEAD) BY LRS. v. THE STATE OF TAMIL NADU"))
    lic = normalize.title_sides("LIC OF INDIA AND ANR. v. CONSUMER EDUCATION AND RESEARCH CENTRE")
    assert not normalize.agree(sides("L.T.C and Anr.", "Consumer Education and Research Centre"), lic)            # never "is"
    assert normalize.agree(sides("L.T.C and Anr.", "Consumer Education and Research Centre"), lic, loose=True)   # "looks like"
    assert normalize.agree(sides("Kunhaya111111ed and Ors.", "State of Kera/a"),
                           normalize.title_sides("KUNHAYAMMED AND ORS v. STATE OF KERALA AND ANR."), loose=True)


def test_act_identity_is_words_and_year(lib):
    same = normalize.act_id(lib.hint_tokens("Indian Evidence Act"), 1872), normalize.act_id(lib.title_tokens("The Evidence Act, 1872"), 1872)
    assert same[0] == same[1]
    assert normalize.act_id(lib.hint_tokens("Companies Act"), 1956) != normalize.act_id(lib.hint_tokens("Companies Act"), 2013)
    assert normalize.shortened(lib, "T.A.D.A. Act") and normalize.shortened(lib, "TADA") and not normalize.shortened(lib, "Insurance Act")
    assert normalize.title_words(lib, "The Bombay Reorganisation Act, 1960") == normalize.hint_words(lib, "Bombay Re-organisation Act")
    assert normalize.title_words(lib, "The Income-tax Act, 1961") == normalize.hint_words(lib, "Income-tax Act")
    assert normalize.hint_words(lib, "Income Tax Act") == normalize.hint_words(lib, "Income-tax Act")
    assert normalize.title_words(lib, "The Co-operative Societies Act") == normalize.hint_words(lib, "Cooperative Societies Act")
    assert normalize.section("138-A") == normalize.section("138 a") == "138A"
