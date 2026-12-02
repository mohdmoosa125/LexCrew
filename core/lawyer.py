"""The lawyer's desk.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" lawyer.py              list waiting tickets
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" lawyer.py <ticket>     read one and decide
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import sys

import review_queue


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        tickets = review_queue.waiting()
        for t in tickets:
            print(f"{t['id']}  {t['created']}  {t['question'][:70]}\n          why: {'; '.join(t['reasons'])}")
        print(f"{len(tickets)} waiting.")
        return
    ticket = review_queue.load(sys.argv[1])
    if ticket is None or ticket["status"] != "waiting":
        raise SystemExit("No waiting ticket with that number.")
    print(f"QUESTION : {ticket['question']}\nUNDERSTOOD AS: {ticket['understood']}")
    print(f"WHY HELD : {'; '.join(ticket['reasons'])}\n")
    written = (ticket.get("written") or {}).get("text")
    if written:
        print("=== WHAT THE PERSON WILL READ\n" + written + "\n\n=== THE CHECKED DRAFT IT WAS WRITTEN FROM")
    print("\n".join(ticket["warnings"]))
    print(ticket["answer"])
    choice = input("\nApprove (a), reject (r), or leave waiting (Enter)? ").strip().lower()
    if choice not in ("a", "r"):
        print("Left waiting.")
        return
    note = input("Note to the person (a correction or advice, may be empty): ").strip()
    reuse = choice == "a" and input("Show this answer and your note to anyone who asks the same question? (Y/n) "
                                    ).strip().lower() != "n"
    decided = review_queue.decide(ticket["id"], choice == "a", note, reuse)
    print("Saved." + (" It will be reused." if decided["saved_for_reuse"] else ""))


if __name__ == "__main__":
    main()
