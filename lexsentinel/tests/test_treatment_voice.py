"""Reader rules roots-8 (DECISIONS D53): a treatment word goes to the judgment it is about.

Passive and list forms ("X was overruled", "[2019] 5 SCR 579 – overruled") go to the case before the word;
active forms ("this Court overruled X", "Y overruled X") go to the case after it, never to Y. "Modified" counts only
in narrow forms; "cannot be treated as a binding precedent" is "not good law". Every sentence below is modelled on
one read in the real library on 2026-12-02 (the judgment is named in the comment)."""
import pytest

from lexsentinel import extract

STRONG = ("overruled", "partly_overruled", "not_good_law", "modified", "reversed")


def strong(text):
    return sorted((k, t) for k, t in extract.find(text, with_treatments=True)[2] if t in STRONG)


def last(key):
    return key.split("|")[-1]


# ---------------------------------------------------------------- active voice: the case after the word

@pytest.mark.parametrize("sentence, overruled", [
    # Asha Rani (2003): "this Court in Asha Rani ... overruled its earlier decision in Satpal Singh"
    ("As this Court in New India Assurance Co. Ltd. v. Asha Rani, [2003] 2 SCC 223 overruled its earlier decision in "
     "New India Assurance Co. v. Satpal Singh, [2000] 1 SCC 237 holding that the insurer is not liable.", "NEW INDIA ASSURANCE~SATPAL SINGH"),
    # Kesavananda Bharati (1973), read in a 1993 judgment
    ("Vide Kesavananda Bharti v. State of Kerala, [1973] Supp. SCR 1 decided by a Bench of 13-Judges which over-ruled the "
     "proposition of law propounded in Golak Nath v. State of Punjab, [1967] 2 SCR 762.", "GOLAK NATH~STATE PUNJAB"),
    # Supreme Court Bar Association (1998), read in a 2019 judgment
    ("A Constitution Bench of this Court in Supreme Court Bar Assn. v. Union of India, (1998) 4 SCC 409 overruled "
     "Vinay Chandra Mishra v. Union of India, (1995) 2 SCC 584 so as to hold otherwise.", "VINAY CHANDRA MISHRA~UNION INDIA"),
])
def test_active_voice_goes_to_the_case_after_the_word(sentence, overruled):
    assert [last(k) for k, t in strong(sentence) if t == "overruled"] == [overruled]


def test_active_voice_never_flags_the_case_that_did_the_overruling():
    # Standard Chartered Bank (2005) and R.C. Cooper (1970), read in later judgments
    for sentence in ("The Constitution Bench, by judgment (Standard Chartered Bank v. Directorate of Enforcement (2005) 4 SCC 530) "
                     "overruled the decision in Velliappa Textiles (supra) and sent these appeals back.",
                     "Thereafter, in R.C. Cooper v. Union of India, [1970] 3 SCR 530, per majority this Court overruled "
                     "Mangaldas and held otherwise.",
                     "His Holiness Kesavananda Bharati v. State of Kerala (1973) 4 SCC 225, which overruled the principles laid "
                     "down in Gokalnath's case (supra) and held that an amendment could not alter the basic structure.",
                     "In Ram v. Shyam (1999) 2 SCC 10, the Bench overruled the objection and proceeded."):
        assert not [k for k, t in strong(sentence) if "530" in k or "225" in k or "SHYAM" in k], sentence


def test_a_named_object_without_citation_is_kept_as_a_name():
    found = strong("Cooper v. Union of India, [1970] 3 SCR 530. Cooper in substance overruled Shantilal Mangaldas and "
                   "restored the old position.")
    assert found == [("name:MANGALDAS SHANTILAL", "overruled")]


# ---------------------------------------------------------------- passive and list forms: the case before the word

@pytest.mark.parametrize("sentence", [
    "The decision in Gopal v. Hari (1990) 1 SCC 5 has since been overruled.",
    "Reliance was placed on Gopal v. Hari (1990) 1 SCC 5, which was overruled by a larger Bench.",
    "Gopal v. Hari (1990) 1 SCC 5 stands overruled.",
    "Gopal v. Hari (1990) 1 SCC 5 – overruled.",
    "Case Law Reference (1990) 1 SCC 5 overruled Para 6",
    "The judgment in Gopal v. Hari (1990) 1 SCC 5 was partly overruled.",
    "We hold that Gopal v. Hari (1990) 1 SCC 5 is per incuriam.",
    "Gopal v. Hari (1990) 1 SCC 5 does not lay down the correct law.",
])
def test_passive_and_list_forms_go_to_the_case_before_the_word(sentence):
    found = strong(sentence)
    assert len(found) == 1 and found[0][0].startswith("case|scc|1990|1||5|"), (sentence, found)


def test_partly_overruled_is_not_also_overruled():
    assert [t for _, t in strong("Gopal v. Hari (1990) 1 SCC 5 was partly overruled.")] == ["partly_overruled"]


