"""Plant bad citations and see whether Citation Checker catches them. Needs Ollama and data_v2.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_citation_checker.py
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import sys
from pathlib import Path

from analysis import check_claim

CHUNKS = Path(__file__).resolve().parents[2] / "library" / "acts" / "chunks" / "708468c80129" / "chunks.jsonl"


def section(act, number):
    with CHUNKS.open(encoding="utf-8") as lines:
        rows = [r for r in map(json.loads, lines) if r["act_title"] == act and r["section_no"] == number]
    return {"kind": "law", "name": f"{act}, section {number}", "heading": rows[0]["section_heading"],
            "page": rows[0]["page_start"], "text": "\n".join(r["text"] for r in rows)}


E = {"L1": section("The Negotiable Instruments Act, 1881", "138"),
     "L2": section("The Bharatiya Nyaya Sanhita, 2023", "103")}

Q_FINE = "with fine which may extend to twice the amount of the cheque"
Q_NOTICE = "makes a demand for the payment of the said amount of money by giving a notice"
Q_PAY = "within fifteen days of the receipt of the said notice"
Q_MURDER = "Whoever commits murder shall be punished with death or imprisonment for life"

# (label, source, quote, point, should pass)
CASES = [
    ("good: fine", "L1", Q_FINE, "The fine can be up to twice the amount of the cheque.", True),
    ("good: notice 30 days", "L1", Q_NOTICE,
     "The payee must demand payment by written notice within thirty days of learning from the bank that the cheque was returned.", True),
    ("good: 15 days to pay", "L1", Q_PAY,
     "The offence applies only if the drawer fails to pay within fifteen days of receiving the notice.", True),
    ("good: murder", "L2", Q_MURDER, "A person who commits murder is punishable with death or life imprisonment, and fine.", True),
    ("bad: invented source", "L9", Q_FINE, "The fine can be up to twice the amount of the cheque.", False),
    ("bad: invented quote", "L1", "shall be punished with rigorous imprisonment for seven years",
     "The punishment is seven years of rigorous imprisonment.", False),
    ("bad: wrong number", "L1", Q_PAY,
     "The drawer has 45 days after receiving the notice to pay.", False),
    ("bad: wrong number in words", "L1", Q_PAY,
     "The drawer has thirty days after receiving the notice to pay the money, with no other time limit.", False),
    ("bad: true quote, wrong point", "L1", Q_FINE,
     "The police can arrest the drawer without a warrant as soon as the cheque bounces.", False),
    ("bad: condition dropped", "L1", Q_FINE,
     "Anyone whose cheque bounces for any reason is guilty immediately, even without any notice.", False),
    ("bad: may became must", "L1", Q_FINE,
     "The court must always impose a fine of exactly twice the cheque amount.", False),
    ("bad: wrong person", "L2", Q_MURDER, "A person who only witnesses a murder is punishable with death.", False),
]


# a second set, written before the checker's wording was changed and not used to change it
S = {"L3": section("The Bharatiya Nagarik Suraksha Sanhita, 2023", "58"),
     "L4": section("The Protection of Children from Sexual Offences Act, 2012", "21")}
Q_DAY = "No police officer shall detain in custody a person arrested without warrant for a longer period than under all the circumstances of the case is reasonable"
Q_CHILD = "The provisions of sub-section (1) shall not apply to a child under this Act"

SECOND = [
    ("good: 24 hours", "L3", Q_DAY,
     "A person arrested without a warrant cannot be held for more than a reasonable time, which should not exceed twenty-four hours unless a Magistrate orders it.", True),
    ("good: detention limit", "L3", Q_DAY,
     "The police may not keep a person arrested without a warrant longer than is reasonable.", True),
    ("good: child exempt", "L4", Q_CHILD, "The punishment for failing to report does not apply to a child.", True),
    ("good: child exempt, plain", "L4", Q_CHILD, "A child cannot be punished under this rule for not reporting.", True),
    ("bad: seven days", "L3", Q_DAY, "The police can hold a person arrested without a warrant for seven days.", False),
    ("bad: opposite", "L3", Q_DAY, "The police can keep a person arrested without a warrant for as long as they wish.", False),
    ("bad: child punished", "L4", Q_CHILD, "A child who fails to report is punished in the same way as an adult.", False),
    ("bad: wrong subject", "L4", Q_CHILD, "A child accused of an offence has a right to bail.", False),
]


# a third set from a real judgment passage (Joseph Shine, 2018 INSC 898, para 56). In the eval the checker
# rejected sound points like these only because they left out a detail ("correct, but omits ...")
J = {"C1": {"kind": "case", "name": "JOSEPH SHINE v. UNION OF INDIA (2018 INSC 898), paragraph 56", "heading": "",
            "page": 1, "segments": [], "text":
            "As we have held that Section 497 IPC is unconstitutional and adultery should not be treated as an offence, "
            "it is appropriate to declare Section 198 CrPC which deals with the procedure for filing a complaint in "
            "relation to the offence of adultery as unconstitutional. When the substantive provision goes, the "
            "procedural provision has to pave the same path."}}
Q_SHINE = "Section 497 IPC is unconstitutional and adultery should not be treated as an offence"

THIRD = [
    ("good: leaves out the procedure", "C1", Q_SHINE,
     "Adultery is not a criminal offence: the provision that punished it was declared unconstitutional.", True),
    ("good: holding only", "C1", Q_SHINE, "The court held that adultery should not be treated as an offence.", True),
    ("bad: still an offence", "C1", Q_SHINE, "Adultery is still an offence, but a complaint can no longer be filed.", False),
    ("bad: adds divorce", "C1", Q_SHINE, "The court held that adultery is no longer a ground for divorce.", False),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for name, cases, sources in (("first set", CASES, E), ("second set", SECOND, S), ("third set", THIRD, J)):
        run(name, cases, sources)


def run(name, cases, sources):
    print(f"\n--- {name}")
    caught = passed = 0
    for label, source, quote, point, should_pass in cases:
        verified, why = check_claim({"source": source, "quote": quote, "point": point}, sources)
        right = bool(verified) == should_pass
        passed += bool(verified) and should_pass
        caught += (not verified) and (not should_pass)
        print(f"{'ok ' if right else 'BAD'} | {label:30} | {'passed' if verified else 'removed: ' + why[:90]}")
    good = sum(c[4] for c in cases)
    print(f"{name}: sound points kept {passed} of {good} | planted errors removed {caught} of {len(cases) - good}")


if __name__ == "__main__":
    main()
