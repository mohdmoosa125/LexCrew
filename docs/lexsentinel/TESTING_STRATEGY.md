# LexSentinel: testing

## The command

```
"C:\RAG System\.venv\Scripts\python.exe" -B -m pytest lexsentinel/tests -q -p no:cacheprovider
```

About 4 seconds. Needs neither Ollama nor the real library: `conftest.py` builds a tiny library with the same
layout (a `judgments.db` with `cases` and `chunks`, a `data_v2` folder read through the real `legal_rag` chunk
store, a `judgments_all` folder with a damaged line in it). It does need the chatbot's Python, because the
extractor uses the chatbot's own Pattern Library.

These tests must pass before any LexSentinel change is accepted.

## What each file proves

**`test_extract.py`** (unit): judgments with parallel reports are one reference; two judgments in a row are
not merged; a report in a footnote is joined to its names; reports standing alone; High Court and foreign
reports are told apart; names without a report and garbled names are set aside; Acts, sections, and wording
that names nothing; margin letters cleaned; articles of the Constitution but not of the Limitation Act; rules
and notifications; a repeated reference is counted once; party names agree strictly or only loosely; an Act's
identity is its words and year.

**`test_roots.py`** (integration, the whole run on the tiny library):
- the reader lists the library by its own ids, survives a damaged line, and cannot write;
- every kind of reference gets the right result (16 cases, including "the Companies Act in 1970 is not the 2013 Act");
- the queue rows carry evidence; only real gaps are collectable; the graph and "who cites this" work;
- running again changes nothing, even when every document is read again (same rows, same history count);
- the library's own tables are exactly as before, no file appears except the log, no table holds text or
  vectors, and SQLite refuses UPDATE, DELETE, DROP, CREATE, ALTER, ATTACH and file pragmas on anything else;
- a gap closes when the library gets the document, and the history keeps both lines and cannot be edited;
- an unreadable store is reported and nothing is called missing because of it; with no library database,
  LexSentinel stops and creates nothing.

**`test_safety.py`**:
- only official sites and real gaps can be collected; no stage can be skipped; a model cannot verify;
- approval is the chatbot's real `review_queue` module (pointed at a temp folder), and a rejected ticket
  rejects the document;
- approved documents get the library's own commands (`step2`/`step3` for judgments, `legal-rag ingest` and
  `index` for Acts), refused while the app runs, and "ingested" still needs the library to hold the document;
- a person's dismissal survives later runs;
- the model only suggests; with Ollama down nothing is lost;
- the chatbot signal keeps only the name of a law and never raises, even on a broken database;
- no chatbot file imports `lexsentinel`; no LexSentinel file imports a vector store or embedding library or
  opens any database but the library's;
- the coordinator is a real LangGraph graph.

## Checks on the real system (done by hand, results in `IMPLEMENTATION_STATUS.md`)

1. **Code untouched.** sha256 of every tracked file before the work and after.
2. **Stores untouched.** For `judgments.db`: a fingerprint of the content of every existing table (`cases`,
   `chunks`, `bundles`, the keyword-index tables) before the first write and after the full run. The file's own
   bytes do change, because new tables were added to it; the existing tables must not. For every other store:
   sha256 of the files before and after.
3. **Chatbot alive.** The running app answers `/api/info` before and after.
4. **Accuracy.** A random sample of the queue checked by hand: `python -m lexsentinel audit --status
   potentially_missing --kind case --n 40`.
5. **Acceptance.** The four laws known to be absent (Constitution, Indian Penal Code, Code of Criminal
   Procedure, Evidence Act) must be at the top of the missing-laws list.

## What is not tested

- The real ingestion commands were never run by LexSentinel. `ingest.py` is tested with a stand-in runner only.
- No question was put to the live chatbot during this work: doing so creates a real ticket in the lawyer's
  queue. The chatbot's own test scripts and `eval_rag` were not re-run, because no chatbot file was changed.
- `assist.py` was tested with a stand-in for the model. See the status file for whether a real Ollama run was done.

## Regression rule for later phases

Before touching any chatbot file (Phase 7 will), run the chatbot's own scripts first and after:
`test_llm_settings.py`, `test_jallad_brain.py`, `test_citation_checker.py`, and `eval_rag/run_eval.py` with the
app closed.

## Added 2026-12-01 (milestone 2)
- `test_real_library.py`: 17 hand-verified cases against the real library (set `LEXSENTINEL_REAL=1`). Add every
  newly verified example here; never change an expected value to make a test pass.
- Before any change to the ingestion settings or parser in `C:\RAG System`: run it in a sandbox
  (`LEGAL_RAG_CONFIG_DIR`, `PYTHONPATH` to a copied `src`, a separate `LEGAL_RAG_DATA_DIR`) on the whole corpus and
  compare every Act's section list with `data_v2/provisions/structure_diagnostics.jsonl`. Accept only if nothing is lost.
  Then `pytest tests/unit` in `C:\RAG System`, `legal-rag eval-ingest`, and a search test through `researchers.Researchers`.

## Added 2026-12-01 (milestone 3)
- `test_eye.py` (13 tests): discovery from real India Code pages (fixtures captured 2026-12-01), nothing reaching
  the library, repeated and incremental scans, changed file/size/hash, duplicates, unclear identity, unreadable
  pages, live access refused without permission, rate limit/retry/timeout/official-host/page-cap with a simulated
  clock, review by a person only, scan only when due.
- Audit fixes in `test_roots.py` (11 more refused attacks on the lock) and `test_safety.py` (7 tests).
- Live checks done by hand: the Eye on the real library with saved pages; `suggest --top 3` against real Ollama.


## Added 2026-12-01 (milestone 4)
`test_sc_source.py` (simulated bucket, real parquet), `test_immune.py`, `test_timemachine.py`, Verifier and
post-ingestion tests in `test_safety.py` (real small PDFs made in the test), index-exclusion and M2 tests. The
real-library set gained 5 point-in-time questions and 3 well-known overrulings.

## Added 2026-12-01 (milestone 5)
- `test_versions.py`: margin-layout reading. Registration refuses an undated copy, an unofficial site, the wrong Act
  and a file the archive records with another sha256. Versions are never changed, replaced or dropped. The exact
  version is chosen per date, or none when an amendment falls in between. A changed file is never shown. Only a
  person can confirm a copy.
- `test_egazette.py`: a Gazette copy read for what it prints; no live access; an amending Act flags a library copy that
  does not list it, and stops flagging it once the copy does.
- `test_immune.py`: a case named without a citation; "Suppl." does not split a citation.
- `test_safety.py`: the ingestion plan uses the library's naming; LexSentinel will not start while
  `judgments_aws/index.py` runs.
- Real world (not simulated):
  - the Industrial Disputes Act candidate (item 1) taken to "retrieved" with a Verifier pass;
  - the Disaster Management Act versions registered and read on six dates;
  - the whole library read again with rules `roots-5`;
  - e-Gazette PDFs in `C:\Data\2 Central Acts` scanned.