def test_a_relative_clause_after_the_citation_names_another_case():
    # Indore Development Authority (2020) and New India Assurance v. Asha Rani (2003), read in later judgments
    for sentence in ("In view of the Constitution Bench judgment in Indore Development Authority v. Manoharlal (2020) 8 SCC 129 "
                     "whereby earlier judgment of this Court in Pune Municipal Corporation & Anr.'s case (supra) was overruled, "
                     "the order is set aside.",
                     "In view of the decision in Asha Rani v. New India (2003) 2 SCC 223 wherein the earlier decision of this "
                     "Court in Satpal Singh was overruled, the claim fails."):
        assert not [k for k, _ in strong(sentence) if k.startswith("case|")], sentence


def test_the_reported_case_in_a_long_gap_is_not_flagged():
    # R.C. Cooper (1970), headnote of a 1993 judgment; Kesavananda Bharati, a 2019 judgment
    for sentence in ("In view of the decision of this Court in R.C. Cooper v. Union of India, (1970) 3 SCR 530 the minority view "
                     "must be regarded as correct and the majority view must be held to have been overruled.",
                     "In Kesavananda Bharati v. State of Kerala (1973) 4 SCC 225, the earlier view held by this Court in "
                     "Sajjan Singh v. State of Rajasthan 1965 AIR SC 845 was H 1104 SUPREME COURT REPORTS [2019] 15 S.C.R. A "
                     "overruled though some of the Judges were common."):
        assert not [k for k, _ in strong(sentence) if k.startswith("case|")], sentence


def test_a_list_of_other_treatments_does_not_pass_the_word_back():
    # Kedar Nath Singh (1962), case-law list of Subhash Kashinath Mahajan (2018)
    found = strong("[1962] Suppl. 2 SCR 769 followed Para 57 F (2012)1 GLR 499 overruled Para 63 [2012] 4 SCR 608 referred to")
    assert not [k for k, _ in found if "769" in k]


# ---------------------------------------------------------------- a case named without a citation

def test_by_name_only_when_the_name_is_what_the_words_are_about():
    # Gurbaksh Singh Sibbia (1980), read in Siddharam Satlingappa Mhetre (2010) and Dhanraj Aswani (2024)
    f = extract.Findings()
    f.add("p1", "Gurbaksh Singh Sibbia v. State of Punjab (1980) 2 SCC 565 is the leading case. "
                "Martin F. D'Souza v. Mohd. Ishfaq (2009) 3 SCC 1 was cited.")
    f.add("p2", "All these orders which are contrary to the clear law laid down in Sibbia's case (supra) are per incuriam. "
                "The intervening decisions curtailing the scope of Gurbaksh Singh Sibbia (supra) were per incuriam. "
                "He submitted that Martin F. D'Souza (supra) is per incuriam.")
    assert f.treatment_rows() == []
    f.add("p3", "This Court has declared that the judgment rendered in Martin F. D'Souza (supra) is per incuriam.")
    assert [(last(k), t) for k, t, _, _ in f.treatment_rows()] == [("MARTIN SOUZA~MOHD ISHFAQ", "not_good_law")]


# ---------------------------------------------------------------- "not a binding precedent"

@pytest.mark.parametrize("sentence", [
    # V. Kishan Rao (2010) on Martin F. D'Souza (2009), para 49
    "The general direction given in paragraph 106 in Martin v. Ishfaq (2009) 3 SCC 1 cannot be treated as a 0 binding "
    "precedent and those directions must be confined to the particular facts of that case.",
    "Martin v. Ishfaq (2009) 3 SCC 1 cannot be accepted as constituting a binding precedent.",
    "The order in Martin v. Ishfaq (2009) 3 SCC 1 is not a binding precedent.",
])
def test_not_a_binding_precedent_is_not_good_law(sentence):
    assert strong(sentence) == [("case|scc|2009|3||1|MARTIN~ISHFAQ", "not_good_law")]


def test_a_binding_precedent_is_not_flagged():
    for sentence in ("Martin v. Ishfaq (2009) 3 SCC 1 is a binding precedent.",
                     "Martin v. Ishfaq (2009) 3 SCC 1 can be treated as a binding precedent.",
                     "This concept of 'per incuriam' was explained in Martin v. Ishfaq (2009) 3 SCC 1.",
                     "Whether Martin v. Ishfaq (2009) 3 SCC 1 is per incuriam is the question referred."):
        assert strong(sentence) == [], sentence


# ---------------------------------------------------------------- "modified"

@pytest.mark.parametrize("sentence", [
    # Social Action Forum for Manav Adhikar (2018), headnote and para 42, on Rajesh Sharma (2017)
    "Matrimonial disputes – Directions issued in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 – Modification in – "
    "Amicus Curiae contended otherwise",
    "Case Law Reference [2017] 9 SCR 529 modified Para 9",
    "The directions issued in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 are modified as above.",
    "Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 stands modified to that extent.",
    "With the aforesaid modifications in the directions issued in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529, "
    "the writ petitions stand disposed of.",
    "This Court has modified the directions issued in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529.",
])
def test_modified_in_its_narrow_forms(sentence):
    found = strong(sentence)
    assert [t for _, t in found] == ["modified"] and found[0][0].startswith("case|scr|2017|9|529|"), (sentence, found)


