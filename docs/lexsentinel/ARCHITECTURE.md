# LexSentinel: architecture

## One picture

```
            THE LIBRARY (the only one)                         LEXSENTINEL (no store of its own)
  data_v2/  Acts (JSONL, Chroma, bm25)      --read-->   corpus.py   read-only reader, original ids
  judgments.db  cases, chunks               --read-->   extract.py  rules: judgments, Acts, sections,
  judgments_all/  earlier 2026 set          --read-->               articles, rules, notifications
                                                         normalize.py  one comparable form
  judgments.db  lexsentinel_* tables  <--write only--   scan.py     one document at a time, restartable
  (inside the same file, new tables only)                resolve.py  held or not? queue + history
                                                         report.py   report, graph, samples
  review_queue/  lawyer tickets       <--ticket------   collection.py   the reviewed road
  legal-rag ingest / step2 / step3    <--commands----   ingest.py   approved items only
  llm.ask (Ollama)                    <--suggest-----   assist.py   second opinion
                                                         team.py     coordinator (LangGraph)
```

## The steps of a run (`python -m lexsentinel run`)

1. **Catalogue.** List the documents in each store (id, kind, year, a fingerprint of the text). Mark
   documents held twice. A store that cannot be read is reported and left as it was.
2. **Extract.** For each document that is new, changed, or was read under older rules, find its references
   and replace that document's rows in one step. Worker processes do the reading; one process writes.
3. **Decide.** Compare every distinct reference with the library, read fresh from the stores.
4. **Queue.** One gap per authority not clearly held. New gaps are added, changed ones noted in the history,
   vanished ones closed with the reason. Nothing is deleted.
5. **Report.**

## What is stored (inside `judgments.db`, all tables named `lexsentinel_*`)

| Table | One row is | Notes |
|---|---|---|
| `_docs` | a library document, by its own id | reading state only. No title, no text |
| `_forms` | one way a law or judgment is written | the citation as written, and its parsed parts |
| `_mentions` | document → reference | the citation graph. Where it was found is a pointer (piece number) |
| `_authorities` | a law or judgment that is cited | held ones point to the library document and carry no title |
| `_cite_index` | law report → authority | lets a closed gap say what it became |
| `_gaps` | the discovery queue | id, citation as written, normalized form, first document and place, evidence, dates, status, priority, stage, retries |
| `_collection` | a candidate source for a gap | url, site, file fingerprint, who verified, review ticket |
| `_history` | one change | append-only: database triggers refuse UPDATE and DELETE |
| `_problems`, `_duplicates`, `_signals`, `_runs`, `_meta` | | `_meta` holds the layout number |

The write connection has a lock (`store._only_own_tables`, an SQLite authorizer): any change to a table not
named `lexsentinel_*` is refused by SQLite itself, as are ATTACH, VACUUM and pragmas that change the file.

## How a reference is decided

**Judgments.** Reports printed side by side are one judgment. A group is looked up by neutral citation, then
S.C.R. citation, then both party names with the year (a year either side is allowed, since reports are often
dated later). Exactly one library judgment: available. More than one: ambiguous. None, but a judgment of
that year has nearly the same names: ambiguous, with the candidate. Otherwise the law report tells the court:
Supreme Court with names: potentially missing. Supreme Court without names: unresolved. High Court, Privy
Council, Federal Court, foreign: unsupported. A Supreme Court report dated before 1950: extraction failure.

**Acts.** An Act's identity is its significant words plus its year. With a year given, it is held or it is
not. With no year, every Act of that name is a candidate (held ones, and ones other documents cite with a
year at least three times), and the date of the citing judgment removes Acts passed later. One left: that
Act. None left: an earlier Act of that name, potentially missing. Several left: ambiguous. Short forms such
as "T.A.D.A." are unresolved. A year given by fewer than three documents, beside a held Act of the same name,
is treated as a possible misprint.

**Sections.** Only when the Act is named right beside the section. If the Act is held and its copy has no
such section: potentially missing section.

**Constitution, rules, notifications.** Articles count for the Constitution only when the passage speaks of
the Constitution. Rules and regulations need a year. A notification needs its number and date.

## Failure handling

| If | Then |
|---|---|
| LexSentinel crashes or is never run | the chatbot is unaffected: it never imports this package |
| a store is missing or damaged | reported in `_problems`; nothing depending on it is decided |
| one document cannot be read | recorded; the others are read; it is retried next run |
| the run is stopped half way | finished documents are kept; the next run continues |
| Ollama is not running | suggestions wait and are retried later |
| `judgments.db` is missing | LexSentinel stops. It never creates a database |

## Known limits of this design

- Because the tables live inside `judgments.db`, rebuilding that index from scratch also removes them. The
  citation graph can be recomputed by running again; human decisions and history would be lost. Export the
  queue first (`report --json`, `report --csv`).
- Only one program can write to `judgments.db` at a time. Do not run LexSentinel together with
  `judgments_aws/index.py` or `headnotes.py`.

## Added in milestone 3 (2026-12-01)
- The Eye: `lexsentinel/sources/` (adapters) and `eye.py` (coordinator). Tables `lexsentinel_source_items` (one row
  per document a source showed; classification, library match, evidence, a person's review) and
  `lexsentinel_source_scans` (each scan: mode, pages read and their fingerprints for incremental scans, outcome).
  See EYE_ARCHITECTURE.md.
- Write protection: SQLite defensive mode + the authorizer (`store.lock`); history guarded against UPDATE, DELETE,
  REPLACE, DROP and RENAME.
- `lexsentinel.lock` beside the database while a run works.


## Added in milestone 4 (2026-12-01)
Tables (layouts 4-6): `lexsentinel_verifications`, `lexsentinel_treatments`, `lexsentinel_precedent_status`,
`lexsentinel_law_events` (append-only), `lexsentinel_section_map`. Modules: `verify.py`, `immune.py`, `timemachine.py`,
`sources/sc_opendata.py`. Team graph: cataloguer_and_extractor, gap_finder, [second_opinion], [maintainer],
health_analyst. See PHASES_VERIFIER_IMMUNE_TIMEMACHINE.md.

## Added in milestone 5 (2026-12-01)
- Table (layout 7): `lexsentinel_act_versions`. It holds dated official copies of an Act as pointers (file, sha256,
  printed "as on" date, source, provenance), never text, with no update, no delete and no replace.
- Modules:
  - `versions.py`: register a copy, read section N on a date, choose the copy that is exact then.
  - `candidate.py`: the evidence pack for a collection item.
  - `sources/egazette.py`: Gazette PDFs already downloaded; no live mode.
- Time Machine: reads commencement footnotes and list-style repeals ("The following enactments shall stand repealed
  … (c) …").
- Reader (`extract.py`, rules `roots-5`): "Suppl."/"Supp."/"Vol." no longer end a sentence; a case named without a
  citation is linked within the same document (D40).
- Immune alerts: corroborated parallel-citation links (D41).
- `store.run_lock` refuses to start while the library's unlocked writers run (D42).
- The Coverage page lists dated Act versions.
