# LexSentinel: implementation status

Last updated 2026-12-01. Phase 1 (Roots) is built and has been run on the whole library.
"Works" below means: covered by a passing test, or run on the real library with the result checked.

## What works

| Step | State | Evidence |
|---|---|---|
| 1. Read-only corpus reader | works | tests; read all 40,049 documents; the reader cannot write |
| 2. Citation extractor | works, with known noise | tests; 1.27 million pieces read in 3 min 25 s |
| 3. Citation normalizer | works | tests |
| 4. Citation graph | works | tests; 697,026 document-to-authority links stored |
| 5. Gap finder | works; accuracy being measured | tests; spot checks below |
| 6. Discovery queue (idempotent, with history) | works | tests; a second `resolve` on the real library changed nothing |
| 7. Report, JSON and CSV export, graph, "who cites this" | works | tests; used on the real library |
| 8. Reviewable collection queue | rules work; never used for a real document | tests only |
| Approval through the chatbot's lawyer queue | works in tests against the real `review_queue.py` | no real ticket has been filed |
| Ingestion through the library's own commands | planned commands tested with a stand-in | **never run for real** |
| Second opinion from the local model | works with a stand-in model | **never run against real Ollama** |
| Chatbot signal | works in tests | **not connected to the chatbot** |

Tests: 30 pass (`python -m pytest lexsentinel/tests`), including attacks on the write lock.

## The last full run (rules `roots-2`, 2026-12-01 03:17 to 03:27)

**Read:** 860 Acts and notifications, 38,404 Supreme Court judgments, 785 of the 1,017 earlier 2026 judgments
(232 are second copies of judgments in the main store and were skipped). 1,270,038 pieces of text.
Reading took 3 min 25 s with 6 worker processes; deciding took 2 min.

**Found:** 1,218,028 references, written 272,613 different ways, to 132,721 different laws and judgments.
Set aside without storing, because they name nothing by themselves: 551,129 ("the said Act", a bare
"Section 13"), 159,574 party names with no report or year, 59,691 sections not beside their Act, 58,220
"Articles" not of the Constitution, 1,215 names the scan garbled.

**Result of each reference** (times written):

| Result | References | Share |
|---|---|---|
| found in the library | 368,263 | 30.2% |
| probably missing | 490,813 | 40.3% |
| could be more than one thing | 151,713 | 12.5% |
| not clear enough to check | 178,955 | 14.7% |
| outside this library (High Court, foreign, pre-1950) | 28,194 | 2.3% |
| read wrongly | 90 | |

The low "found" share is mostly four laws: the Constitution alone accounts for 190,975 references.

**The queue:** 105,458 open gaps.

| | Acts | Judgments | Rules, regulations | Sections | Notifications | Constitution |
|---|---|---|---|---|---|---|
| probably missing | 4,396 | 5,381 | 1,553 | 1,206 | 385 | 1 |
| could be more than one thing | 593 | 7,377 | | | | |
| not clear enough to check | 37,782 | 24,952 | 7,445 | | 196 | |
| outside this library | | 14,112 | | | | |

**Laws most cited that the library does not hold** (documents citing): the Constitution of India 15,567;
Indian Penal Code 1860: 8,810; Indian Evidence Act 1872: 3,274; Industrial Disputes Act 1947: 1,548; Land
Acquisition Act 1894: 1,493; Companies Act 1956: 1,382; Income-tax Act 1961: 1,368; Income-tax Act 1922:
1,049; Government of India Act 1935: 717; Code of Criminal Procedure 1973: 681 (plus 4,504 documents that say
"Cr.P.C." with no year, listed as unclear between the 1898 and 1973 Codes); Arbitration Act 1940: 645;
Criminal Procedure Code 1898: 549; Motor Vehicles Act 1939: 474; Consumer Protection Act 1986: 461;
Prevention of Corruption Act 1947: 425.

**Judgments most cited that the library does not hold:** Kerala SRTC v. Susamma Thomas, (1994) 2 SCC 176
(60 documents); Eradu v. State of Hyderabad, AIR 1956 SC 316 (55); Bhagat Ram v. State of Punjab, AIR 1954 SC
621 (52); Kalyan Chandra Sarkar v. Rajesh Ranjan, (2004) 7 SCC 528 (48); State of U.P. v. Sukhbasi, AIR 1985 SC
1224 (46); Atley v. State of U.P., AIR 1955 SC 807 (39); ABL International v. Export Credit Guarantee Corpn.,
(2004) 3 SCC 553 (35).

**The same document held twice:** 5 pairs of *different* Acts whose files are byte-identical (a wrong download:
one Act of each pair is really missing), 6 pairs with the same title and year, and 328 judgments held under
the same neutral citation in more than one place (239 of them once in each judgment store).