def test_modified_is_kept_out_of_ordinary_orders():
    for sentence in ("The order of the High Court in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 is modified.",
                     "Following Rajesh Sharma v. State of U.P., [2017] 9 SCR 529, the sentence is modified to life imprisonment.",
                     "The judgment and order of the High Court is modified accordingly.",
                     "In Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 this Court modified the sentence.",
                     "This direction relating to settlement modified to the extent that the parties may approach the High Court."):
        assert strong(sentence) == [], sentence


def test_modified_by_name_links_to_the_cited_judgment():
    f = extract.Findings()
    f.add("piece 1", "Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 was referred.")
    f.add("piece 2", "With the aforesaid modifications in the directions issued in Rajesh Sharma (supra), the writ "
                     "petitions stand disposed of.")
    assert [(t, w) for _, t, _, w in f.treatment_rows()] == [("modified", "by name 'RAJESH SHARMA': piece 2")]


def test_modified_raises_an_alert_on_the_usual_levels():
    from lexsentinel import immune
    assert immune._level({"modified": {"d1": (1, "piece 1, para 42")}}) == ("single judgment", {"d1"})
    assert immune._level({"modified": {"d1": (1, "piece 1, headnote")}, "overruled": {"d2": (1, "piece 9")}})[0] == "strong"


def test_errors_found_in_the_first_hand_check_of_30_alerts():
    """2026-12-02 sample: a paragraph number read as a name; a firm's "Co. Ltd." read as a name; counsel's point and
    a High Court's view read as the Court's word."""
    assert not [k for k, _ in strong("[1964] 1 SCR 332 partly overruled Para3 [1970) 3 SCR 530 relied on Para3") if "530" in k]
    f = extract.Findings()
    f.add("p1", "Shaw Wallace & Co. Ltd. v. Workmen (1960) 1 SCC 5 and Hindustan Co. Ltd. v. Workmen (1961) 2 SCC 9.")
    f.add("p2", "The Tribunal followed its decision in the dispute of Shaw Wallace & Co. Ltd. which was reversed by this Court. "
                "He further pointed out that People's Union for Civil Liberties (supra) stood impliedly overruled.")
    assert f.treatment_rows() == []
    assert strong("The Division Bench of the High Court proceeded that the decision in Ratna v. Prabha (1977) 1 SCC 5 "
                  "was no longer good law.") == []


def test_errors_found_in_the_second_hand_check_of_30_alerts():
    """2026-12-02, second sample: the Bench's own judgment before "overruled;"; a party's submission; a case-law
    list heading read as the object of "held per incuriam"."""
    assert strong("A Constitution Bench in Union of India v. Raghubir Singh, [1989] 2 SCC 754, overruled; Bhag Singh v. "
                  "Union Territory of Chandigarh, [1985] 3 SCC 737.") == []
    assert strong("Shri Patwalia reiterated some of the submissions and added that Nagaraj v. Union of India (2006) 8 SCC 212 "
                  "is per incuriam.") == []
    assert strong("The counsel submitted that the decision in Sanjeev v. Deshpande (2014) 13 SCC 1 overruled the decision "
                  "in Rajesh v. Gupta (2006) 4 SCC 5.") == []
    found = strong("Mohd. Sukur Ali v. State of Assam (1996) 4 SCC 729 - held per incuriam Case Law Reference: "
                   "D 1971 (0) Suppl. SCR 133 stood approved Para 7")
    assert found == [("case|scc|1996|4||729|MOHD SUKUR ALI~STATE ASSAM", "not_good_law")]
    # passive still works with "this Court in"
    assert strong("The decision of this Court in Gopal v. Hari (1990) 1 SCC 5, overruled in Ram v. Shyam (1999) 2 SCC 10.") \
        == [("case|scc|1990|1||5|GOPAL~HARI", "overruled")]


def test_wrongly_decided_and_overruled_by_name():
    """Found among alerts the stricter rules dropped (2026-12-02): a true overruling was lost."""
    f = extract.Findings()
    f.add("p1", "Hemalatha v. State (2002) 3 SCC 5 was cited.")
    f.add("p2", "Hemalatha's case (supra) has therefore been wrongly decided and must therefore be overruled.")
    assert [(t, w) for _, t, _, w in f.treatment_rows()] == [("overruled", "by name 'HEMALATHA': p2")]


def test_errors_found_in_the_third_hand_check_of_30_alerts():
    """2026-12-02, third sample: a supposition is not a holding; "reversed by this Court" is about a lower decision."""
    for sentence in ("The next issue will be, assuming that the decision in Parmar v. Union (2012) 13 SCC 340 stands "
                     "overruled, whether the seniority changes.",
                     "Assuming without admitting that Ismail v. Union (1994) 6 SCC 360 is overruled, the result is the same.",
                     "The Tribunal relied on its earlier decision in PSI Data v. Collector (1996) 10 SCC 5, which has been "
                     "reversed by this Court."):
        assert strong(sentence) == [], sentence
    assert strong("PSI Data v. Collector (1996) 10 SCC 5 was reversed in review.") == [("case|scc|1996|10||5|PSI DATA~COLLECTOR", "reversed")]
