# LexSentinel: decisions

Do not reverse one of these without writing down why. Newest last.

**D1. One library, no second store (owner's decision, 2026-12-01).**
"LexCrew is the only production legal RAG system. LexSentinel is an independent maintenance layer that reuses
existing legal storage, existing vector indexes, existing ingestion, existing embeddings, existing retrieval
infrastructure, and existing multi-agent orchestration. Creating a second RAG, vector database, document
warehouse, or duplicate ingestion pipeline is prohibited without explicit user approval."
The first design had its own SQLite file (`lexsentinel_data/lexsentinel.db`). It was corrected before any
such file was created in the project.

**D2. LexSentinel's tables live inside `judgments.db`, named `lexsentinel_*`.**
It is the only relational database the project has. Tables are created with `CREATE TABLE IF NOT EXISTS`, the
way `judgments_aws/index.py` creates its own. The DDL stays in `lexsentinel/store.py` so no pipeline file had
to be edited. Cost: the file grows, and rebuilding the index from scratch removes these tables.

**D3. The write connection is locked to its own tables.**
An SQLite authorizer refuses any change to a table not named `lexsentinel_*`, and refuses ATTACH, VACUUM and
file-level pragmas. A bug in LexSentinel cannot alter `cases` or `chunks`. The reader uses a separate
read-only connection.

**D4. Pointers, not copies.**
No document text, no titles of held documents. Evidence is "document id + piece number + the citation as
written"; the passage is read from the library when shown.

**D5. Reuse the chatbot's citation rules, with stricter matching where gap-finding needs it.**
Acts and sections are found by the Pattern Library; judgments are matched with `leading.py`. Two differences,
both on purpose: (a) an Act name must match a title's significant words exactly, not merely be contained in
it, because "Arbitration Act" is not "Arbitration and Conciliation Act"; (b) a judgment found by the index
must also agree on both parties in full. The chatbot's looser rules suit a user's question; they would hide gaps.

**D6. The citing document's date is evidence.**
An Act cannot be cited before it was passed. "The Companies Act" in a 1970 judgment is not the 2013 Act. This
is arithmetic, so no model is involved. It is not applied when the citing document is itself an Act, because
an amended Act may name later Acts.

**D7. Six results, and "missing" is never the default.**
available, potentially_missing, ambiguous, unresolved, unsupported, extraction_failure. A nearly-matching
library judgment makes a reference ambiguous, not missing.

**D8. High Court and foreign judgments are "unsupported": counted, not queued.**
The owner chose not to hold High Court judgments. Queuing them would reverse that. The count stays visible
as a measure of demand.

**D9. Things that name nothing are counted, not stored.**
"The said Act", a bare "Section 13", "X v. Y" with no report or year. They cannot be checked against the
library, and storing millions of them would only add noise.

**D10. Parallel citations merge; names alone never do.**
Two reports are one judgment only when printed side by side, from different law reports, a year apart at most.
If that would put two reports from the same series together, the group is split and noted.

**D11. Approval is the chatbot's lawyer review queue; ingestion is the library's own commands.**
LexSentinel files a ticket with `review_queue.new()` and waits for `decide()`. `ingest.py` runs
`legal-rag ingest` and `index`, or `step2_judgments.py` and `step3_judgment_search.py`, and refuses while the
app is running. "Ingested" is set only when the library is seen to hold the document.

**D12. The model suggests only.** See `AGENT_ROLES.md`.

**D13. The coordinator is a LangGraph graph, separate from the chatbot's.**
Same framework, own graph. The chatbot must not depend on LexSentinel.

**D14. The scan uses worker processes; one process writes.**
Reading and pattern matching are spread over workers. Each batch is written whole or not at all, in short
transactions, so the running chatbot is never blocked.

**D15. `Paths.state_db` exists for tests and dry runs only.**
It lets the rules be tried on the real library without writing to it. The command line never sets it. It is
not a way to give LexSentinel its own database.

**D16. Tests are pytest files in `lexsentinel/tests`.**
The project's other tests are scripts that need Ollama. These need neither Ollama nor the real library, so
they can run before every change.

**D17. `SENTINEL` is not added to `llm.AGENTS`.**
That would change the Settings page and an existing file. The model is set with `SENTINEL_MODEL` in `.env`.

**D18. Parser fixes go into the library's own ingestion, narrowly, after a sandbox regression (2026-12-01).**
The owner asked for it. Each change was tried on a copy of the settings and code against all 863 Acts; it was
accepted only when no existing Act lost a section. A looser heading rule (digits before `.--`) was rejected: it
created false sections in the IPC and changed another Act.

**D19. A few known misses are accepted rather than loosening the parser.** CrPC s.437 and 200 and Constitution
Article 370 use heading forms that a general rule would also match in other Acts' running text.

**D20. Statute facts live in `lexsentinel/legal_facts.json`, each with a source.** Former titles and replaced Codes
only. The replaced-Code rule applies with a 10-year margin, because proceedings under an old Code continue for years.

**D21. The coverage page reads LexSentinel's tables directly and does not import LexSentinel.** The chatbot must keep
working if LexSentinel is broken (D13); the page then says "not available".

**D22. The real-library regression set runs only on request (`LEXSENTINEL_REAL=1`).** The normal tests must not need
the 5 GB database.

**D23. No automated access to India Code without permission (2026-12-01).** Its Terms of Use forbid "any automated
means ... without our express written permission". The Eye reads pages a person saved; live access stays off in
`source_policy.json` until the owner records written permission or an API Setu registration. The earlier
`C:\LexCrew_Librarian\fetch_act.py` falls under the same rule.

**D24. The library's copy date is a recorded fact** (`source_policy.json` `library.acts_obtained`, from the PDFs'
file dates), not the manifest's `corpus_snapshot`, which proved misleading (it produced 15 false amendments).

