# LexCrew: project notes for Claude

Written 2026-12-01 from the code as it then was. Check the code before trusting any line here.

## What this project is

LexCrew (earlier name "Nyaya AI") is a working multi-agent legal assistant for Indian law. It runs on this
computer only: local Ollama models, no paid service.

- Start it: `start_demo.bat` (runs `webapp.py`, a FastAPI app at http://127.0.0.1:8765; `/lawyer`, `/agents`, `/settings`).
  Command line: `jallad.py`.
- Python for everything: `"C:\RAG System\.venv\Scripts\python.exe"` (it holds `legal_rag`, LangGraph, pytest).
- Agents (LangGraph graph in `jallad_graph.py`): Nexus the supervisor (`jallad_brain.py`), LexScan and CaseTrace
  (`researchers.py`), Insight and CiteProof (`analysis.py`), Counterpoint (`opposing.py`), RiskShield
  (`compliance.py`), Scribe (`answer_writer.py`), Lawyer Review (`review_queue.py`, `saved_answers.py`).
  Internal ids and `.env` names keep older words (JALLAD_, NYAYA_).
- Models: `llm.py` is the only door to Ollama. Default `qwen2.5:7b`; one line per agent in `.env`
  (`<AGENT>_MODEL`). `llm.ask(agent, system, user, schema)` returns None when the model cannot be used.
  **`.env` is private: never print its values.**

## Where the law is kept (one folder: `library/`, moved there 2026-12-01)

| Store | Holds | Built by | Read by |
|---|---|---|---|
| `library/acts/` (JSONL) | Acts: documents, pages, provisions, chunks (was `data_v2/`) | `legal-rag ingest` (C:\RAG System) | `researchers.py` via `legal_rag` |
| `library/acts/indexes/full/` | Acts vector index (Chroma) and keyword index (bm25s) | `legal-rag index --variant full` | same |
| `library/acts_pdfs/` | the Act PDFs (was `corpus/`) | | |
| `library/judgments/judgments.db` | SQLite: 38,404 Supreme Court cases, 1.15M pieces, keyword index, LexSentinel tables (was `judgments_aws/index/`) | `judgments_aws/process.py`, `index.py` | `judgments_aws/search.py` (read-only) |
| `library/judgments/vectors.f16` | judgment vectors | `index.py` | same |
| `library/judgments_raw/`, `library/judgments_processed/` | downloaded archives and parsed parts (were in `judgments_aws/`) | `fetch.py`, `process.py` | `index.py` |
| `library/judgments_2026/` then `library/judgments_2026_index/` | earlier 1,017 judgments of 2026 (PDFs in `library/judgments_2026_pdfs/`) | `step2_judgments.py --all`, `step3_judgment_search.py build` | `AllJudgments` |
| `library/lawyer_tickets/`, `library/saved_answers/` | lawyer tickets, approved answers (one JSON file each) | `review_queue.py` | web app |

`judgments_v1/` and `data/` are older copies that no code reads. `corpus/` holds the Act PDFs. One embedding
model (e5-base, from `legal_rag`) serves Acts and judgments. The earlier project in `C:\RAG System` is used as
a library: treat it as read-only, except the owner-approved parser change listed at the end of this file.

## Folder layout (2026-12-02)
- Top level: `webapp.py` (the app), `jallad.py` (command line), `start_demo.bat`, `CLAUDE.md`.
- `agents/<name>/`: each agent's code (nexus, lexscan, casetrace, insight, counterpoint, riskshield, scribe, lawyer_review).
- `core/`: shared parts (llm, access, activity, tracing, checkpoints, health, settings_pages, coverage_pages, model_catalogue, lawyer).
- `library/`: ALL data (Acts, judgments, indexes, lawyer tickets, saved answers, chat checkpoints, audit log, traces).
- `library/source_data/`: the owner's archive, formerly `C:\Data` (its own git repo, INDEX.csv with sha256 per PDF; 11,489 PDFs of Acts, State laws, books, reports). LexSentinel maps old `C:\Data` paths here (`config.relocated`).
- `library/source_data2/`: the owner's second archive, formerly `C:\gitdata\data2` (its own git repo; pdf/ and text/ about 33,500 PDFs + text, manifest.jsonl). Its exact duplicates were taken out (list: REMOVED_DUPLICATES.csv).
- Both source archives were quality-filtered on 2026-12-02 (only readable English kept: 10,403 and 29,757 documents; the rest was deleted on the owner's instruction and can be restored from each archive's git history). See `library/README.md` and each archive's `QUALITY.csv`. Neither archive is ingested; `source_data2` is India Code material and waits for the owner's recorded permission (D23).
- `tests/` (pytest, offline) and `tests/manual/` (older scripts that need Ollama). `judgments_aws/` holds the judgment pipeline scripts, incl. `step2_judgments.py`.
- Every entry point adds the project, `core/` and every `agents/<name>/` to the import path (5-line snippet at the top). A new script that imports chatbot modules needs the same lines.
- Models: every agent runs `qwen3:8b` (thinking off in `llm.py`).
- Benchmark of 2026-12-02 (`eval_rag/benchmark/qwen3_8b_20261202.md`, 104 questions, graded by AI reviewing agents with the baseline's rubric, NOT by a lawyer): fully right 42%, partly right 34%, wrong 15%, refused 9% (baseline `qwen2.5:7b`, developer-graded: 37 / 27 / 12 / 25). Of the 60 not-right answers, 36 had the right source found and used.
- `judgments_aws/` is CODE the chatbot imports (`search.py`, `leading.py`, `library_lock.py`): it was deleted by hand on 2026-12-02 and restored from the Recycle Bin. Do not remove it.

## Rules for any work here

- The chatbot works. Extend it; do not rewrite ingestion, retrieval, the graph, or the model settings.
- Never run destructive git commands. There is uncommitted work by the user in the tree.
- Explain in plain English. The owner is not an engineer.
- Tests: the root `test_*.py` scripts (most need Ollama running) and `eval_rag/run_eval.py`. Running the
  evaluation while the app is open strains the graphics card.

## Answer-reliability decisions (2026-12-01, keep unless a test proves otherwise)

- Everyday crime words get the law's own words from CODE (`jallad_brain.STATUTE_WORDS`, `statute_words`):
  the model's search phrases change run to run, and "kill someone and hide" found no law section without them.
- CiteProof checks relevance twice for judgment points: the holding check (with the passage) and a short
  question-vs-point check without the passage (`analysis.answers_question`, yes/partly/no; only "no" fails).
  With the passage in view the model read the question from the passage.
- Scribe's last step refuses an answer whose checked points do not answer the question (same check on the
  whole answer). Changed 2026-12-02: only when there is a single checked point; with two or more the answer is
  kept with a warning (the benchmark showed correct answers refused: A03, A33, A39). Hindu family Acts are now
  kept with a caution when the question names no religion (`jallad_brain.validate`). See `eval_rag/loop/REVIEW.md`. The reason is kept in `written["withheld"]` for the lawyer. Foreign-law questions are refused by code.
- Counterpoint's objections are final (a "second look" withdrew only wrong objections) (2026-12-02: advisory mode was tried and reverted: blind grading showed it kept wrong-law points, H03/H07). Scribe keeps a stricter
  support prompt than CiteProof. Reason fields have length caps (the model looped: "token repeat limit reached").
- Regression sets: `run_eval.py lay` (everyday words, wrong country, missing data), `areas` (50 areas of law);
  CiteProof relevance: `test_relevance.py`.

## Evidence, verification and access decisions (2026-12-01 evening, branch `optimize`)

- Insight gets EVERY source the researchers kept (no 4+4 cut); text is limited by a shared budget
  (`analysis.fair_shares`). A source that is left out is listed in `draft["left_out"]` with the reason.
- Claims have stable ids (P1, P2, a mended claim is P2r). Counterpoint and CiteProof match on ids and keep
  verdicts already given. CiteProof gives one of five verdicts; a true point that only omits detail passes,
  one that omits a condition goes back to Insight with what to add (`analysis.support_verdict`).
- Claim-level repair: `jallad_graph.MAX_REPAIRS` rounds per question; `analysis.repair_claims`; the audit
  trail is `draft["history"]`. A model failure is a status ("unavailable"), never a legal rejection.
- Judgment passages are classified sentence by sentence at search time (`step3_judgment_search.passage_roles`);
  nothing is stored or re-indexed. IPC / CrPC 1973 sections are set aside unless the event was before 1 July 2024.
- Nexus splits multi-part questions (`case_file["parts"]`); Scribe names any part the answer does not cover.
- Saved answers: reused only on the same words (or same material facts), same place and period, under 180 days
  old and the same Acts library version; decisions logged in `saved_answers/decisions.jsonl`.
- The web app's graph state is kept on disk (`checkpoints.DiskSaver`); the evaluation keeps it in memory.
- Lawyer pages need a login (`access.py`): first start prints a one-time setup code in the console window;
  `python access.py set-password` also works. Audit log: `audit/lawyer_actions.jsonl` (no question text).
- Open web calls are limited (`webapp.py`): `/api/activity` hides people's words without a lawyer login;
  tickets are 32 hex (old 8-hex still open), 20 unknown numbers in 10 min block look-ups for 10 min;
  `/api/ask` takes 1 running + 3 waiting, then 429. Login: 5 free wrong tries, then 2..60 s waits, lock at 15.
- Benchmark: `eval_rag/README.md`. Grades in `eval_rag/grades/` are the DEVELOPER's; legal accuracy is
  unverified until a lawyer grades. Never report 90% without lawyer labels.
- Offline tests that must pass: `python -B -m pytest tests -q -p no:cacheprovider` (no Ollama needed).

# LexSentinel — Legal Knowledge Guardian

## Permanent architecture decision (set by the owner, 2026-12-01)

"LexCrew is the only production legal RAG system. LexSentinel is an independent maintenance layer that reuses
existing legal storage, existing vector indexes, existing ingestion, existing embeddings, existing retrieval
infrastructure, and existing multi-agent orchestration. Creating a second RAG, vector database, document
warehouse, or duplicate ingestion pipeline is prohibited without explicit user approval."

In practice:
- LexSentinel has **no database of its own**. Its working tables, all named `lexsentinel_*`, live inside the
  existing `judgments_aws/index/judgments.db`. Do not create another database file, collection or index.
- It stores **ids, pointers and decisions only**: no text of an Act or judgment, no titles of held documents,
  no vectors. Passages and titles are read from the library when a person asks to see them.
- Its write connection is locked (`store.py`): SQLite refuses any change to a table not named `lexsentinel_*`.
- Approval of a document is the chatbot's own lawyer review queue. Ingestion is the library's own commands.

## What LexSentinel is for

It looks after the library the chatbot answers from: what is missing, what is out of date, what is no longer
good law. It works apart from question answering. The chatbot never imports `lexsentinel`, and keeps working
when LexSentinel is stopped or broken.

Six pillars: Roots (find gaps from what the library itself cites), the Eye (watch official sources), the Verifier,
the Immune System (overruled and doubted judgments), the Time Machine (which law and which words applied on a date),
the Knowledge Engine (`run --maintain`, the Coverage page). All are built in part; what each does and does not do
yet is in `docs/lexsentinel/IMPLEMENTATION_STATUS.md`.

## Parts (`lexsentinel/`)

| File | Job | Uses a model? |
|---|---|---|
| `corpus.py` | read-only reader of the three stores, by their own ids | no |
| `extract.py`, `normalize.py` | find citations with rules; write them in one comparable form | no |
| `scan.py` | read every document once; safe to stop and restart | no |
| `resolve.py` | decide what the library holds; keep the gap queue and its history | no |
| `report.py` | the report, the queue, the citation graph, samples for hand checks | no |
| `collection.py` | Discovered → Source Found → Retrieved → Verified → Staged → Approved → Ingested | no |
| `ingest.py` | runs the library's own ingestion commands for an approved item | no |
| `assist.py` | second opinion on unclear references, through `llm.ask("SENTINEL", ...)` | yes, suggestions only |
| `signals.py` | optional "law not held" signal from the chatbot. Not connected yet | no |
| `team.py` | the coordinator, a LangGraph graph like `jallad_graph.py` | no |
| `store.py` | the `lexsentinel_*` tables and the write lock | no |

It reuses the chatbot's own citation code: the Pattern Library in `C:\RAG System\configs\legal_patterns.yaml`
and `judgments_aws/leading.py`.

## Rules LexSentinel must keep

- A failed look-up is never "missing" by default. The six results are: available, potentially_missing,
  ambiguous, unresolved, unsupported, extraction_failure.
- A judgment matches by neutral citation, S.C.R. citation, or both party names plus the year. Never by one name.
- An Act matches by its significant words and its year. An Act cannot be cited before it was passed.
- High Court and foreign judgments are counted as "unsupported" and not queued (the owner chose no High Courts).
- Only sites in `lexsentinel/source_policy.json` are official. Other sites are hints only.
- A language model may suggest. It may not verify, approve, or change a status.
- History rows are added, never changed or deleted. A person's dismissal of a gap stands.
- If a store cannot be read, nothing that depends on it is decided.

## How to run

```
"C:\RAG System\.venv\Scripts\python.exe" -B -m lexsentinel run          # read, decide, report
"C:\RAG System\.venv\Scripts\python.exe" -B -m lexsentinel report
"C:\RAG System\.venv\Scripts\python.exe" -B -m pytest lexsentinel/tests -q -p no:cacheprovider
```

The tests must pass before any LexSentinel change is accepted. They need neither Ollama nor the real library.

## At the start of every LexSentinel session

1. Read this file.
2. Read `docs/lexsentinel/PROJECT_CONTEXT.md`, then `IMPLEMENTATION_STATUS.md`.
3. Read `ARCHITECTURE.md` and `DECISIONS.md` for the part you will touch.
4. Look at the code itself before trusting any of the above.

At the end, update `IMPLEMENTATION_STATUS.md` with what was tested. Code that is written but not tested is not done.

## Current state

See `docs/lexsentinel/IMPLEMENTATION_STATUS.md` for what works, the numbers from the last full run, known
weaknesses and what is next.

Summary on 2026-12-01 (evening): Roots runs on the whole library; coverage 57.5% of all citations (78.9% of those
clear enough to check), shown live at http://127.0.0.1:8765/coverage. IPC, CrPC 1973 and the Constitution were
added through the library's own ingestion; the Indian Evidence Act 1872 is still missing (no official PDF here).

## Changes made to `C:\RAG System` (owner-approved, 2026-12-01)

Three lines in `configs/hierarchy_schema.yaml` and a `margin_heading` form in `src/legal_rag/ingest/structure.py`
(see `git diff` there; not committed). They changed the chunker hash, so `data_v2` was re-ingested and re-indexed.
Any further parser change: test it in a sandbox on the whole corpus first (TESTING_STRATEGY.md), back up `data_v2`,
stop the app, then `legal-rag ingest` and `legal-rag index --variant full` with LEGAL_RAG_DATA_DIR / CORPUS_DIR
pointed at `data_v2` / `corpus`.

Second owner-approved change (2026-12-01 evening, for State law; not committed; backups `*.bak_before_state_law`):

- `ocr.py` and `extract.py`: a new setting, `extraction.ocr.drop_legacy_indic_layer`, off by default. When it is on and a page's script is Indian but its text layer is Latin letters (a legacy font, or a publisher's English OCR of a Hindi scan), and Hindi OCR is not kept, the page's text is dropped. The page is labelled `legacy_font_layer:<script>`.
- `structure.py`: a new setting, `layout.bare_number_alone`, off by default. In the headless form, a number alone on its line ("1.") counts as a Section when the next line starts like Section text.
- `structure.py`: a new setting, `layout.end_of_body_after_enacting_formula`, off by default. When the enacting formula is near the start of a document, the end of the body is looked for only after it. This is for State gazettes, Karnataka especially, that print the Statement of Objects and Reasons before the Act.
- Tests: 4 new tests in `tests/unit/ingest` (`test_ingest_ocr.py`, `test_ingest_structure.py`).
- The live `configs/` was not changed, so `library/acts` behaves exactly as before.
- The settings are switched on only in `_archive/configs_v3_sandbox/`. **That sandbox is the State-law library being prepared** (`_archive/data_v3_sandbox`, `_archive/corpus_v3_sandbox`), so do not delete it. See `docs/INGEST_V3_STATE_LAW.md`.
  **Checked 2026-12-02: these three folders are no longer on disk** (the whole old `_archive` was removed some time
  before 00:44 that night; it is not in the Recycle Bin). To rebuild the sandbox: the source PDFs are in
  `library/source_data`, the duplicate decisions in `library/source_data/dedupe_v3`, the settings in the doc above.
