# eval_rag: how LexCrew's answers are measured

**Legal accuracy is unverified.** Every grade in this folder was given by the developer reading the answer, not by a
lawyer. There are no lawyer-reviewed labels and no reference answers. No accuracy claim can be made until a lawyer
grades the answers.

## The question sets (`questions.py`)

| Set | Size | Role | Rule |
|---|---|---|---|
| DEV | 30 | tuning | used while fixing; may be looked at freely |
| LAY | 12 | tuning | everyday wording, missing data, wrong country; used while fixing |
| HOLDOUT | 12 | evaluation (locked) | run only to see whether fixes generalise |
| AREAS | 50 | evaluation (locked) | 50 questions across areas of law |

Locked means: do not write a rule, prompt line or threshold for a particular HOLDOUT or AREAS question, and do not
change these questions or their scoring rules.

An honest note: on 2026-12-01 the developer read the failures in HOLDOUT and AREAS while diagnosing general
problems. Those two sets are therefore no longer fully unseen. Before any accuracy claim, a new set is needed that
is written by a lawyer, graded by a lawyer, and never read while fixing.

The expected laws, judgments and key words in `questions.py` are also the developer's, not a lawyer's.

## How to run

Python: `"C:\RAG System\.venv\Scripts\python.exe"`. Run from the project folder. A set needs Ollama and the
graphics card; the report and the calibration need neither.

1. **A question set** (slow; uses the model):
   `python eval_rag\run_eval.py dev` (also `holdout`, `areas`, `lay`, `all` = DEV + HOLDOUT, `every` = all four).
   Add ids to run only those (`run_eval.py dev D01 D06`) and `--repeat 2` to run each question twice.
   Writes `eval_rag/results/<set>_<time>.json`, one entry per question.
2. **The retrieval benchmark** (search only; loads the search models):
   `python eval_rag\retrieval_bench.py eval_rag\results\<run>.json [more runs]`
   Reuses the search text of each question from the run and writes `eval_rag/results/retrieval_<time>.json`
   (hit@k, recall@k, precision@5, MRR, nDCG@10 for Acts and judgments).
3. **The benchmark report** (offline):
   `python eval_rag\benchmark.py NAME runs=a.json,b.json [retrieval=r.json] [grades=g.json] [tests=t.txt] [compare=old.json] [out=folder]`
   Writes `eval_rag/benchmark/NAME.md` and `NAME.json`. `compare=` adds a before/after table against another
   report's `.json` (N/A where a side has no measurement).
4. **The threshold calibration** (offline):
   `python eval_rag\calibrate_thresholds.py results\a.json [more runs]`
   Prints, for Acts and judgments and for tuning and held-out sets apart, what each score threshold would keep
   and drop, and ends with a recommendation line. It changes no code. Read the limits it prints first.

Tests: `python -B -m pytest tests/test_benchmark.py -q -p no:cacheprovider`

## The benchmark report

There is no overall score. Each dimension is shown on its own, in two parts that are kept apart:

- **HUMAN-GRADED**: from the grade file. Legal correctness, completeness (partial answers), hallucination rate,
  wrong refusals, harmful error rate, results by category, and where each not-fully-correct answer was lost.
- **AUTOMATED PROXIES**: counted by program from the run files. Citation accuracy, evidence recall and
  preservation, legal authority, currentness (old criminal codes cited without a caution), correct refusals,
  rejected points by reason, retrieval failures. They show where the pipeline breaks. They do not show that an
  answer is legally right.

"not measured" means the data for that number is absent (for example no retrieval file, or run rows without the
optional `coverage` and `evidence_dropped` fields).

The target is 90% fully correct over all graded questions. The percentage is rounded down and no graded question
is left out.

## The grade file

```json
{
  "reviewer": "developer",
  "all_20261201-141127.json": {
    "D01#1": {"grade": "right", "note": ""},
    "D05#1": {"grade": "partial", "note": "what is missing"}
  }
}
```

- The top-level keys are run file names; inside, `<question id>#<run number>`.
- `grade`: `right` (fully correct), `partial` (correct but incomplete or partly off), `wrong` (wrong law, replaced
  law shown as current, or misleading), `refused` (refused although the library can answer). A correct refusal of
  a question the library cannot answer is `right`.
- `reviewer`: `"developer"` (the default when the field is missing) or `"lawyer"`. The report prints which it is.
  Only with `"lawyer"` is the number called "lawyer-reviewed legal accuracy"; otherwise the report says legal
  accuracy is UNVERIFIED. Set `"lawyer"` only when a lawyer really graded every answer in the file.
- Other top-level text fields such as `_about` are ignored.

## Other files

- `categories.py`: one plain category per question id, for the category table (the developer's grouping).
- `audit/`: read-only checks of the libraries and the original loss funnel.
- `benchmark/`: written reports. `baseline_v2` is the developer-graded baseline (104 answers);
  `threshold_calibration.txt` is the calibration output for the same runs.
