# LexSentinel: the autonomous operations engine (built 2026-12-01, milestone 6)

The six pillars now run as one recorded, repeating cycle. Nothing here is a second RAG, store or ingestion: the
engine's bookkeeping is eight more `lexsentinel_*` tables (layout 8) inside the existing `judgments.db`.

## The cycle

| Step | What it does by itself | Code |
|---|---|---|
| observe | Reads what changed in the library; scans every source the policy permits; reads Gazette PDFs already downloaded; records each look with a fingerprint and "first / changed / unchanged / blocked / failed" | `ops.py` (`step_library`, `step_sources`, `step_timeline`) |
| analyze | Keeps one prioritized list of findings: new, still open, resolved. Each says which human decision it needs | `ops.analyze` |
| test | Runs the suites and compares them with recorded baselines; reports regressions, not just pass or fail | `testing.py` |
| implement | For a failing unit test: develops a correction in an isolated git worktree with the local model, runs the tests there, and leaves a patch for review | `autofix.py` |
| validate | Tests every waiting patch again, including the real-library checks in read-only mode | `ops.step_validate` |

Commands (all through the existing `python -m lexsentinel`):

```
observe | maintain | test [--tier full] | implement | validate [FIX] | cycle     run one mode now
test --record-baseline --by "<who>"                                            record what "good" looks like
tick                                                                           start what is due (the scheduled task runs this)
status                                                                         health, recent cycles, pending decisions
schedule show | install | remove | enable | disable | run                      the Windows scheduled task
```

Settings: `lexsentinel/ops_policy.json` (observation every 7 days, tests every day, time limits, attempt limits,
which Gazette folders to read). It cannot enable a source; only `source_policy.json` can, and a person edits that.

## What the engine never does

Each of these stays with a person and appears on the Coverage page under "Waiting for a person":
signing a document as verified; recording a judgment's standing; confirming a dated version of an Act; staging,
approving or ingesting a document; enabling a blocked source; applying or merging a patch. A patch is never applied
by the engine: it stays on its own branch (`lexsentinel/auto/...`) in a folder outside the project.

## Safety built in

- **One cycle at a time:** an operating-system lock (`lexsentinel_ops.lock`), released automatically if the process dies.
- **One writer of the library at a time:** LexSentinel and `judgments_aws/index.py build` take the same lock
  (`judgments_aws/library_lock.py`, file `library.lock`). Each refuses to start while the other holds it.
- **No endless retries:** a source that fails 3 times in a row is switched off for 7 days and reported; a failed
  repair is not tried again unless the evidence changes; a repair gets at most 3 attempts; a cycle interrupted by a
  restart is resumed once.
- **Tests cannot change the library:** real-library checks run with `LEXSENTINEL_READONLY=1` (SQLite read-only; a
  different table layout is refused, never migrated). A patched copy of the code is tested with no library at all.
- **A repair cannot cheat:** it may edit only `lexsentinel/*.py`, never a test, a settings file or anything outside
  its workspace; at most 80 changed lines; the whole suite must pass and no test that passed before may fail.
- **Time limits** on every external step.

## What was demonstrated on the real system (2026-12-01)

| Acceptance point | Evidence |
|---|---|
| 1, 2 A complete observation cycle; real findings | Cycle 1: library (863 Acts, 38,404 judgments), 4 sources (3 blocked by policy and recorded so; the Supreme Court open-data source not yet due), 1,793 Gazette PDFs, timeline. 1,363 findings |
| 3 Repeating is idempotent | Cycle 2: every observation "unchanged", 0 new findings, Gazette folder not re-read |
| 4 Evidence and provenance kept | Each observation row has source, time, fingerprint, provenance and the scan record it came from |
| 5 Tests do not modify production | Judgment tables and the Acts store are themselves a test suite (`library_invariants`): unchanged |
| 6 A deliberate regression is detected | A planted bug in `normalize.section`: `test` reported "regression: test_act_identity_is_words_and_year passed in the baseline and now fails" |
| 7, 8 An isolated correction, validated | Fix 12: the local model `qwen2.5:14b` named the cause and corrected it on attempt 1; the failing test and the whole suite passed in the workspace; patch `fix-12.patch` (1 line). The planted bug was then undone by hand |
| 9 Failed patches stay isolated and are reported | Fixes 1 to 11 of the same drill failed (at most 3 attempts each), were refused as repeats, or were "not reproduced" (see below); each kept its evidence and presented nothing |
| 10 Human approval stays mandatory | Collection item 1 is still at "retrieved"; no standing, version or source was changed by any cycle |
| 11 Scheduler works; no overlap | The Windows task was installed, run by Task Scheduler ("finished without an error"; `tick` answered "nothing is due"), and removed. A second cycle started during a held cycle was refused |
| 12 Shared lock | On the real lock file: LexSentinel refused while `index.py` held it, and `index.py` refused while LexSentinel held it. A killed holder frees it. No rebuild was run |
| 13 Dashboard | The Coverage page shows the cycles in three groups: completed by the system / recommended / waiting for a person |
| 14 LexCrew healthy | See IMPLEMENTATION_STATUS.md, milestone 6 |

### What the repair drill taught (honest record)

The first eleven attempts failed, for five different reasons, and each was fixed in the engine rather than hidden:

1. The model was not shown the function that was wrong (an assertion fails in the test file, so the traceback never
   names the source). The engine now reads the failing line (`normalize.section(...)`) and shows that function.
2. The testing engine and the repair engine named tests differently (`a.b.test_x::t` and `a/b/test_x.py::t`).
3. Exact find-and-replace edits were too fiddly for a small model. It now answers with the whole corrected function.
4. It repeated the same wrong correction. It is now shown what it already tried.
5. The isolated copy lacked files that are not in git yet, and ran the unit tests in read-only mode, in which they
   cannot pass. Both corrected.

And one limit that is not the engine's: **the default local model (`qwen2.5:7b`) misdiagnosed this simple bug**, and
`qwen2.5:14b` got it right. The successful run used a temporary settings file naming the 14b model; the project's
`.env` was not changed.

## How to start and watch it

```
python -m lexsentinel cycle                 one full cycle now (about 15 minutes)
python -m lexsentinel status                what happened, what is due, what waits for a person
python -m lexsentinel schedule install      let Windows run "tick" every night at 03:30 (remove: schedule remove)
http://127.0.0.1:8765/coverage              the dashboard ("Autonomous operations")
```

The scheduled task is **not installed**: installing it is the owner's one-command choice. Note that a nightly
cycle uses the graphics card for a few minutes if a repair is attempted.

## Owner decisions

- Install the scheduled task (or not).
- Set `SENTINEL_MODEL=qwen2.5:14b` in `.env` if repairs should use the model that succeeded (it needs more memory).
- Review `fix-12.patch` if curious: it only undoes a drill bug that is already undone.
- The retrieval-quality suite is not built: no retrieval baseline exists yet (`eval_rag/benchmark/baseline.md` says
  "not measured"). The full test tier (chatbot scripts) is built but has not been baselined on the real system.
