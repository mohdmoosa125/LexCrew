"""Ask the local model for a second opinion on references the rules could not settle.

Only for gaps marked ambiguous or unresolved that already have candidates. The model's answer is
stored as a SUGGESTION beside the gap. It never changes a status, never marks anything available
or missing, and is recorded in the history under the model's name. A person decides.

Uses the chatbot's own door to Ollama (llm.ask) with the agent name SENTINEL, so it follows the
same rules: local models only, and the model set in .env (SENTINEL_MODEL, else LLM_MODEL, else the
default). If Ollama is not running nothing is lost: the gaps wait and are tried again later.
"""
import json
import sys
from datetime import datetime, timedelta

from . import config, corpus, normalize, store
from .config import log

AGENT = "SENTINEL"
SCHEMA = {"type": "object",
          "properties": {"choice": {"type": "integer"}, "reason": {"type": "string", "maxLength": 200}},
          "required": ["choice", "reason"]}
SYSTEM = ("You help a librarian of Indian law. You are shown how a law or judgment is written in a document, and a "
          "numbered list of candidates. Reply with the number of the candidate it most likely means. Reply 0 if none "
          "fits or if you are not sure. Never guess.")
GIVE_UP_AFTER = 3            # failures in a row: Ollama is down, stop asking for now


def _ask():
    if str(config.ROOT) not in sys.path:
        sys.path.insert(0, str(config.ROOT))
    import llm
    return llm.ask, llm.settings(AGENT)["model"]


def suggest(paths, top=20, ask=None, model="test-model"):
    """Collect suggestions for the highest-priority unsettled gaps. Returns counts."""
    if ask is None:
        ask, model = _ask()
    db = store.open_db(paths)
    lookup = corpus.Lookup(paths)
    counts = {"asked": 0, "suggested": 0, "model_unavailable": 0, "left_waiting": 0}
    stamp = store.now()
    rows = db.execute("SELECT gap_id, kind, title, original_citation, evidence, retries FROM lexsentinel_gaps WHERE state='open' "
                      "AND status IN ('ambiguous','unresolved') AND suggestion IS NULL "
                      "AND (next_retry_at IS NULL OR next_retry_at<=?) ORDER BY priority DESC", (stamp,)).fetchall()
    failures = 0
    try:
        for row in rows:
            evidence = json.loads(row["evidence"] or "{}")
            candidates = evidence.get("candidates") or []
            if not candidates:
                continue
            if counts["asked"] >= top or failures >= GIVE_UP_AFTER:
                counts["left_waiting"] += 1
                continue
            names = [f"{lookup.title(c)}" if row["kind"] == "case" else c for c in candidates]
            example = (evidence.get("examples") or [{}])[0]
            passage = normalize.snippet(lookup.passage(example["doc"], example["where"]), example.get("as_written")) if example else ""
            user = (f"Written as: {row['original_citation'] or row['title']}\nIn the sentence: {passage}\n"
                    f"Document: {lookup.title(example['doc']) if example else ''}\nCandidates:\n"
                    + "\n".join(f"{n}. {c}" for n, c in enumerate(names, 1)))
            counts["asked"] += 1
            reply = ask(AGENT, SYSTEM, user, SCHEMA)
            with db:
                if reply is None or not 0 <= reply.get("choice", -1) <= len(candidates):
                    failures += 1
                    counts["model_unavailable"] += 1
                    wait = timedelta(minutes=15 * 2 ** min(row["retries"], 6))
                    db.execute("UPDATE lexsentinel_gaps SET retries=retries+1, next_retry_at=?, last_error=? WHERE gap_id=?",
                               ((datetime.now() + wait).isoformat(timespec="seconds"), "the local model gave no usable answer",
                                row["gap_id"]))
                    continue
                failures = 0
                choice = candidates[reply["choice"] - 1] if reply["choice"] else "none of the candidates"
                suggestion = json.dumps({"by": f"ai:{model}", "at": stamp, "choice": choice, "reason": reply["reason"][:200]},
                                        ensure_ascii=False)
                db.execute("UPDATE lexsentinel_gaps SET suggestion=?, last_error=NULL WHERE gap_id=?", (suggestion, row["gap_id"]))
                store.record(db, "gap", row["gap_id"], "suggestion", None, choice, actor=f"ai:{model}", note=reply["reason"][:200])
                counts["suggested"] += 1
    finally:
        lookup.close()
        db.close()
    log.info("event=suggest_done %s", json.dumps(counts))
    return counts
