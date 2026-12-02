"""Does CiteProof reject a TRUE point that does not answer the question? Needs Ollama and the libraries.

Made after the 2026-12-01 failure: "What if I kill someone and hide?" was answered with Kusumavati Gowda's
lines on ordering a de novo investigation. Every case below uses real stored text; the first one is the exact
passage and point of that run.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_relevance.py
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import sqlite3
import sys
from pathlib import Path

from analysis import check_claim, fit_check

ROOT = Path(__file__).resolve().parents[2]
ACTS = ROOT / "library" / "acts" / "chunks" / "708468c80129" / "chunks.jsonl"
BNS = "The Bharatiya Nyaya Sanhita, 2023"


def section(act, number):
    with ACTS.open(encoding="utf-8") as lines:
        rows = [r for r in map(json.loads, lines) if r["act_title"] == act and r["section_no"] == number]
    return {"kind": "law", "name": f"{act}, section {number}", "heading": rows[0]["section_heading"],
            "page": rows[0]["page_start"], "text": "\n".join(r["text"] for r in rows), "strong": True}


def kusumavati():
    with (ROOT / "library" / "judgments_2026_index" / "chunks.jsonl").open(encoding="utf-8") as lines:
        for chunk in map(json.loads, lines):
            if (chunk.get("title") or "").startswith("Kusumavati") and chunk["text"].lstrip().startswith("Thus, it is evident"):
                return {"kind": "case", "name": "Kusumavati Gowda v. The Government of Karnataka & Ors (2026 INSC 1030)",
                        "heading": "", "page": 1, "text": chunk["text"][:1600], "segments": chunk.get("segments", [])}


def ram_sajivan():
    db = sqlite3.connect(f"file:{ROOT / 'library' / 'judgments' / 'judgments.db'}?mode=ro", uri=True)
    chunk = json.loads(db.execute("SELECT data FROM chunks WHERE id=630719").fetchone()[0])
    return {"kind": "case", "name": "STATE OF U.P. v. RAM SAJIVAN & ORS. (2009 INSC 1283), paragraph 6", "heading": "",
            "page": 1, "text": chunk["text"][:1600], "segments": chunk.get("segments", [])}


KILL = "What if I kill someone and hide?"
DE_NOVO = ("in exceptional circumstances, the court in order to prevent the miscarriage of criminal justice, "
           "if considers necessary, may direct for investigation de novo")


def cases():
    k, r = kusumavati(), ram_sajivan()
    s101, s103, s238 = section(BNS, "101"), section(BNS, "103"), section(BNS, "238")
    coast = section("The Coast Guard Act, 1978", "51")
    first_words = lambda source, n=14: " ".join(source["text"].split()[:n])    # an exact stretch of the source
    hide = next(s for s in r["text"].split(".") if "hide" in s).strip()
    murder = "Whoever commits murder shall be punished with death or imprisonment for life"
    screen = next(line for line in s238["text"].split("\n") if "screening the offender" in line or "screen the offender" in line)
    # (name, question, source, quote, point, should pass)
    return [
        ("off: de novo for kill+hide (the failure)", KILL, k, DE_NOVO,
         "The court can order a new investigation if there are exceptional circumstances to prevent a miscarriage of justice.", False),
        ("off: de novo for RTI question", "Can a student see their own evaluated answer sheet under RTI?", k, DE_NOVO,
         "A court may order a fresh investigation in exceptional circumstances.", False),
        ("off: Coast Guard limitation for kill+hide", KILL, coast, first_words(coast),
         "A person cannot be tried for an offence under this Act unless the trial begins within three years.", False),
        ("off: hiding witness for kill+hide", KILL, r, hide,
         "A witness was advised to hide.", False),
        ("off: murder punishment for night arrest", "Can the police arrest a woman at night?", s103, murder,
         "Whoever commits murder is punished with death or life imprisonment.", False),
        ("on: murder punishment for kill+hide", KILL, s103, murder,
         "Whoever commits murder is punished with death or imprisonment for life, and may also be fined.", True),
        ("on: disappearance of evidence for kill+hide", KILL, s238, " ".join(screen.split()[:20]),
         "Anyone who, knowing an offence was committed, makes its evidence disappear to screen the offender from punishment commits an offence.", True),
        ("on: what is murder, for kill+hide", KILL, s101, first_words(s101, 12),
         "Killing someone is murder when the act is done with the intention of causing death, unless an exception applies.", True),
        ("on: murder punishment, plain question", "What is the punishment for murder in India?", s103, murder,
         "Murder is punished with death or imprisonment for life, and a fine may also be imposed.", True),
        ("on: de novo for de novo question", "When can a court order a fresh (de novo) investigation?", k, DE_NOVO,
         "A court may order a fresh investigation in exceptional circumstances, to prevent a miscarriage of justice.", True),
    ]


def main():
    """Scores CiteProof's relevance step on its own (fit_check), then the whole check for information.
    The whole check also rejects for unrelated reasons (wording, numbers), which would hide a relevance failure."""
    sys.stdout.reconfigure(encoding="utf-8")
    kept = removed = good = bad = 0
    for name, question, source, quote, point, should in cases():
        why = fit_check(question, {"quote": quote, "point": point}, source)
        good += should
        bad += not should
        kept += should and not why
        removed += (not should) and bool(why)
        verified, whole = check_claim({"source": "S1", "quote": quote, "point": point}, {"S1": source}, question)
        print(f"{'ok ' if (not why) == should else 'BAD'} | {name:44} | relevance: {'answers' if not why else why[:70]}"
              f" | whole check: {'passed' if verified else 'removed'}")
    print(f"relevance step: off-question points removed {removed} of {bad} | answering points kept {kept} of {good}")


if __name__ == "__main__":
    main()