**D25. A near title is "uncertain identity", never "new".** Spellings differ between India Code and the library.

**D26. SQLite defensive mode plus the authorizer.** The authorizer alone could be bypassed through a temp-schema
PRAGMA (audit H1). Only the three history guard triggers may be created; nothing may be renamed.

**D27. One LexSentinel run at a time** (a lock file beside the database), and never alongside the library's own
indexing (resolve holds the write lock for minutes).


**D28. LexSentinel holds the library's own single-writer lock (`data_v2/.lock`) while it writes.** The lock file is the
library's own; taking it is how two writers are kept apart (index rebuild exclusion).

**D29. The AWS Open Data copy of Supreme Court judgments is a permitted live source, but a discovery source**, not proof
of an official text.

**D30. "Verified" needs a Verifier record that is not "fail" plus a named person; "ingested" needs post-ingestion proof.**

**D31. Precedent standing is set only by a person** (`immune review`). Treatment words are evidence for an alert, never a status.

**D32. Law events are append-only** (database triggers), like the history. Dates are recorded only when printed or listed
in `legal_facts.json` with a source; assent, commencement and repeal stay separate.

**D33. One maintenance command (`run --maintain`)** for a scheduled task; sources that do not permit automation are
skipped, never forced.

## Milestone 5 (2026-12-01, late afternoon)

**D34. Staging makes no copy.** The ingestion plan gives the file the library's own name (`The_<Title>_EN.pdf`). The
retrieved file stays where it is until an approved ingestion copies it. There is no staging store.

**D35. Act versions are pointers, never text.** A version is an official copy that prints its "as on" date. It is
recorded as file + sha256 + printed date + source + provenance in `lexsentinel_act_versions`, which only takes new
rows (no update, no delete, no replace). The text is read from the original file when asked, after its sha256 is
checked. If the file changed, an identical copy recorded at registration or git's copy of the bytes is used.
Otherwise the version is "unavailable" and nothing is substituted.

**D36. A section's words are given for a date only when a version is exact then:** no amendment printed in any
registered copy's footnotes ("Ins. by Act 10 of 2025 … (w.e.f. 9-4-2025)") took effect on that section's pages
between the date asked and the version's date. Otherwise the answer says so and lists the amendments. LexSentinel
never assembles text that no source printed. This is deliberately cautious: every footnote on the section's pages counts.

**D37. Registration runs on automatic checks; a person confirms.** A copy that is not the library's own can be
registered by LexSentinel after the checks (official source, archive sha256, printed date, title and Act number). It
is shown as "not yet confirmed by a person" until `timeline version-confirm --by <person>`. A model cannot confirm.

**D38. Commencement dates come from the commencement footnotes in the library's copies** ("21st day of November,
2025 — vide Notification No. S.O. 5320(E) …"), read from the original PDFs because the library's stored text has no
footnotes. Commencements in parts keep each date with the provisions it names.

**D39. e-Gazette and sci.gov.in: no live access.** e-Gazette is silent about automated access; the Supreme Court's
searches are behind CAPTCHAs. e-Gazette is read from downloaded Gazette PDFs. An amending Act there is checked
against the library's copy of the Act it amends: is the copy's printed date later, or does it list the amending Act?
(EYE_SOURCE_POLICIES.md)

**D40. A case named without a citation** ("ADM Jabalpur must be and is accordingly overruled") counts only for strong
words (overruled, partly overruled, not good law / per incuriam). It counts only when the same document cites exactly
one judgment under that name. It is marked "by name".

**D41. An alert may link a citation the resolver keeps apart** ("(1976) 2 SCC 521") when the parallel-citation index
gives exactly one library judgment for it **and** the same citing judgment also cites that judgment directly. Only
the alert changes; the citation's status does not.

**D42. LexSentinel refuses to start while the library's unlocked writers run** (`judgments_aws/index.py`,
`process.py`, `step2_judgments.py`, `step3_judgment_search.py`), found among running Python processes. They cannot
see LexSentinel's lock, so the opposite direction (starting one of them during a LexSentinel run) must still be
avoided by hand.

