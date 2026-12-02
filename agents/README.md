# LexCrew agents

One folder per agent. The real code is here; the old top-level files (`analysis.py`, `jallad_brain.py` …) no longer
exist. Every entry point (`webapp.py`, `jallad.py`, the tests, LexSentinel) puts these folders and `core/` on the
import path, so `import analysis` still works. **Edit the files in these folders.**

| Folder | Agent | Job | Files |
|---|---|---|---|
| `nexus/` | Nexus (supervisor) | understands the question, sets search words, sends work to the others, and runs the graph | `jallad_brain.py`, `jallad_graph.py` |
| `lexscan/` | LexScan and CaseTrace (search) | searches the Acts and the judgments | `researchers.py` |
| `casetrace/` | CaseTrace (judgment tools) | judgment search index, ruling/argument labels, cleaning of scanned text | `step3_judgment_search.py`, `judgment_text.py` |
| `insight/` | Insight and CiteProof | Insight drafts points from the sources; CiteProof checks each point against its source (same file) | `analysis.py` |
| `counterpoint/` | Counterpoint | objects to points that do not fit the person's situation | `opposing.py` |
| `riskshield/` | RiskShield | decides whether a lawyer must see the answer | `compliance.py` |
| `scribe/` | Scribe | writes the final answer in plain language, plus the Sources box | `answer_writer.py`, `sources_view.py` |
| `lawyer_review/` | Lawyer Review | the lawyer's ticket queue and lawyer-approved saved answers | `review_queue.py`, `saved_answers.py` |

Shared parts stay in the project folder: `llm.py` (the only door to the model), `webapp.py` (the web app),
`jallad.py` (command line), `access.py`, `activity.py`, `tracing.py`, `checkpoints.py`.

Model for every agent: `qwen3:8b` (set in `.env`, one line per agent: `<AGENT>_MODEL`).