- Code changes are not part of the stage hash. After changing `structure.py`, bump `layout.sandbox_v3_structure_revision` in the sandbox config.

More tests that must pass:
- `"C:\RAG System\.venv\Scripts\python.exe" -B -m pytest tests/unit -q` run inside `C:\RAG System` (the parser)
- `LEXSENTINEL_REAL=1` then `pytest lexsentinel/tests/test_real_library.py` (17 hand-verified cases)

## Milestone 3 (2026-12-01 afternoon): audit fixes and the Eye

- The Eye: `python -m lexsentinel eye scan --source indiacode --snapshots <folder of saved pages>`, then `eye report`
  and `eye review`. Discovery only. **India Code's Terms of Use forbid automated access without written permission:
  do not fetch indiacode.gov.in from code** (this includes `C:\LexCrew_Librarian\fetch_act.py`) until the owner records
  permission or an API Setu registration in `lexsentinel/source_policy.json`.
- The library's Act copies were obtained 2026-11-18 (`source_policy.json` `library.acts_obtained`); update it when
  Acts are re-downloaded.
- Write protection is SQLite defensive mode + the authorizer (`store.lock`). One LexSentinel run at a time
  (`lexsentinel.lock`), and never while the library's own `index.py` / `legal-rag index` runs.
- 50 tests (`pytest lexsentinel/tests`) + 17 real-library cases (`LEXSENTINEL_REAL=1`) must pass.
- Known data error: 96 neutral citations shared by different judgments (`docs/lexsentinel/NEUTRAL_CITATION_CONFLICTS.md`).