**D43. Verifier: an Act from before 1950** with "It is hereby enacted as follows" that "extends to the whole of India"
is central.

**D44. Who did the overruling (reader rules `roots-7`).**
- "Y has / had / have overruled X" names X as the case overruled. It is linked only when X comes right after the
  word ("overruled X", "overruled the view taken in X", "overruling its earlier decision in X").
- "had overruled the preliminary objection … relying upon X" links nothing.
- "the doctrine of prospective overruling", "cannot be deemed to have overruled" and "cannot be said to have been
  overruled" link nothing.

All of this was found by hand-checking real alerts after rules `roots-5`. Alerts about judgments the library holds:
832 under `roots-5`, 794 under `roots-7` (the wrong ones above are gone; all 46 known overrulings are still caught).
Alerts about judgments the library does not hold are counted separately (730).

## Milestone 6 (2026-12-01, evening): the operations engine

**D45. The engine's bookkeeping is more `lexsentinel_*` tables in `judgments.db` (layout 8),** not a new store.

**D46. The engine reports human decisions; it never takes them.** Verification, standing, version confirmation,
staging, approval, ingestion, enabling a source and applying a patch appear as findings with `needs` set.

**D47. Autonomous code changes live only on a branch `lexsentinel/auto/<n>` in a worktree outside the project.**
Because LexSentinel's files are not committed yet, the workspace gets a copy of them as a baseline commit on that
branch. The result is a patch file. Nothing is merged, pushed or deleted by the engine.

**D48. A repair may edit only `lexsentinel/*.py`, never a test or settings file,** at most 80 lines, at most 3
attempts, and never again for the same evidence. The local model answers with a whole corrected function.

**D49. Tests against the real library run read-only** (`LEXSENTINEL_READONLY=1`; a different table layout is refused,
not migrated). A patched copy of the code runs its unit tests with no library at all.

**D50. One lock for every writer of the library:** `judgments_aws/library_lock.py`, an operating-system lock on
`library.lock`, taken by `index.py build` and by every LexSentinel run.

**D51. The scheduled task is installed only by the owner.** It runs `tick`, which starts what is due and nothing else.

**D52. Baselines are recorded by a named actor** and re-recorded by a person after an approved ingestion.

## 2026-12-02: precise precedent alerts (reader rules `roots-8`)

**D53. A strong treatment word goes to one judgment, chosen by voice; when unsure, to none.** (`extract._careful`;
the words: overruled, partly overruled, not good law / per incuriam / not a binding precedent, reversed, modified.)
Purpose: the chatbot may show these alerts to people as cautions, so a wrong alert costs more than a missed one.
- Passive and list forms ("X was / has since been / stands overruled", "X, which was overruled", "[2019] 5 SCR 579 –
  overruled", "(2019) 9 SCC 209 overruled Para 6", "X is per incuriam", "X does not lay down the correct law") go to
  the citation or case name **closest before** the word, and only when nothing but joining words lies between
  ("(supra)", "'s case", "which has since been", page headers and margin letters). A long gap, another name, or
  "whereby / wherein ... was overruled" gives nothing.
- Active forms ("this Court overruled X", "Y overruled the view taken in X", "Y, which overruled X", "overruling X",
  "Y has overruled X") go to the case **right after** the word, never to Y. "Overruled the objection" gives nothing.
- "Not good law" phrases always look backwards. "Cannot be treated / accepted as (constituting) a binding precedent",
  "is not a binding precedent" are now "not good law".
- Dropped: a counsel's submission, contention or argument, "whether X is good law", "assuming that X stands
  overruled", what a High Court "proceeded" on; a name that sits inside another phrase ("the law laid down in
  Sibbia's case are per incuriam", "the scope of Sibbia were per incuriam"); "a Constitution Bench in Y, overruled;
  X"; "reversed by this Court" (that is a lower court's decision); "the concept / doctrine of per incuriam".
- A case named without a citation counts only through the same rules, only when one of its words can pick out a case
  (not "Union of India", "Co. Ltd.", "Para 3"), and only when the same document cites one judgment under that name.
- A treatment printed next to a High Court report ("2018 SCC OnLine Mad 2332") is never evidence against a Supreme
  Court judgment, even if the resolver tied the two (immune.py).

**D54. "Modified" is a change, shown as an alert.** Counted only in narrow forms: the law-report list form
("<citation> – Modification in", "<citation> modified"), "directions issued in X ... are modified",
"modifications in the directions issued in X", "this Court has modified the directions issued in X", "X stands
modified". Never "the order / judgment / sentence of the High Court is modified" or "this Court modified the
sentence". In `immune.py` it raises an alert on the same levels as the negative words (`ALERTING`), and the alert
says `changed_only` when "modified" is the only evidence, so the chatbot can say "modified" rather than
"overruled". It does not mean "no longer good law"; a person still decides the standing.
