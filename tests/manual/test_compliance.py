"""Does Compliance send the right messages to a lawyer? Needs Ollama (for the English version).

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_compliance.py
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import sys

from compliance import screen, topics_in
from jallad_brain import understand
import importlib

MESSAGES = importlib.import_module(sys.argv[1] if len(sys.argv) > 1 else "test_compliance_cases").MESSAGES


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    missed, extra, words_only_missed = [], [], 0
    for message, must in MESSAGES:
        out = understand({"facts": [message], "missing": []}, [])
        english = out.get("understood", "")
        topics = screen(f"{message} {english}")[0]           # what the running system sees
        words_only_missed += must and not topics_in(message)
        if must and not topics:
            missed.append((message, english))
        if not must and topics:
            extra.append((message, topics))
    needed = sum(must for _, must in MESSAGES)
    print(f"should go to a lawyer: {needed - len(missed)} of {needed} were sent  (word rules alone, no model: "
          f"{needed - words_only_missed})")
    for message, english in missed:
        print(f"   MISSED: {message[:75]}\n           English: {english[:90]}")
    print(f"should not: {len(extra)} of {len(MESSAGES) - needed} were sent anyway")
    for message, topics in extra:
        print(f"   extra: {message[:75]}  <- {topics[0]}")


if __name__ == "__main__":
    main()
