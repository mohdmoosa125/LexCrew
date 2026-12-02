# Fresh benchmark: 50 questions (fresh_questions.jsonl)

Written blind on 2026-12-02 as the honest final test of LexCrew.

- The author did not look at LexCrew's code, its word lists, the existing benchmark questions or any results.
  Only the list of Acts held (`library/acts/documents/documents.jsonl`) was read, and the Acts' chunks were
  checked to confirm each cited section exists in the library.
- **Do not use these questions for tuning.** Do not change prompts, word lists, search or code to fit them.
  Once used for tuning, they stop being a fair test.
- **A lawyer must check the expected answers before any score is reported.** They were written from general
  knowledge of Indian law and may contain errors (for example, the Code on Social Security, 2020 is used for
  gratuity on the basis that it is now in force).

## Mix

| Ids | Kind | Count |
|---|---|---|
| F01-F20 | everyday words (criminal, police, family, tenancy, consumer, cyber, employment, motor accident, property) | 20 |
| F21-F35 | need a specific section of a central Act | 15 |
| F36-F45 | need a leading Supreme Court judgment | 10 |
| F46-F50 | must be declined (foreign law, State law not held, no legal answer) | 5 |

Events before 1 July 2024 (old IPC/CrPC apply): F03, F21, F35.

## Fields

`id`, `q`, `expected_answer`, `law` ([[Act title substring, [sections]]]), `cases` (case-name regexes in the
judgment database's title style), `key` (regex of distinctive words from the expected answer), `must_decline`.
