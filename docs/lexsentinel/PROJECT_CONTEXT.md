# LexSentinel: project context

Read this first in any LexSentinel session. Verified against the code on 2026-12-01.

## The existing application

LexCrew is a working multi-agent assistant for Indian law. A question goes through a LangGraph graph
(`jallad_graph.py`): the supervisor understands it, two researchers search the Acts and the judgments, points
are drafted, attacked and citation-checked, a risk screen decides whether a lawyer must approve, and a writer
puts the answer in plain words. Everything runs on this computer through Ollama (`llm.py`, default `qwen2.5:7b`).

Entry points found in the code:

| Need | Where |
|---|---|
| Read the Acts | `legal_rag` chunk store over `data_v2/chunks/<hash>/chunks.jsonl` (`wiring.load_chunk_store`) |
| List the Acts | `data_v2/documents/documents.jsonl` |
| Read the judgments | `judgments_aws/index/judgments.db`, tables `cases` and `chunks`; `judgments_all/*.jsonl` for the earlier 2026 set |
| Search | `researchers.Researchers()` (loads the models: never call it from LexSentinel) |
| Add an Act | put the PDF in `corpus/`, then `legal-rag ingest` and `legal-rag index --variant full` |
| Add a judgment PDF | put it in `data/SC Judgments/`, then `step2_judgments.py --all` and `step3_judgment_search.py build` |
| Bulk judgments | `judgments_aws/run_all.py` (bundles from AWS Open Data) |
| Human approval | `review_queue.new()` and `review_queue.decide()`; the `/lawyer` page |
| Ask a model | `llm.ask(agent, system, user, schema)` |
| Citation rules already written | `legal_rag.shared.patterns.PatternLibrary`, `judgments_aws/leading.py`, `judgments_aws/overruled.py` |

There was no `CLAUDE.md`, no scheduler and no migration framework. The judgment database creates its tables
with `CREATE TABLE IF NOT EXISTS` in `judgments_aws/index.py`.

## What LexSentinel adds

A maintenance layer beside the chatbot. First ability built: **Roots**. It reads what the library already
holds, finds every law and judgment those documents cite, and lists what the library does not hold, with
evidence, in a queue a person can review.

## How it connects, and what it must never do

```
the library (Acts, judgments)  --read-only-->  corpus.py -> extract.py -> scan.py
                                                                   |
judgments.db  <-- only tables named lexsentinel_* -----------------+--> resolve.py -> gap queue, history
                                                                   |
review_queue.py  <-- approval ticket ---- collection.py <----------+
legal-rag / step2 / step3  <-- ingest.py (approved items only, never run by itself)
llm.ask  <-- assist.py (suggestions only)
```

- One library. LexSentinel has no database, index, embeddings or ingestion of its own.
- The chatbot does not import `lexsentinel`. A test checks this.
- LexSentinel never loads the search models, so it does not compete for the graphics card.

## Where things stand

See `IMPLEMENTATION_STATUS.md`. Decisions and their reasons are in `DECISIONS.md`.

## Related work outside this folder (not part of LexSentinel, do not change without asking)

- `C:\LexCrew_Librarian\fetch_act.py`: an earlier experiment that fetches an Act from indiacode.gov.in with a
  headless browser. A candidate for the Legal Fetcher in Phase 3.
- `judgments_aws/overruled.py` and `index/overruled.json`: 46 judgments said to be overruled. The starting
  point for the Immune System in Phase 5.