## Milestone 4 (2026-12-01 evening): Verifier, Immune System, Time Machine, Supreme Court source
- Commands: `verify <item>`, `immune alerts|impact|review|check-known`, `timeline build`,
  `law-at "<law>" <section> <date>`, `eye scan --source sc_opendata` (permitted, live), `run --maintain` (the weekly job).
  Details: `docs/lexsentinel/PHASES_VERIFIER_IMMUNE_TIMEMACHINE.md`.
- Only a person sets a judgment's standing (`immune review`); treatment words only raise alerts.
- LexSentinel takes the library's `data_v2/.lock` while writing; `legal-rag ingest/index` refuse while it runs, and vice versa.
- Tests: 65 automated + 25 real-library must pass.

## Milestone 5 (2026-12-01 late afternoon): a real candidate, dated Act texts, e-Gazette, ADM Jabalpur
- `queue evidence <item>` prints everything a person needs before signing off: gap, source, sha256, provenance
  (archive index + git), legal status, Verifier, and the planned ingestion. `verify <item>` now exists as a command.
  Item 1 (Industrial Disputes Act, 1947) waits at "retrieved" for **a person** to sign "verified":
  `docs/lexsentinel/CANDIDATE_INDUSTRIAL_DISPUTES_ACT.md`.
- Dated Act texts: `timeline version-add <pdf> --act "<Act>" [--url <official>] --by <name>`, `timeline versions "<Act>"`,
  `timeline version-confirm <id> --by <person>`, `law-text "<Act>" <section> <YYYY-MM-DD>`. Versions are pointers
  plus sha256 and are never changed. The text is read from the original file, and only from a copy that is exact on
  that date. The Disaster Management Act, 2005 has two registered copies (as on 2023-10-31 and 2026-05-15).
