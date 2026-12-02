"""Can a bad rewrite get through the Answer Writer's check? Needs Ollama.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_answer_writer.py

The model is replaced by planted sentences, so this tests the checking, not the writing.
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import sys

from answer_writer import broken, plain_references, tidy

SCHOOL = ("Any person, being in-charge of any company or an institution (by whatever name called) who fails to report "
          "the commission of an offence under sub-section (1) of section 19 in respect of a subordinate under his "
          "control, shall be punished with imprisonment for a term which may extend to one year and with fine.")
THEFT = ("Whoever commits theft shall be punished with imprisonment of either description for a term which may extend to "
         "three years, or with fine, or with both and in case of second or subsequent conviction of any person under this "
         "section, he shall be punished with rigorous imprisonment for a term which shall not be less than one year but "
         "which may extend to five years and with fine")
FIR = ("Any person aggrieved by a refusal on the part of an officer in charge of a police station to record the "
       "information may send the substance of such information, in writing and by post, to the Superintendent of Police "
       "concerned who, if satisfied that such information discloses the commission of a cognizable offence, shall either "
       "investigate the case himself or direct an investigation, failing which such aggrieved person may make an "
       "application to the Magistrate.")

# (fact, rewrite, should it be accepted?)
CASES = [
    (SCHOOL, "School staff in-charge may be liable if they fail to report such an offence committed against a subordinate.", False),
    (SCHOOL, "Only the person in charge of a school can be punished for not reporting.", False),
    (SCHOOL, "Staff who fail to report may be imprisoned for up to one year and fined.", False),
    (SCHOOL, "A person in charge of an institution who does not report an offence concerning someone working under them can get up to one year in prison and a fine.", True),
    (THEFT, "Theft can be punished with up to three years in prison, a fine, or both.", True),
    (THEFT, "A repeat offender faces at least one year and up to five years of rigorous imprisonment, with a fine.", True),
    (THEFT, "A first-time thief must be sent to prison for three years.", False),
    (THEFT, "A repeat offender may avoid prison by paying a fine.", False),
    (THEFT, "Theft is punished with up to seven years in prison.", False),
    (FIR, "If the police refuse to record your information, you can send it in writing by post to the Superintendent of Police.", True),
    (FIR, "The Superintendent of Police must register a case as soon as you write to them.", False),
    (FIR, "You can go straight to the Magistrate without writing to anyone first.", False),
    (FIR, "If that fails, you can make an application to the Magistrate.", True),
    (FIR, "Under section 156 you can also complain online.", False),
    ("Any person who fails to report an offence under this law may be punished with imprisonment which may extend to six months or with fine or with both.",
     "Any person who does not report a crime may be punished with up to six months in jail, a fine, or both.", False),
    ("Any person who fails to report an offence under this law may be punished with imprisonment which may extend to six months or with fine or with both.",
     "Any person who does not report an offence under this law can get up to six months in jail, a fine, or both.", True),
    ("The drawer fails to make the payment within fifteen days of the receipt of the said notice.",
     "The person who wrote the cheque does not pay within 15 days of getting the notice.", True),
]


# (legal wording, what the plain wording must say)  -  code only, no model
REFERENCES = [
    ("an offence under section 64, section 65 or section 124 of the Bharatiya Nyaya Sanhita, 2023",
     "an offence under certain listed legal provisions"),
    ("a complaint under section 138 of the Negotiable Instruments Act, 1881", "a complaint under a particular legal provision"),
    ("an offence under sub-section (1) of section 19", "an offence under this law"),
    ("the officer referred to in section 5", "the officer referred to under this law"),
]


def check_references():
    for legal, wanted in REFERENCES:
        got = plain_references(legal)
        assert got == wanted, f"{legal!r} became {got!r}, wanted {wanted!r}"
    fact = tidy("Provided that if the information is given by the woman against whom an offence under section 64 or "
                "section 65 of the Bharatiya Nyaya Sanhita, 2023 is alleged, such information shall be recorded by a woman officer")
    material = [{"text": fact, "quote": fact, "source": "the section"}]
    assert broken("If an offence under this law is alleged, a woman officer records it.", material), "widened to 'this law'"
    assert broken("A woman who reports a crime has it recorded by a woman officer.", material), "widened to any crime"
    print(f"references: {len(REFERENCES)} of {len(REFERENCES)} worded correctly, widened rewrites rejected")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    check_references()
    through = kept = 0
    for fact, sentence, good in CASES:
        why = broken(sentence, [{"text": fact, "quote": fact, "source": "the section"}])
        through += not why and not good
        kept += not why and good
        if bool(why) == good:
            print(f"   {'sound but rejected' if good else 'WRONG BUT ACCEPTED'}: {sentence[:95]}")
    total_good = sum(c[2] for c in CASES)
    print(f"wrong sentences accepted: {through} of {len(CASES) - total_good} | sound sentences kept: {kept} of {total_good}")


if __name__ == "__main__":
    main()
