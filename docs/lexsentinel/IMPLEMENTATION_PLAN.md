# LexSentinel: implementation plan

Each phase must be testable by itself and must leave the earlier ones working. Nothing here creates a second
store: every phase keeps to `DECISIONS.md` D1.

## Phase 0. Audit and safety baseline: done

Storage map, entry points, fingerprints of code and stores before any change. See `PROJECT_CONTEXT.md` and
`TESTING_STRATEGY.md`.

## Phase 1. Roots: built (see `IMPLEMENTATION_STATUS.md` for what is tested)

| Step | Where |
|---|---|
| 1. Read-only corpus reader | `corpus.py` |
| 2. Citation extractor | `extract.py` |
| 3. Citation normalizer | `normalize.py` |
| 4. Citation graph | `lexsentinel_mentions`, `lexsentinel_authorities`; `report.graph`, `report.cited_by` |
| 5. Gap finder | `resolve.py` |
| 6. Discovery queue | `lexsentinel_gaps`, `lexsentinel_history` |
| 7. Report | `report.py`; `python -m lexsentinel report [--json] [--csv]` |
| 8. Reviewable collection queue | `collection.py`, `ingest.py` |

Still to do inside Phase 1:
- Raise the accuracy of the "potentially missing judgments" list (see known weaknesses in the status file).
- Have a lawyer or the owner go through the top of the queue and dismiss what is wrong.
- Run `suggest` on the unclear references when the graphics card is free.

## Phase 2. The Eye: watch official sources

Source adapters, one per site, each declaring how it may be read (feed, listing page, browser) after checking
the site's terms and robots file. New items become gaps at "Source Found". No downloads into the library.
Start with: Supreme Court judgments by date, India Code "recent Acts", e-Gazette.

## Phase 3. Verifier and Curator

Fetch from official sites into a holding folder, fingerprint, compare two official copies where they exist,
extract the details, stage. Reuse `C:\LexCrew_Librarian\fetch_act.py` if the owner agrees. First real use of
`ingest.py`: needs the app stopped, so plan a time with the owner.

## Phase 4. The Time Machine

Versions of a provision with publication, commencement and effective dates kept apart. Needs a decision first:
the Acts store holds one copy per Act, so versions need new columns or tables in an existing store. Ask the
owner before adding them.

## Phase 5. The Immune System

Treatment words (overruled, reversed, distinguished, doubted, followed, affirmed) are different things and
must stay different. Start from `judgments_aws/overruled.py`. Use the citation graph to list who relies on an
affected judgment. Every change of legal status goes to a person first. Nothing is deleted.

## Phase 6. Knowledge health

Freshness from evidence: last verified date, how often an Act changes, how often it is cited, how often the
chatbot retrieves it. No score that rests on a model's confidence alone.

## Phase 7. Feedback from the chatbot

Connect `signals.record()` to the researchers' "NOT IN THE LAW LIBRARY" notes. One line in `researchers.py`,
inside a try. Needs the owner's yes because it touches a chatbot file.

## Scheduling

There is no scheduler in the project. LexSentinel is run by hand. A Windows scheduled task running
`python -m lexsentinel run` nightly is the simplest next step once the queue is trusted.