- e-Gazette: `eye scan --source egazette --snapshots <folder of Gazette PDFs>`. No live access, and none for
  sci.gov.in either (`docs/lexsentinel/EYE_SOURCE_POLICIES.md`).
- Reader rules `roots-7` (a case named without a citation; "Suppl." citations; who did the overruling: DECISIONS
  D40, D41, D44). All 46 known overruled judgments raise an alert; a person decides each. LexSentinel refuses to start while
  `judgments_aws/index.py`, `process.py`, `step2_judgments.py` or `step3_judgment_search.py` runs. Those scripts still
  cannot see LexSentinel's lock: do not start them while LexSentinel runs.
- Tests: `pytest lexsentinel/tests` (79) + `LEXSENTINEL_REAL=1` real-library set (35): all must pass.

## Milestone 6 (2026-12-01 evening): the autonomous operations engine
- Modes: `python -m lexsentinel observe | maintain | test [--tier full] | implement | validate [FIX] | cycle | tick | status`
  and `schedule show|install|remove|enable|disable|run`. Guide: `docs/lexsentinel/AUTONOMOUS_OPERATIONS.md`.
  Settings: `lexsentinel/ops_policy.json` (it cannot enable a source).
- The engine observes, tests, and develops fixes in isolation. It never verifies, approves, ingests, changes a
  standing, enables a source, or merges a patch: those are listed as pending human decisions.
