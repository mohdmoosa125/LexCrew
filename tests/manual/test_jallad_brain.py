"""Check Jallad's understanding on example messages. Needs Ollama running; no search libraries.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_jallad_brain.py
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import sys

from jallad_brain import find_date, find_place, regions_of, understand

# message, previous question, must ask place?, must ask date?
CASES = [
    ("Police ne mujhe bina warrant arrest kiya, kab aisa kar sakte hain?", None, True, True),
    ("Police arrested my brother yesterday in Patna without a warrant. Can they do that?", None, False, False),
    ("What does section 173 of BNSS say about information in cognizable cases?", None, False, False),
    ("what is the punishment for murder", None, False, False),
    ("My landlord is not returning my security deposit, what can I do?", None, True, False),
    ("mere makan malik ne mera saman bahar phenk diya, main kya karun", None, True, False),
    ("Someone stole my phone from the bus in Mumbai last week", None, False, False),
    ("Mere pati dahej ke liye mujhe maarte hain", None, True, True),
    ("can a police officer arrest without a warrant", None, False, False),
    ("is school staff liable for not reporting a sexual offence against a child under POCSO", None, False, False),
    ("and what is the punishment for it?", "What is the offence of cheque dishonour under section 138?", False, False),
    ("how long do I have to send the notice", "What is the offence of cheque dishonour under section 138?", False, False),
]


# written before the fixes were run, and not used to tune them
HELD_OUT = [
    ("My employer has not paid my salary for three months", None, True, False),
    ("police meri FIR darj nahi kar rahi hai", None, True, True),
    ("sasural wale mujhe dhamki de rahe hain, main Lucknow mein hoon", None, False, True),
    ("mujhe batao zamanat kaise milti hai", None, False, False),
    ("A neighbour has built a wall on our land in Jaipur", None, False, False),
    ("what are the rights of an arrested person", None, False, False),
    ("mera bhai chori ke case mein band hai, zamanat kaise milegi", None, True, True),
    ("tell me what the law says about dowry", None, False, False),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    # rules that are pure code
    assert find_place("it happened in Patna") == "bihar" and find_place("what is the law") == ""
    assert str(find_date("on 12 March 2023 they came")[0]) == "2023-03-12"
    assert find_date("the Protection of Children Act, 2012")[0] is None
    assert str(find_date("2022", answering=True)[0]) == "2022-01-01"
    assert regions_of("The Madras District Police Act, 1859") and not regions_of("The Motor Vehicles Act, 1988")
    assert not regions_of("The Delhi Special Police Establishment Act, 1946")

    for name, cases in (("tuning messages", CASES), ("new messages", HELD_OUT)):
        run(name, cases)


def run(name, cases):
    print(f"\n--- {name}")
    right = 0
    for message, previous, want_place, want_date in cases:
        past = [{"question": previous}] if previous else []
        out = understand({"facts": [message], "missing": []}, past)
        asked = " ".join(out["missing"])
        if out.get("understood"):
            out["question"] = out["understood"]
        if out.get("urgent"):
            print(f"      (emergency number shown)")
        got = ("state or city" in asked, "when did it happen" in asked)
        ok = got == (want_place, want_date)
        if previous:
            ok = ok and out.get("follow_up") and "138" in out["question"] + previous and "cheque" in out["question"].lower()
        right += bool(ok)
        print(f"{'ok ' if ok else 'BAD'} | ask place {got[0]!s:5} date {got[1]!s:5} | {message[:70]}")
        if out.get("question") and out["question"] != message:
            print(f"      understood as: {out['question'][:130]}")
    print(f"{name}: {right} of {len(cases)} handled as expected")


if __name__ == "__main__":
    main()
