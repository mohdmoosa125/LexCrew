# LexSentinel: the team and who does what

The team runs on the same framework as the chatbot's agents: a LangGraph graph (`lexsentinel/team.py`), built
the way `jallad_graph.py` is. It is a separate graph. The chatbot's graph is not changed and does not know it.

Most members need no judgement, so they are plain Python services. A language model is used only where
meaning has to be weighed, and then only through the chatbot's own `llm.ask`.

| Responsibility | Where it lives | Model? | State |
|---|---|---|---|
| LexSentinel Coordinator | `team.py` (graph: read → decide → second opinion → report), `cli.py` | no | built |
| Legal Cataloguer | `corpus.py`, `scan.refresh_inventory` | no | built |
| Citation Extractor | `extract.py`, `normalize.py` (reusing the Pattern Library and `leading.py`) | no | built |
| Gap Finder | `resolve.py` | no | built |
| Knowledge Health Analyst | `report.py` (report, graph, hand-check samples) | no | report built; freshness scoring is Phase 6 |
| Second Opinion on unclear references | `assist.py`, agent name `SENTINEL` | yes, suggestions only | built |
| Authenticity Verifier | `collection.py`: official-site list, file fingerprint, a named person verifies | no | rules built; no automatic checks yet |
| Legal Curator | `collection.py` (staging), `ingest.py` (the library's own commands) | no | interface built; never run for real |
| Source Watcher | planned (`sources/` adapters) | no | Phase 2 |
| Legal Fetcher | planned | no | Phase 3 |
| Version Manager | planned | partly | Phase 4 |
| Precedent Monitor | planned (`report.cited_by` already answers "who cites this?") | yes, with review | Phase 5 |

## The model

- Agent name `SENTINEL`. Its model is `SENTINEL_MODEL` in `.env`, else `LLM_MODEL`, else the default
  (`qwen2.5:7b` today). Nothing is hard-coded. `llm.py` refuses models that are not on this computer.
- It is asked one narrow question: "this is how a law is written, here are the candidates, which one, or none?"
- Its answer is saved beside the gap as a suggestion and written to the history under `ai:<model>`.
- It cannot change a status, verify a document, or approve one. The code refuses any actor whose name starts
  with `ai:`, `llm:`, `model:`, `agent:` or `bot:` for those steps.
- If Ollama is down, the gaps wait with a retry time. After three failures in a row the helper stops asking.

## Why no bigger agent framework

Reading, hashing, comparing, counting and walking the citation graph have one right answer each. Giving them
to a model would be slower and less reliable. If later phases need steps that pause for a person in the
middle (for example a lawyer deciding whether a judgment was overruled), use LangGraph's interrupt, as the
chatbot's lawyer review does.


## The nine roles of the 2026-12-01 directive, as built

| Role | Where | Model? | Inputs to outputs | On failure |
|---|---|---|---|---|
| Discovery | `eye.py`, `sources/*` | no | source pages / bucket to `lexsentinel_source_items` | recorded as source_retrieval_failure; other sources go on |
| Citation Intelligence | `extract.py`, `normalize.py`, `resolve.py`; `assist.py` for unclear ones | suggestions only | library text to mentions and gaps | a document that fails is recorded and retried |
| Legal Classification | `resolve.py` (six results), `eye.classify` | no | references to statuses | an unreadable store: nothing decided |
| Verification | `verify.py`, `ingest.verify_after` | no | a file to checks and an outcome | fail blocks "verified" / "ingested" |
| Amendment Detection | `eye.classify` (dates, sizes, hashes) | no | source items to potential_amendment | uncertain identity, never guessed |
| Precedent Impact | `immune.py` | no | treatments + citation graph to alerts and impact | alerts only; a person decides |
| Historical Law | `timemachine.py` | no | library text + facts to events and `law-at` | unknown dates stay unknown |
| Knowledge Maintenance | `team.py` (`run --maintain`), the Coverage page | no | everything to the report | each step isolated |
| Quality Assurance | tests, real-library regression set, run lock, write lock | no | | |

The first table on this page describes the Roots MVP and is kept for history; this table is the current state.
Added in milestone 5 (2026-12-01): Discovery also reads downloaded Gazette PDFs (`sources/egazette.py`); Historical
Law also keeps dated copies of an Act's text (`versions.py`); the Curator has an evidence pack (`candidate.py`).
No role gained a model: the only model use is still the Second Opinion, which suggests and decides nothing.