**Acceptance test (set before the run):** the four laws known to be absent must top the list. Result: the
Constitution, the Indian Penal Code and the Evidence Act are first, second and third; the two Codes of Criminal
Procedure are tenth and twelfth, with most "Cr.P.C." references in the unclear list between them. Passed.

## Accuracy

**My own spot checks (not independent):** the top five "missing" judgments and the top twelve "missing" laws
were looked up in the library by title. None is held. All are true gaps.

**What the first full run showed, and was fixed before this one.** The first run (rules `roots-1`) was
discarded before anyone used it, because at full scale it was wrong in three ways a 1,500-document trial had
not shown:
1. A citation was judged on the spelling used by the first document that cited it. When that spelling was
   garbled or cut short, a judgment the library holds was listed as missing (Direct Recruit Engineering
   Officers' Association, B.C. Chaturvedi, Rameshwar, Rayavarapu Punnayya). Now every spelling is kept and tried.
2. "IPC" and "The Indian Penal Code, 1860" were treated as two different candidates, so 6,000 documents'
   references were wrongly "could be more than one thing". A short form now takes the identity of its Act.
3. 32,000 of 41,000 "missing Acts" were named by a single document, mostly scanning damage. A law named by
   one document only, the cut-off tail of a longer name, and a rare year beside a common one are now "not clear
   enough to check" instead of "missing".

**Independent audit:** see the section at the end of this file.

## Safety evidence (2026-12-01)

| Check | Result |
|---|---|
| Content of every existing table in `judgments.db` (cases, chunks, bundles, keyword index), fingerprinted before the first write and after the last | identical |
| Every other store file (Acts chunks, documents, provisions, judgment vectors, earlier judgment files), sha256 before and after | identical |
| Files created outside `lexsentinel/`, `docs/`, `CLAUDE.md` | one log file, `judgments_aws/index/lexsentinel.log` |
| New database files, vector indexes, copies of documents | none |
| Chatbot code changed by this work | none |
| Chatbot answering while LexSentinel wrote | yes: `/api/info` answered during the run, and an evaluation run by someone else at the same time answered all 50 of its questions with judgment results and no search failure |

Two things to know about that last row:
- Five chatbot files did change during the session (`analysis.py`, `opposing.py`, `test_opposing_counsel.py`,
  `eval_rag/questions.py`, `eval_rag/run_eval.py`, between 02:23 and 02:56). They are other work that was going
  on at the same time. LexSentinel did not touch them and none of them mentions it.
- The first four questions of that evaluation were very slow (11 to 33 minutes each; the rest took about 23
  seconds). A local model job, `finetune/distill/gen_local.py`, was using the graphics card until 04:13, which is
  when the slowness ended. LexSentinel uses no graphics card, but its scan does use six processor cores for about
  four minutes and overlapped the first of those questions. **Run LexSentinel when the chatbot is not busy.**

`judgments.db` grew from 5.16 GB to 5.65 GB (the 13 `lexsentinel_*` tables).

## Known weaknesses

1. **Near-matches wait for a person.** 7,377 cited judgments "could be more than one thing"; for 2,461 of them
   one library judgment has nearly the same names and year. The local model's second opinion has not been run.
2. **No repeal dates.** "Cr.P.C." in a 1990 judgment is listed as unclear between the 1898 and 1973 Codes,
   because LexSentinel knows when an Act was passed but not when it ended. Phase 4 fixes this.
3. **Real but rarely cited Acts are hidden.** The one-document rule puts 37,782 Act names in "not clear enough
   to check". Most are scanning damage; some are real State Acts.
4. **Scanned text.** 1950s to 1990s reports have margin letters, split words and misread characters. Names
   damaged beyond recognition go to "not clear" rather than "missing".
5. **Law reports are not checked against the library.** The library knows a judgment's neutral and S.C.R.
   citations, not its SCC or AIR citations. A judgment cited only by SCC or AIR report, with names that do not
   match, cannot be found even if it is held.
6. **Foreign material.** A Canadian "S.C.R." citation looks like an Indian one. English and American Acts are
   listed as missing Acts.
7. **Missing sections (1,206)** may be old numbering or repealed sections, not gaps.
8. **Rules without a year, and "Article" outside a passage that mentions the Constitution, are ignored.**
9. **Storage.** Rebuilding `judgments.db` from scratch removes LexSentinel's tables; export the queue first.
10. **Never run for real:** ingestion, a lawyer ticket, the model's second opinion, the chatbot signal.
11. **Renamed Acts.** An Act cited by an old title (the Commercial Courts Act, 2015 by its original long title)
    is listed as missing. Needs a table of former titles.
12. **Initials damaged by the scan** ("L.T.C." for "L.I.C.") are not recognised.

## Next

1. Finish the independent audit and the code review that the usage limit interrupted (below).
2. The owner or a lawyer looks at the top of the queue: `python -m lexsentinel gaps --status potentially_missing --kind law`.
3. Decide which missing laws to obtain first. The Constitution, the Indian Penal Code, the Evidence Act and
   the Code of Criminal Procedure account for most of the gap, and copies of three of them are already on this
   computer (see the project memory about `C:\Data\law-data-2026-11-30`).
4. Phase 2 (the Eye), per `IMPLEMENTATION_PLAN.md`.

## Hand audit and code review (2026-12-01, after the usage limit)

The automated independent audit and the three automated code reviewers were stopped twice by the account's usage
limit (weekly limit, resets 3 Dec) and returned nothing. Both were then done by hand. **This is not independent:
the same person (Claude) wrote and checked the code.** Re-run the automated audit when the limit resets (the batches
and script are described in TESTING_STRATEGY.md).

**Hand audit of random samples, each item looked up in the library by title:**

| Sample | Checked | Right | Wrong |
|---|---|---|---|
| "missing" judgments (random) | 13 | 11 | 2: Rain Calcining (report printed 2 years after the decision), L.I.C. v. CERC (scan read "L.I.C." as "L.T.C.") |
| judgments matched to the library (random) | 15 | 14 | 1: Anmol matched to Ashok Bhoi (the library gives both the neutral citation 2025 INSC 256) |
| Acts matched to the library (random) | 20 | 20 | 0 |
| "missing" Acts and Rules (random) | 20 | 16 | 4: "Bombay Re-organisation Act" (held without the hyphen), "N of the Industrial Disputes Act" (stray letter), "Commercial Courts, Commercial Division ... Act, 2015" (the Commercial Courts Act's old long title), "Mumbai Municipal Corporation Act, 1988" (probably 1888) |

Rough rates from these small samples: about 85% of "missing" judgments and 80% of "missing" laws are real gaps;
about 95% or more of matches to the library are right. Small samples: treat these as rough.

**Fixed after the audit (each has a test):** two judgments with the same neutral citation are one judgment only if
their names agree too; when one citation number fits several judgments, the names decide; a report printed 2-3
years after the decision makes a near match ("could be more than one thing"), never "missing"; a hyphen after a
short prefix (re-, co-, non-...) is dropped and any other hyphen is a space; a stray single letter before an Act
name is dropped. After the fixes, a re-run closed 7,600 wrong gaps; open gaps 103,848.

**Library data error found:** the judgment library gives the same neutral citation to different judgments (at least
2025 INSC 256: ANMOL v. UNION OF INDIA and STATE OF CHHATTISGARH v. ASHOK BHOI). Worth checking in `judgments_aws`.

**Hand code review of the write lock.** Probing found four ways around it, now closed and tested: a trigger on
LexSentinel's own table whose body deletes library rows (SQLite refused to run the body, but the trigger would
have stayed in the file), a temporary trigger, ANALYZE (writes statistics that change how the chatbot's searches
run) and REINDEX on library indexes. No library row was ever changed; the fingerprints confirm it.

**Not yet reviewed by anyone else:** scan.py's worker processes, collection.py, ingest.py.

## Final numbers (rules roots-3, 2026-12-01 10:37)

References: found 370,517 (30.4%), probably missing 489,826, could be more than one thing 151,807, not clear 177,662,
outside the library 28,113, read wrongly 90. Open gaps 103,848, of which probably missing: Acts 4,366,
judgments 5,093, rules 1,304, regulations 253, sections 1,184, notifications 385, the Constitution.
The earlier tables in this file (rules roots-2) are close to these; the lists of most-cited gaps are unchanged
except that wrongly listed judgments dropped out.

## Step 2 of the plan: adding the missing laws (2026-12-01, afternoon)

Done through the library's own ingestion (`legal-rag ingest`, `legal-rag index --variant full`), app stopped and
restarted with the owner's permission. Backup: `data_v2_backup_before_four_laws/`. Logs: `data_v2_ingest_four_laws.log`,
`data_v2_index_four_laws.log`. eval-ingest passes.

| Law | Source (official, fingerprint checked against C:\Data\INDEX.csv) | Result |
|---|---|---|
| Indian Penal Code, 1860 | mha.gov.in/files/acts_rules_documets/IPC1860.pdf | **added**: 503 sections, 627 pieces; the chatbot's search finds s.302 and s.498A exactly |
| Code of Criminal Procedure, 1973 | mha.gov.in/.../ccp1973.pdf | **not added**: the ingestion recognised only 17 of ~484 sections in this layout; taken out again |
| Constitution of India | legislative.gov.in, 2026 English version | **not added**: the ingestion does not know "Articles"; it kept 9 pieces and dropped 13,116 lines |
| Indian Evidence Act, 1872 | none on this computer; India Code no longer lists it (repealed 2024) | **not added** |

Effect (LexSentinel re-run): the IPC gap (8,812 documents) closed; references the library can answer rose from 30.4% to 39.0%.

New finding: the ingestion missed some IPC sections whose PDF text starts with an amendment mark (`1*[34. Acts done ...`):
34, 153A, 14, 20, 24, 30, 182, 121A, 376DB. Their text is in the library but filed under the section before
(s.34's text is in the piece for s.32), so an exact "Section 34 IPC" question does not match. 161, 165, 165A are
genuinely repealed (1988). Fixing this, and teaching the ingestion Articles and the MHA CrPC layout, means changing
`C:\RAG System` (chunking / hierarchy schema), which re-processes all Acts: needs the owner's decision.

## Milestone 2: knowledge completion (2026-12-01, evening)

### Parser change in the library's own ingestion (`C:\RAG System`, owner-requested)
Tested first in a sandbox (copied settings and code, separate output folder) on 47 Acts, then on all 863:
**860 existing Acts unchanged, IPC gained sections and lost none.** The package's unit tests pass.
Backups: `data_v2_backup_before_parser_fix/` (data, plus the two original files in `rag_system_originals/`);
`C:\RAG System` is a git repository, so `git diff` shows the exact change (3 setting lines, 34 code lines, not committed).

| Change | File | Effect |
|---|---|---|
| A footnote mark may precede a section number (`1*[34.`) | `configs/hierarchy_schema.yaml` section_start | IPC: s.34, 153A, 14, 182 ... found |
| A heading may end with `.--` after a quote (`"Court of Justice".--`) | heading_terminator | IPC: s.14, 20, 24, 30 ... |
| The Constitution's body starts at "WE, THE PEOPLE OF INDIA" | body_start | Constitution: 4 → 502 Articles, 12 Schedules |
| A heading printed as a margin note and repeated in the body | `src/legal_rag/ingest/structure.py` margin_heading | CrPC (MHA printing): 16 → 470 sections |

Result per law: IPC 1860 549 sections (s.376DB is not in this older MHA copy; 121A missed); CrPC 1973 470 of 484
(437, 200 and 12 others missed: plain-full-stop headings; 41A not in this pre-2009 copy); Constitution 393 of 395
numbered Articles (238 repealed; 370 missed), all 12 Schedules. BNSS 531, BSA 170, BNS 358: complete, unchanged.
The Constitution is stored with the parser's "S." labels: Article 21 is "S. 21". "Article 21" is found by meaning
(top result), not pinned as an exact reference, because the citation rules know "Section" not "Article".

**Indian Evidence Act, 1872: still not added.** No PDF on this computer; India Code no longer lists repealed Acts.
Needed: an official PDF (legislative.gov.in or mha.gov.in) placed in `C:\Data`, then the usual ingestion.
Its link to the BSA 2023 needs the IEA → BSA table in `C:\Legal RAG\Legal-Rag-ver_4\data\mappings\mapping.csv`.

### Roots accuracy
- Damaged initials ("L.T.C." for "L.I.C.") give a near match ("could be more than one thing"), never a sure match.
- Former titles (`lexsentinel/legal_facts.json`): the Commercial Courts Act's original long title.
- Replaced Codes: "Cr.P.C." with no year in a document dated 1984 or later is the 1973 Code (the 1898 Code
  applied until 1974; 10-year margin). 27,450 CrPC references now resolve; 1,018 from the transition years stay
  "could be more than one thing"; 2,982 that name the 1898 Code stay missing (it is not held).
- Regression set from verified examples: `lexsentinel/tests/test_real_library.py`, 17 cases, all pass.

### Coverage now (LexSentinel run after the change)
| | Before this milestone | Now |
|---|---|---|
| Citations pointing to something held | 30.4% (370,517) | **57.5% (701,121)** |
| Of citations clear enough to check | 43% | **78.9%** |
| Probably missing | 489,826 | 187,020 |
| Constitution (15,567 docs), CrPC 1973, IPC | missing | held |

Top missing laws now: Indian Evidence Act 1872 (3,278 documents), Industrial Disputes Act 1947 (1,563), Land
Acquisition Act 1894 (1,493), Companies Act 1956, Income-tax Acts 1961 and 1922, Government of India Act 1935.
1,381 Acts from before 1950 are cited and not held. 96 neutral citations are given to more than one judgment in the
library (about 41 to different judgments: a data error in `judgments_aws`).

### Coverage dashboard
`/coverage` in the LexCrew app (`coverage_pages.py`, `web/coverage.html`, two lines in `webapp.py`). It reads the
`lexsentinel_*` tables read-only, does not import LexSentinel, and caches for 60 s. All numbers come from the database.

### The Eye
Design only: `EYE_ARCHITECTURE.md`. Nothing is fetched.

## Milestone 3: reliability audit and the first official-source adapter (2026-12-01, afternoon)

### Independent audit
A separate reviewer (given the code and a 12-point checklist, not my conclusions) reproduced every finding on
temporary databases. Fixed, each with a test:

| | Finding | Fix |
|---|---|---|
| H1 | The write lock could be bypassed: `PRAGMA temp.writable_schema=ON` then editing `sqlite_master` (a trigger that empties `cases`; a rewritten table schema) | SQLite defensive mode on every LexSentinel connection; settings checked before the temp shortcut; `sqlite_sequence` no longer writable |
| H2 | History not append-only: `INSERT OR REPLACE` overwrote a row; the guard triggers could be dropped | a third guard refuses re-using an id; history table and guards cannot be dropped or renamed; only the three guard triggers may ever be created |
| M1 | a re-run wiped a person's dismissal reason | kept |
| M3 | two runs could overlap | one-run-at-a-time lock file (`lexsentinel.lock` beside the database; stale after 3 h) |
| M4 | citation details kept from whichever document was read first | parallel citations merged from every document |
| M5 | ingestion could copy a file swapped after verification; no timeout; a failure left the file | copy under a temp name, hash, then rename; re-check before commands; 3 h timeout; output logged; added file removed on failure |
| L1 | `https://evil.com\@indiacode.nic.in` counted as official; `javascript:` accepted | backslash, @, spaces, control characters and non-http(s) schemes refused |
| L2 | "AIR ... SCW" counted as a High Court report | Supreme Court Weekly is a Supreme Court report |
| L4 | one malformed date stopped a whole run | skipped |
| L5 | an approved or ingested item could be "rejected" | refused |
| L6 | renaming LexSentinel tables, other triggers | refused |

Not fixed (recorded): **M2** a person's decision does not follow a gap whose id changes when new parallel
citations appear (rare; needs a gap-alias design); **M3 second half**: `resolve` holds the write lock on
judgments.db for its 2-3 minutes, so the library's own `index.py` (5 s timeout) would fail if run at the same
time: never run them together; L3 (reads before the write transaction), L7 (log rotation), L8 (a hung Ollama can
stall `suggest` up to ~18 min), L9 (`signals.py` would make the chatbot write to judgments.db: do not connect it
as is), L10 (citation strings up to 200 characters are stored: excerpts of citations, not document text).
Checked and sound: no SQL injection; the coverage page opens the database read-only and imports no LexSentinel;
lawyer approvals of LexSentinel tickets never become reusable chatbot answers; nothing ingests by itself.

### The 96 neutral-citation conflicts
See `NEUTRAL_CITATION_CONFLICTS.md`. All 96 are different judgments (215 in all, each with its own S.C.R. report)
given one neutral citation; 70 groups were decided on different days (a source-data error). Nothing merged or deleted.

### Tests that had never run
- The 17 real-library regression cases: run with `LEXSENTINEL_REAL=1`: **17 pass**.
- The model's second opinion against real Ollama (qwen2.5:7b): **works** (3 suggestions in 8 s; statuses unchanged;
  one suggestion was wrong, Land Acquisition (Amendment) Act 1984, which is why it only suggests).
- Still never run for real: ingestion of an approved document, a real lawyer ticket, the chatbot signal.

### The Eye (India Code)
Built: adapter interface, India Code adapter, coordinator, two tables (`lexsentinel_source_items`,
`lexsentinel_source_scans`, layout 2; layout 3 adds the history guard), CLI `eye scan|report|review`, `--incremental`,
`--if-due`, Coverage page rows.
**India Code's Terms of Use forbid automated access without written permission**, so live scanning is off and
the adapter reads saved pages. LiveTransport (rate limit, retries, timeout, official host, page cap) is tested
with simulated responses only.
Real check: the three India Code pages captured during the investigation, against the real library:
**25 Acts observed: 1 new (The Bankers' Books Evidence Act, 2026 — the library holds only the 1891 Act),
2 uncertain identity (The Indian Institute(s) of Management Act, 2017; the Viksit Bharat — G RAM G Act, 2025:
spelt differently from the library's titles), 22 unchanged.** A first version reported 15 "potential amendments":
false, because it took the manifest's 2026-06-01 as the library's copy date; the real download date (2026-11-18)
is now recorded in `source_policy.json`.

### Tests
LexSentinel 50 pass (+17 real-library when switched on: 67 in total). Chatbot: `/api/info` answers;
`test_answer_writer.py` unchanged (0 of 10 wrong sentences accepted, 6 of 7 sound kept). Library: Acts chunk file
fingerprint equals the one the index was built from; judgment tables compared with the original baseline (see below).
- Judgment tables (cases, chunks, bundles, keyword index) compared with the original 2026-12-01 baseline after milestone 3: **identical**.


## Milestone 4: full directive, phases 1-7 (2026-12-01, evening)

| Phase | Built and tested | Not done / blocked |
|---|---|---|
| 1 Reliability | M2 (a decision follows a judgment whose id changes); LexSentinel takes the library's own `data_v2/.lock` while it writes, so it and `legal-rag ingest/index` can never overlap; ingestion runs under LexSentinel's run lock | `judgments_aws/index.py` takes no lock: never run it with LexSentinel |
| 2 The Eye | Supreme Court source (`sc_opendata`, AWS Open Data, permitted): live, 2 requests per weekly scan, ETag change detection. Live run: 263 judgments of 2026 read, all already in the library (0 new); fingerprints of 77 year files saved | India Code live: blocked (Terms of Use); e-Gazette, sci.gov.in, High Courts: not started (terms to read first) |
| 3 Verifier | `verify.py`; required before "verified" | comparison with a second official copy (needs those sources) |
| 4 Approval to ingestion | post-ingestion verification, required before "ingested"; tested end to end with a simulated ingestion | never run with a real approved document (a person must approve one) |
| 5 Immune System | treatments, alerts, impact, person-only review; 93% recall on the 46 known overruled | holding vs. remark; citations without a law report (ADM Jabalpur) |
| 6 Time Machine | timeline (assent / commencement / repeal), 2,047 section maps, `law-at` | Gazette publication and amendment dates; text versions over time |
| 7 Knowledge engine | `run --maintain` (permitted due sources + timeline); Coverage page: discoveries, scans and failures, verification / approval queues, precedent alerts, timeline, ingestion history, freshness | the running app shows the new sections after its next restart; Windows scheduled task not created (owner's choice) |

Tests: 65 automated + 25 real-library (`LEXSENTINEL_REAL=1`) = 90 pass. Existing system: judgment tables identical to the
morning baseline; Acts chunk file unchanged; `C:\RAG System` unit tests pass; chatbot `/api/info` answers and
`test_answer_writer.py` unchanged (0 of 10 wrong accepted, 6 of 7 sound kept). LexSentinel tables: 20, layout 6;
`judgments.db` 5.67 GB. Details: PHASES_VERIFIER_IMMUNE_TIMEMACHINE.md.


## Milestone 5: a real candidate, dated Act texts, e-Gazette, ADM Jabalpur (2026-12-01, late afternoon)

"Real" below means it ran on the real library or real official files. "Simulated" means small made-up files in tests.

| Task | Done (real unless marked) | Not done / waiting |
|---|---|---|
| 1 A real ingestion candidate | Item 1, **The Industrial Disputes Act, 1947**: official source recorded (labour.gov.in), file from the owner's archive attached (sha256 `f9a4cf7e…c60b`, equal to the archive's `INDEX.csv`, committed in its git), Verifier **pass**, evidence pack (`queue evidence 1`), legal status from the library's own text (repealed 21 Nov 2025 by the Industrial Relations Code s.104, with savings). See CANDIDATE_INDUSTRIAL_DISPUTES_ACT.md | **Stops at "retrieved"**: a person must sign "verified", then staging, then a lawyer ticket. Nothing approved, nothing ingested |
| 2 Dated Act texts | `lexsentinel_act_versions` (layout 7), `versions.py`, `law-text`. **The Disaster Management Act, 2005**: copy as on 2023-10-31 (Legislative Department, from the archive) and as on 2026-05-15 (the library's). Read on six dates: s.2 before and after Act 10 of 2025 (w.e.f. 9-4-2025); s.8A absent before, present after; "not yet passed" before assent | One Act only. The 2023 copy is registered on automatic checks and not yet confirmed by a person. "As passed" Gazette copies are not registered as versions yet. Cautious by design: every amendment footnote on a section's pages counts |
| 2b Timeline | Commencement footnotes read from the original PDFs: **+370 commencement dates** with notification numbers (963 in all). List-style repeals: **+37** (168). 80 dated amendment events from the registered copy | Acts whose copies print no footnote keep the recorded fact (BNS, BNSS, BSA: 1 July 2024) |
| 3 The Eye | Policies of e-Gazette, sci.gov.in, the SCR portal and eCourts read and recorded (EYE_SOURCE_POLICIES.md). e-Gazette adapter for downloaded Gazette PDFs. Real scan of `C:\Data\2 Central Acts`: **1,505 Gazette Acts**; 522 already reflected or held; 754 not held (mostly amending and appropriation Acts); 153 listed more than once; 63 could not be checked (number not readable); **12 where the library's copy may be out of date** (three recent: MSME (Amendment) Act 2026, NCDC (Amendment) Act 2026, Central Excise (Amendment) Act 2025) | **No live access** to e-Gazette (silent) or sci.gov.in (CAPTCHA); India Code still off. The 12 and the 63 need a person |
| 4 ADM Jabalpur | Three causes found and fixed (rules `roots-7`): "Suppl." split a citation; a case named without a citation; an unlinked SCC citation. **46 of 46** known overruled judgments now raise an alert (43 before). Hand-checking then found and removed wrong alerts ("X has overruled Y" flagged X; "prospective overruling"; "overruled the objection"; "cannot be deemed to have overruled") | Alerts only: 794 on held judgments (166 strong, 418 single judgment, 97 headnote only, 113 questioned), 730 on judgments not held. A lawyer's submission ("X is per incuriam") can still read as the court's words: a person decides every one. No standing was changed |
| 5 Validation | `run --maintain` ran for real (read 40,052 documents, decide, Supreme Court source "not due", timeline, three sources skipped by policy). The real app started, `/coverage` and `/api/coverage` checked (versions, 1 waiting for verification), app stopped again | No Windows scheduled task (owner's choice) |

Also fixed while doing it for real:
- the `verify <item>` command was documented but missing;
- an approved file would have entered the library under its download name (now `The_<Title>_EN.pdf`);
- the Verifier did not recognise central Acts from before 1950;
- LexSentinel now refuses to start while `judgments_aws/index.py`, `process.py`, `step2_judgments.py` or
  `step3_judgment_search.py` runs.

Tests: **79 automated + 35 real-library = 114 pass.** Chatbot's own tests (Ollama, unchanged code path):
`test_llm_settings.py` pass; `test_answer_writer.py` 0 of 10 wrong accepted, 6 of 7 sound kept;
`test_citation_checker.py` planted errors removed 8/8, 4/4, 2/2; `test_relevance.py` 5/5 and 5/5.
Existing system: judgment tables (cases, chunks, bundles, keyword index) **identical** to the morning baseline; Acts
chunk file `39bd57c1a15c` unchanged and equal to the one the index was built from; no chatbot file imports
`lexsentinel`. LexSentinel tables: 21, layout 7.

Another session committed chatbot work in this folder during this milestone (Scribe checks, `health.py`, benchmark
files) and took `.claude/` and `_bmad/` out of git tracking. LexSentinel did not touch git.

### Next milestone
1. A person verifies item 1; lawyer approval; the first real ingestion with a backup, then the post-ingestion check.
2. More dated versions: confirm the 2023 copy; register "as passed" Gazette copies (the scan found 1,505); a second Act.
3. A person reviews the 12 possibly out-of-date copies and the strongest precedent alerts (`immune alerts`).
4. Owner decisions: India Code API Setu registration; whether to permit a weekly e-Gazette check.
5. Read the Act number from Gazette copies whose title line is an image (63 unchecked).


## Milestone 6: the autonomous operations engine (2026-12-01, evening)

Full description and evidence: AUTONOMOUS_OPERATIONS.md. "Real" means run on the real library and system.

| Part | Built | Real evidence | Not done / waiting |
|---|---|---|---|
| Operating cycle (`ops.py`; commands `observe`, `maintain`, `test`, `implement`, `validate`, `cycle`, `tick`, `status`) | every cycle, step and observation recorded (layout 8: 8 tables in `judgments.db`); circuit breaker; resume once after a restart; one cycle at a time | 7 real cycles; first observation 1,363 findings, repeat 0 new and all "unchanged" | the full `cycle` command was exercised mode by mode, not in one unattended run |
| Testing engine (`testing.py`) | 7 quick suites with recorded baselines; regressions, not just pass/fail; real-library checks read-only | baseline recorded; all 7 pass; a planted bug was reported as a regression | full tier (chatbot scripts, table fingerprints) built but not baselined on the real system; retrieval suite not built (no retrieval baseline exists) |
| Repair engine (`autofix.py`) | isolated git worktree and branch, guards, at most 3 attempts, patch for review, never merged | fix 12: `qwen2.5:14b` corrected a planted bug on attempt 1; validated "pass". Fixes 1 to 11 failed, were refused or not reproduced, and stayed isolated | the default model `qwen2.5:7b` failed this drill; using the 14b model needs the owner to set `SENTINEL_MODEL` in `.env` |
| Shared lock (`judgments_aws/library_lock.py`; `index.py build` and `store.run_lock`) | one operating-system lock for both programs | each refused while the other held the real lock file | `index.py build` itself was not run; non-Windows path untested |
| Scheduler (`schedule.py`) | install / remove / show / enable / disable / run of one Windows task that runs `tick` | installed, run by Task Scheduler ("finished without an error"), removed | **not installed now**: the owner's choice |
| Dashboard (`coverage_pages.py`, `web/coverage.html`) | "Autonomous operations": completed / recommended / waiting for a person | live page checked; the patch shows as "not applied" | not opened in a browser by the builder |

Tests: 156 automated (79 before + 77 new, covering the engine, testing, repair, lock, scheduler and dashboard) and 35
real-library, all passing in the last recorded run. Library: `library_invariants` and `index_consistency` pass
(judgment tables and Acts store unchanged). Chatbot: `health.py` reports Ollama and both libraries OK.

Left on the system by this milestone: 11 branches `lexsentinel/auto/*` and their folders under
`%LOCALAPPDATA%\LexSentinel\work` (drill workspaces, never merged; safe to delete by hand); `lexsentinel_schedule.log`.

Also changed at the owner's request (not LexSentinel): `ACCESS_LOGIN=off` in `.env` and a switch in `access.py`
open the lawyer's desk without a password.


## Precise precedent alerts, and "modified" (2026-12-02, reader rules `roots-8`)

Why: the chatbot is to show these alerts to people as cautions. Decisions D53 (who a treatment word is about) and
D54 ("modified"). Files: `lexsentinel/extract.py` (`_careful`, `_subject`, `_object`, new "modified" and "not a
binding precedent" forms), `lexsentinel/immune.py` (`ALERTING`, `changed_only`, High Court reports never count),
`lexsentinel/__init__.py` (`roots-8`), new `lexsentinel/tests/test_treatment_voice.py` (35 tests, both directions).

Tested: `pytest lexsentinel/tests` **191 pass** (35 real-library skipped there); real-library set with
`LEXSENTINEL_REAL=1 LEXSENTINEL_READONLY=1` **35 pass**; `immune check-known` **46 of 46** still alerted. The real
library was re-read and resolved with `run` / `run --force` (40,052 documents, about 12 minutes each). Only
`lexsentinel_*` tables were written; no decision or status was changed; nothing verified or approved.

Library judgments with an alert (overruled, partly overruled, not good law, reversed, modified):

| Level | Before (`roots-7`) | After (`roots-8`) |
|---|---|---|
| strong | 166 | 93 |
| single judgment | 418 | 191 |
| headnote only | 97 | 57 |
| total | 681 | 341 |
| questioned (doubted / referred) | 113 | 125 (some moved down from a negative level) |

Judgments the library does not hold: strong 16, single judgment 191, headnote only 119, questioned 64.
Evidence rows on held judgments: overruled 406, not good law 116, partly overruled 32, reversed 17, modified 4;
229 of them come through a case named without a citation ("by name").

Hand checks (one random evidence sentence read for each alerted judgment; "correct" = the sentence says that
judgment was overruled / modified / not good law, in the Court's or the reporter's words):
- 1st sample of 30 (first `roots-8` pass): 27 correct. Fixed after: a firm's "Co. Ltd." read as a name, counsel's
  "pointed out", a High Court's view ("proceeded that X was no longer good law"), "Para3" read as a name.
- 2nd sample of 30: 24 correct. Fixed after: "A Constitution Bench in Y, overruled; X", "submissions", a case-law list
  heading read as the object of "held per incuriam", "Mohd." read as a sentence end, a High Court report tied to a
  Supreme Court judgment.
- 3rd sample of 30 (seed 23, after the 4th pass): **26 of 30 correct (87%)**. Wrong: sc:2012_13_555_610_EN (N.R.
  Parmar: "assuming that ... stands overruled"), sc:S_1994_5_1_96_EN (Ismail Faruqui: "assuming without admitting"),
  sc:S_1996_10_266_272_EN (PSI Data Systems: "reversed by this Court" meant the Tribunal's decision),
  sc:1979_3_584_598_EN (Paramjit Singh: a numbered list of a party's points). The first three were fixed and the
  library re-read: Ismail Faruqui and PSI Data are no longer alerted; N.R. Parmar is still alerted, now on a true
  sentence ("the decision in N.R. Parmar is overruled", K. Meghachandra Singh 2022). Paramjit Singh remains.
- 20 of the judgments that lost their alert were read: 19 were wrong alerts; 1 true one was lost ("Hemalatha's case
  has been wrongly decided and must be overruled") and is caught again after a fix.

The named cases: false alerts gone for Kesavananda Bharati, Indore Development Authority v. Manoharlal, Supreme Court
Bar Association, New India Assurance v. Asha Rani, Standard Chartered Bank, Kedar Nath Singh, Gurbaksh Singh Sibbia,
Jacob Mathew, V. Kishan Rao. R.C. Cooper keeps one alert (single judgment): a 2014 case-law list prints
"1970 (3) SCR 530 stand overruled"; the words are there, a person should check it. **Rajesh Sharma (2017) is now
alerted** ("modified", single judgment, from Social Action Forum 2018: headnote and para 42; `changed_only`).

Not fixed:
- Martin F. D'Souza (2009) is still not alerted. V. Kishan Rao says its para 106 direction "cannot be treated as a
  binding precedent" and the rule now finds those words ("name:SOUZA"), but Kishan Rao never cites D'Souza with
  names next to a readable citation (the names end one piece, "2009 (3) SCC 1" begins the next; the headnote prints
  "2009 (3) sec 1"), so the name cannot be tied to a judgment. A. Srimannarayana (2013) names it only as "(supra)".
- A party's points set out as a numbered list without "submitted" / "contended" can still read as the Court's words.
- The words show what a judgment says; whether it binds is for the person reviewing (`immune review`).
