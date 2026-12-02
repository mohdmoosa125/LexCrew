# CaseTrace misses: per-question diagnosis (step 2, 2026-12-02)

Measure: `eval_rag/casetrace_check.py` (search text = question + statute words, `Researchers()._search_cases`, the
0.65 gate included; hit = an expected title pattern matches one of the 5 judgments returned; "." wildcards left out).
Before: `eval_rag/results/casetrace_before_20261202-162706.json`, 93 / 121. 28 misses.

For each miss: is the judgment in the database (pieces), is it on the leading list, did the leading list's area words
match the question ("curated_for", rank among the area matches), where it ranked in a deep search (top 40, one
passage per judgment, reranker score / legal score), and the cause. No miss was caused by the 0.65 gate except N14
(the expected passage, 0.515, was 3rd before the gate).

Causes, in short:
- **A. Leading case matched but outranked** (13): the leading list named the right judgment for the question's own
  words, it was offered to the reranker, but its scanned law-report text scored far below recent restatements
  (0.03-0.72 against 0.98+); the +0.15 bonus was not enough.
- **B. Leading case missing from the list** (12): a well-known leading case on the topic, in the database, but not on
  the list, so it was never offered and the reranker preferred other judgments.
- **C. Leading case offered without a passage** (1): `_best_in_case` read only the 8 nearest pieces of the judgment;
  all were headnote/argument/citation pieces, so the judgment got no passage.
- **D. Leading case is the 3rd area match** (2): only 2 area matches were offered; longer area names that also
  matched (pulled in by statute words) came first.
- **E. Test pattern or expectation** (2): a different order of the same case was found, or the expected case is not
  the main authority for the question.

| Set | Id | Expected | In DB (pieces) | On list / area match rank | Deep rank (score / legal) | Cause |
|---|---|---|---|---|---|---|
| NEW | N07 | Lalita Kumari v. GOVT. of U.P. | yes (126) | yes ("FIR registration") / no match | not in top 40 | E: an earlier order "Lalita Kumari v. Government of U.P." (different case id) was found first, 0.865; the question (complaint in another city) does not use "FIR registration" |
| NEW | N08 | Dashrath Rupsingh Rathod | yes (87) | yes / 4th | not in top 40 | E/D: Damodar Prabhu and Rangappa (also on the list for cheque bounce) are returned; Dashrath is about where to file, the question asks what to do and the time limit |
| NEW | N09 | Amardeep Singh v. Harveen Kaur | yes (20) | no | 11 (0.436) | B (six-month wait in mutual-consent divorce) |
| NEW | N12 | Newtech Promoters; Imperia Structures | yes (144; 66) | no | not in top 40 | B (homebuyer refund for delay) |
| NEW | N14 | MCD v. Female Workers (Muster Roll) | yes (30) | no | 3 (0.515) | gate: 0.515 < 0.65 (and B) |
| NEW | N17 | S. Vanitha | yes (49) | no | not in top 40 | B (senior citizen, gifted house); the whole top 5 scored < 0.06 |
| NEW | N40 | Hitesh Verma | yes (18) | no | 4 (0.20) | B (caste abuse in public view) |
| NEW | N48 | Arjun Panditrao Khotkar | yes (158) | yes / 2nd | 9 (0.54 / 0.69) | A |
| NEW | N51 | State of U.P. v. Satish; Kanhaiya Lal | yes (30; 17) | no | not in top 40 | B (last seen together) |
| NEW | N52 | S.M.S. Pharmaceuticals; Pooja Ravinder Devidasani | yes (34; 35) | no | 12 (0.882) | B (s.141 NI Act, directors) |
| NEW | N57 | Suraj Lamp | yes (37) | yes / 1st | 22 (0.385 / 0.535) | A |
| NEW | N59 | Satbir Singh v. State of Haryana | yes (16) | yes / 1st | 23 (0.143 / 0.293) | A |
| NEW | N60 | Ude Singh; Geo Varghese | yes (55; 48) | no | not in top 40 | B (abetment of suicide) |
| NEW | N62 | CoC of Essar Steel v. Satish Kumar Gupta | yes (210) | yes ("commercial wisdom of CoC") / no match | not in top 40 | B (no area name for the CIRP time limit) |
| NEW | N63 | Anandi Mukta; Binny Ltd. v. Sadasivan | yes (25; 44) | no | 8 (0.876) | B (writ against a private body) |
| NEW | N64 | Umesh Kumar Nagpal | yes (11) | no | 18 (0.962) | B (compassionate appointment) |
| NEW | N67 | Imperia Structures; Newtech | yes | no | 6 (0.715) | B (homebuyer: consumer commission or RERA) |
| DEV | D01 | Bachan Singh / Machhi Singh / Bariyar | yes | yes / 3rd and 4th | not in top 40 | D: statute words "murder, culpable homicide" make "murder vs culpable homicide" (3 words) outrank "death penalty" (2 words) |
| DEV | D12 | Laxman v. State of Maharashtra / Atbir / "dying" | yes | yes / 1st | Atbir 20 (0.998) | A: five passages at 0.999 |
| DEV | D27 | Kedar Nath Singh | yes | yes / 1st | 8 (0.356 / 0.506) | A |
| DEV | D29 | Shobha Rani | yes | yes / 1st | 12 (0.358 / 0.508) | A (Hinglish question, translated) |
| HOLDOUT | H04 | D.K. Basu | yes (76) | yes / 1st | 9 (0.72 / 0.87) | A |
| HOLDOUT | H11 | Gaurav Nagpal | yes (42, 13 court pieces) | yes / 1st | absent | C: no passage taken from the judgment |
| AREAS | A12 | Lily Thomas | yes (61) | yes / 1st | 8 (0.029 / 0.079) | A |
| AREAS | A32 | Bachan Singh (Manoj pattern needs "MANOJ v." but the title is "MANOJ & ORS v.") | yes | yes / 2nd | 31 (0.131 / 0.325) | A |
| AREAS | A35 | Roxann Sharma | yes (31) | yes / 1st | 10 (0.068 / 0.218) | A |
| AREAS | A41 | Vidya Drolia | yes (267) | yes / 3rd | 9 (0.799 / 0.949) | D: statute words added tenancy words to an arbitration question, so two tenancy cases came first |
| AREAS | A44 | Indian Medical Association v. V.P. Shantha | yes (88) | yes / 1st | 10 (0.16 / 0.31) | A |

What was not a cause: every expected judgment is in the database; none is marked overruled or hidden; the 0.65 gate
removed 97 of 605 passages but only one expected judgment (N14).

## Fixes and their effect

See STEPS.md "Step 2 CaseTrace". In short: A -> the area's leading case keeps a place in the 5 (`keep_curated`);
B -> 22 leading-list lines with general topic names (append-only); C -> `_best_in_case` looks past the nearest 8
pieces; D -> 3 area matches offered instead of 2 (kept: no question lost); E -> not changed (a test pattern or
expectation question, not a search fault). After: 119 / 121; N07 and N08 (cause E) still miss.

Left for other agents: A41's tenancy words come from Nexus's statute words (`statute_words.json` "tenant" fires on
"tenancy" in an arbitration question).
