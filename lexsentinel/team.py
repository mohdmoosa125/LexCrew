"""The LexSentinel team, run on the framework the chatbot's own agents run on (LangGraph, as in jallad_graph.py).

It is a separate small graph, not part of the chatbot's graph: the chatbot never imports it.

    Coordinator
      -> Cataloguer + Citation Extractor   read the library, record what each document cites   (rules, no model)
      -> Gap Finder                        decide what the library holds and what it does not   (rules, no model)
      -> Second Opinion (only if asked)    the local Ollama model comments on unclear references (suggestions only)
      -> Knowledge Health Analyst          the report

The team members that need no judgement are plain Python services. Only Second Opinion uses a model,
through the chatbot's own llm.ask.
"""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import assist, config, corpus, report, resolve, scan, store
from .config import log


class State(TypedDict, total=False):
    paths: config.Paths
    options: dict
    read: dict
    decided: dict
    suggested: dict
    summary: dict
    maintained: dict
    notes: list


def cataloguer_and_extractor(state: State):
    o = state["options"]
    return {"read": scan.scan(state["paths"], o.get("only"), o.get("limit"), o.get("workers"), o.get("force", False))}


def gap_finder(state: State):
    return {"decided": resolve.resolve(state["paths"])}


def second_opinion(state: State):
    try:                                                     # a model that is down must not stop the run
        return {"suggested": assist.suggest(state["paths"], state["options"].get("suggest") or 20)}
    except Exception as error:
        log.warning("event=second_opinion_failed error=%r", error)
        return {"notes": state.get("notes", []) + [f"second opinion skipped: {error!r}"]}


def maintainer(state: State):
    """Routine upkeep after a run: permitted live sources that are due, and new events for the legal timeline.
    A source whose policy does not permit automated access is skipped, never forced."""
    from . import eye, timemachine
    notes, done = list(state.get("notes", [])), {}
    for name, rules in (config.policy().get("sources") or {}).items():
        if not rules.get("automated_access_permitted"):
            notes.append(f"{name}: automated access not permitted; skipped")
            continue
        try:
            done[name] = eye.scan(state["paths"], name) if eye.due(state["paths"], name) else {"outcome": "not due"}
        except Exception as error:                          # one source failing never stops the rest
            done[name] = {"outcome": f"failed: {error!r}"[:200]}
            log.warning("event=maintain_source_failed source=%s error=%r", name, error)
    try:
        done["timeline"] = timemachine.build(state["paths"])
    except Exception as error:
        done["timeline"] = {"outcome": f"failed: {error!r}"[:200]}
    return {"maintained": done, "notes": notes}


def health_analyst(state: State):
    db = store.open_db(state["paths"])
    try:
        return {"summary": report.summary(db, state["options"].get("top", 15))}
    finally:
        db.close()


def build():
    g = StateGraph(State)
    for node in (cataloguer_and_extractor, gap_finder, second_opinion, maintainer, health_analyst):
        g.add_node(node.__name__, node)
    g.add_edge(START, "cataloguer_and_extractor")
    g.add_edge("cataloguer_and_extractor", "gap_finder")
    after_gaps = lambda s: ("second_opinion" if s["options"].get("suggest")                    # noqa: E731
                            else "maintainer" if s["options"].get("maintain") else "health_analyst")
    g.add_conditional_edges("gap_finder", after_gaps, ["second_opinion", "maintainer", "health_analyst"])
    g.add_conditional_edges("second_opinion", lambda s: "maintainer" if s["options"].get("maintain") else "health_analyst",
                            ["maintainer", "health_analyst"])
    g.add_edge("maintainer", "health_analyst")
    g.add_edge("health_analyst", END)
    return g.compile()


def run(paths, **options):
    """One full round of the team. Returns the final state (what was read, decided, suggested, and the report data)."""
    return build().invoke({"paths": paths, "options": options, "notes": []})


__all__ = ["build", "run", "corpus"]