- Autonomous fixes live on branches `lexsentinel/auto/*` in worktrees under `%LOCALAPPDATA%\LexSentinel\work`. Never
  merge one without the owner. The scheduled task is not installed unless the owner installs it.
- `judgments_aws/index.py build` and LexSentinel now take the same lock (`judgments_aws/library_lock.py`).
- Real-library tests run with `LEXSENTINEL_READONLY=1`. Never let a test run call `testing.run` on the real
  `lexsentinel/tests` (it would start itself again; a guard variable `LEXSENTINEL_TESTRUN` stops that).
- Shell heredocs on this machine mangle backslashes: write Python with regexes through the editor tools.
- Tests: `pytest lexsentinel/tests` (156) + real-library set (35); `python -m lexsentinel test` compares with the baseline.
- Folder tidy-up (2026-12-01): old trial and backup folders were moved to `_archive/`. On 2026-12-02 those old
  contents were no longer on disk (including `data_v2_backup_before_parser_fix` and the judgment-database backup of
  30 Nov). `_archive/` itself was deleted from File Explorer on 2026-12-02 at 02:32 and no longer exists.
  **The restore point for the live library is `C:\LexCrew_Backups\LexCrew_library_2026-12-01_1629.zip`** (Acts data,
  Act PDFs, judgment database and vectors as they were on 1 Dec at 16:29, under the old folder names).

