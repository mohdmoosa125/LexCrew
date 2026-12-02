"""Ask Jallad a question. The Explainer and Jallad's final check are not built yet.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" jallad.py "when can police arrest without a warrant?"
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" jallad.py          (keep asking; empty line to stop)
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parent
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import logging
import sys
import time

from researchers import Researchers               # sets up the paths first
from jallad_graph import build_graph
import analysis
import answer_writer
import compliance
import jallad_brain
import opposing
import review_queue
import saved_answers
from langgraph.types import Command

WARNING_NOTE = "This is an unreviewed draft from a test system, not legal advice."


def show_law(hit):
    named = " (the section you named)" if hit["exact_reference"] else ""
    where = f"s. {hit['section']}: {hit['heading']}" if hit["section"] else hit["path"].split("› ", 1)[-1]
    print(f"\n  [{hit['score']:.2f}] {hit['act']}, {where}{named}")
    if hit.get("newer_than_event"):
        print("         NEW CODE: this came into force after the date you gave. It may not apply.")
    print(f"         PDF page {hit['page']}" + ("  (long section, only part shown)" if hit["cut"] else ""))
    print("         " + " ".join(hit["text"].split())[:300] + "...")


def show_case(hit):
    para = f"para {hit['paragraph']}" if hit["paragraph"] is not None else "unnumbered text"
    if not hit["paragraph_reliable"]:
        para += " (check page)"
    labels = []
    if hit["quoted_share"] > 0.5:
        labels.append("mostly quotation")
    if hit["looks_like_argument"]:
        labels.append("MAY BE A PARTY'S ARGUMENT")
    print(f"\n  [{hit['score']:.2f}] {hit['title'] or hit['source_file']}")
    citation = hit["citation"] or f"no neutral citation, file {hit['source_file'][:40]}"
    print(f"         {citation} | {hit['date']} | {para} | page {hit['page_start']}"
          + (" | " + ", ".join(labels) if labels else ""))
    print("         " + " ".join(hit["text"].split())[:300] + "...")


def ask(app, question, thread, full=False):
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 80}
    payload, started = {"query": question}, time.time()
    while True:
        for update in app.stream(payload, config, stream_mode="updates"):
            for node in update:
                if node not in ("jallad", "new_turn", "__interrupt__"):
                    print(f"  Jallad <- {node} ({time.time() - started:.1f}s)")
        snapshot = app.get_state(config)
        if not snapshot.next:
            break
        asked = snapshot.tasks[0].interrupts[0].value
        if "question" in asked:
            payload = Command(resume=input(f"\n{asked['question']}\n> "))
        else:                                       # the person never approves their own answer
            return hold_for_lawyer(question, snapshot.values, asked)

    state = snapshot.values
    case = state["case_file"]
    print(f"\nJallad understood: {case.get('understood', case['question'])}")
    print(f"   place: {case.get('place') or 'not stated'} | when: {case.get('date_words') or 'not stated'}"
          + (" | follow-up to your last question" if case.get("follow_up") else ""))
    if state.get("saved"):
        print("\n=== ANSWER (approved by a lawyer before)")
        print(state["final"])
        for line in state.get("helplines") or []:
            print(line)
        return state
    for key, title, show in (("legal_result", "LEGAL RESEARCHER (Acts)", show_law),
                             ("case_result", "CASE RESEARCHER (Supreme Court, 2026 only)", show_case)):
        result = state[key]
        print(f"\n=== {title}: {result['status'].replace('_', ' ')}")
        for hit in result["hits"]:
            if full:
                show(hit)
            elif key == "legal_result":
                where = f", s. {hit['section']}: {hit['heading']}" if hit["section"] else ""
                print(f"   - {hit['act']}{where} (page {hit['page']})")
            else:
                print(f"   - {hit['title'] or hit['source_file']}, para {hit['paragraph']} (page {hit['page_start']})"
                      + (" [may be a party's argument]" if hit["looks_like_argument"] else ""))
        if result.get("set_aside"):
            print("\n  Set aside by Jallad (check if you think one does apply):")
            for hit in result["set_aside"]:
                number = f", s. {hit['section']}" if hit["section"] else ""
                print(f"   - {hit['act']}{number}: {hit['why']}")
    print("\n=== ANSWER")
    print(state["final"])
    print(WARNING_NOTE)
    return state


def hold_for_lawyer(question, state, asked):
    ticket = review_queue.new(question, state["case_file"].get("understood", question), asked)
    print("\n=== A LAWYER NEEDS TO CHECK THIS BEFORE YOU SEE IT")
    print("Why: " + "; ".join(asked["reasons"]))
    print(f"Your ticket number is {ticket['id']}. Nothing is sent anywhere: a lawyer must open it on this computer.")
    print(f"Later, see the result with:  jallad.py --ticket {ticket['id']}")
    for line in asked["helplines"]:
        print(line)
    return state


def build():
    import checkpoints                              # chats and pending pauses survive a restart
    saver = checkpoints.DiskSaver()
    try:
        saver.cleanup()                             # drop chats untouched for 30 days
    except Exception as error:
        logging.getLogger(__name__).warning("could not clean up old chat checkpoints: %s", error)
    team = Researchers()
    return build_graph(checkpointer=saver, legal=team.legal(), case=team.case(),
                       understand=jallad_brain.understand, validate=jallad_brain.validate,
                       analyse=analysis.analyse, repair=analysis.repair_claims, check=analysis.check, write=analysis.write,
                       attack=opposing.attack, assess=compliance.assess, rewrite=answer_writer.rewrite,
                       as_text=answer_writer.as_text, lookup=saved_answers.find, claude_write=claude_write())


def claude_write():
    """The optional Claude writer, only when LEXCREW_WRITER=claude is set (see mcp_server/README.md). Without an
    ANTHROPIC_API_KEY it still falls back to the local agents, with a warning on each answer."""
    import claude_writer
    if not claude_writer.wanted():
        return None
    print(f"Claude writer ON ({claude_writer.model()})" + ("" if claude_writer.has_key() else
          ": ANTHROPIC_API_KEY is not set, so the local agents will write every answer"), flush=True)
    return claude_writer.write_with_claude


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.INFO)
    if len(sys.argv) == 3 and sys.argv[1] == "--ticket":
        ticket = review_queue.load(sys.argv[2])
        print(review_queue.for_the_person(ticket) if ticket else "No such ticket.")
        return
    print("Loading the libraries and models...", flush=True)
    app = build()
    if compliance.REVIEW_EVERYTHING:
        print("DEMO MODE: every answer goes to a lawyer before you see it.")
    full = "--sources" in sys.argv                  # print the text of every source, not just its name
    words = [a for a in sys.argv[1:] if a != "--sources"]
    if words:
        ask(app, " ".join(words), "one", full)
        return
    try:
        while question := input("\nYour question: ").strip():
            ask(app, question, "chat", full)
    except (EOFError, KeyboardInterrupt):           # Ctrl+Z / Ctrl+C: leave quietly
        print()


if __name__ == "__main__":
    main()