## LexSentinel connected to the chatbot (2026-12-02)
- `core/judgment_standing.py`: the chatbot reads (read-only, never imports `lexsentinel`) a person's decisions
  (`lexsentinel_precedent_status`), `overruled.json`, LexSentinel alerts (each sentence re-checked; strong evidence only)
  and the curated list's status notes. Hide = overruled.json + a person's overruled/reversed; everything else is a
  caution ("LATER JUDGMENTS:" note in Insight, a caution for the person, a note in Sources). Only a person hides more.
- `core/section_map.py`: old IPC / CrPC / Evidence Act section -> BNS / BNSS / BSA from `lexsentinel_section_map`
  (a computed comparison table, never called official). Nexus pins the new section ("Section 318 BNS") when the person
  names an old one; Insight adds "NOW:" notes; weak rows are never stated as "is now". 124A, 377, 497 have no row.
- LexSentinel reader rules are `roots-8` (voice of "overruled", narrow "modified"): DECISIONS D53, D54.
- Benchmark set `old` (O01-O11, questions that name old sections): `run_eval.py old`.

## Search model on the NPU (2026-12-02)
- `core/npu_search.py`: question vectors (e5-base) run on the Intel NPU through OpenVINO (installed in `vendor/openvino`,
  not in the venv); hooked in `researchers.Researchers.__init__`. Frees about 0.5 GB of the graphics card.
  Off: `LEXCREW_NPU_SEARCH=0`. Converted model and compile cache: `library/npu_models/` (rebuilt when missing).
- Start-up compares 3 test questions with the original (cosine >= 0.9995) or stays on the graphics card; errors at
  question time use the original model, 3 in a row switch the NPU off. Checked on 119 benchmark questions: same first
  Act and judgment every time, top-10 about 9.9 of 10 the same.
- The reranker stays on the graphics card: on the NPU it was 20x slower (8.5 s vs 0.4 s for 30 passages).
