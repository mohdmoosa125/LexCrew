# One-agent-at-a-time fix plan: results per step

Each step changes one agent and is measured before and after on that agent alone.

## Step 1 LexScan

Date: 2026-12-02. Agent: LexScan (the Acts search, `agents/lexscan/researchers.py` `_search_law`) and the
everyday-words list it searches with (`agents/nexus/statute_words.json`).

Measure: `eval_rag/lexscan_check.py`. For every question that expects a law section, the search text is built the
way `collect_sources.py` builds it (question + statute words), LexScan's search runs, and "law hit@6" counts a
question when an expected (Act, section) is among the 6 sections returned (`run_eval.law_match`). No language model
is involved. Results: `eval_rag/results/lexscan_before_20261202-160713.json`,
`eval_rag/results/lexscan_after_20261202-161516.json`.

| Set | Questions expecting law | Before | After |
|---|---|---|---|
| NEW | 69 | 40 | 56 |
| DEV | 22 | 21 | 21 |
| HOLDOUT | 9 | 9 | 9 |
| LAY | 9 | 9 | 9 |
| AREAS | 9 | 6 | 6 |
| All | 118 | 85 | 101 |

16 questions gained (all NEW: N07, N14, N18, N19, N20, N21, N25, N26, N27, N35, N37, N42, N47, N56, N66, N75),
none lost. Nothing was reverted.

What changed:
- `statute_words.json`: 23 new entries (zero FIR, maternity, probate, impersonation/OTP, RTI, RTI for another
  person's records, drunk driving, adverse possession, noise, defamation, insurance claim refused, marriage across
  religions, child sexual abuse, same business name, land acquisition, disability percentage, data leak, seized
  property, specific performance, a Muslim's will, old-or-new criminal code, under-trial detention, getting someone
  out of jail). Written as general phrasings, not the test questions' sentences.
- Four over-eager entries made precise: "cheat" (not for "called me a cheat", "a cheating case", "scam calls"),
  "hide" (not for hiding income or assets), "tenant" (not when the question is about claiming ownership), FIR
  (widened to "police complaint", quiet when the question gives two years).
- LexScan: at most 4 sections of one Act among the 6 (a section the person named always stays); a long section is
  cut around the matched piece with its heading kept (also the trims in `mcp_server/server.py` and
  `collect_sources.py`); no "NOT IN THE LAW LIBRARY" note for an Act the library holds.

Still missing in NEW (13): mostly State rent laws not in the library (N01, N02, N03, N05, N73), Constitution
articles (N63, N64), N16 probate sections, N33 Consumer Protection s.2, N36, N51, N61, N67.

Caution: these questions were written by an AI assistant and are not checked by a lawyer. Finding a section is
not the same as a correct answer.

## Step 2 CaseTrace

Date: 2026-12-02. Agent: CaseTrace (the judgment search, `judgments_aws/search.py`, called by
`agents/lexscan/researchers.py` `_search_cases`) and the leading-judgment list it uses
(`library/judgments/leading_judgments.jsonl`).

Measure: `eval_rag/casetrace_check.py`. For every question that expects a named judgment (the "." wildcard left out),
the search text is built the way `collect_sources.py` builds it (question + statute words), CaseTrace's search runs
with the 0.65 gate, and "case hit@5" counts a question when an expected title pattern matches one of the 5 judgments
returned. No language model is involved. Results: `eval_rag/results/casetrace_before_20261202-162706.json`,
`eval_rag/results/casetrace_most3_20261202-170536.json` (final; in-between runs `casetrace_after_*`, `casetrace_after2_*`).
Per-question diagnosis of all 28 misses: `eval_rag/results_ab/casetrace_diagnosis.md`.

| Set | Questions expecting a judgment | Before | After |
|---|---|---|---|
| NEW | 34 | 17 | 32 |
| DEV | 28 | 24 | 28 |
| HOLDOUT | 8 | 6 | 8 |
| LAY | 1 | 1 | 1 |
| AREAS | 50 | 45 | 50 |
| All | 121 | 93 | 119 |

26 questions gained, none lost. Nothing was reverted. Each change was measured on its own run: (1)+(2) 116,
(3) 117, (4) 119.

Causes found: in 13 misses the leading list named the right judgment for the question's words, but the reranker
scored its scanned old law-report text far below recent judgments (0.03-0.72 against 0.98+), so the +0.15 bonus lost
it; 12 well-known leading cases were not on the list; once the leading case got no passage at all; twice the asked
area's case was the 3rd area match and only 2 were offered. Every expected judgment is in the database.

What changed:
1. `search.keep_curated`: the leading case(s) whose area words match the question keep a place in the 5 (the
   lowest-ranked other judgment gives way). Also applied after the 2026 judgments are merged in (`AllJudgments`).
2. `leading_judgments.jsonl`: 22 lines appended (12 judgments, general topic names, "added ... not checked by a
   lawyer"): mutual-consent divorce waiting period, homebuyer delayed possession / refund / RERA vs consumer
   commission, senior citizen gift deed, caste insult in public view, last seen together, directors under s.141 NI
   Act, abetment of suicide, writ against a private body, compassionate appointment, maternity benefit, CIRP time
   limit. A check without models showed the new names match no other question in the sets.
3. `_best_in_case` looks at up to 200 nearest pieces of a judgment instead of 8 (Gaurav Nagpal's nearest 8 were all
   headnote or argument pieces, so it got no passage).
4. `curated_for` offers up to 3 area matches instead of 2.
5. The 0.65 gate was measured and left as it is: it removed 97 of 605 passages but only one expected judgment (N14),
   which the list now finds.
Tests: 3 new tests in `tests/test_curated_leading.py`; `pytest tests` 569 passed, `pytest lexsentinel/tests` 191
passed, 35 skipped.

Still missing (2): N07 (another order of Lalita Kumari with a different title was found) and N08 (other cheque-bounce
leading cases were returned; the expected one is about where to file). Both are about how the test is written, not
the search.

Cautions: leading cases now fill more of the 5 places (on average 2.3, was 1.7), and this measure rewards that,
because most expected judgments are leading cases. Whether answers improve must be checked in the full benchmark.
The 12 NEW-set judgments added to the list were chosen after looking at the NEW misses, so NEW's gain overstates
what a new question would get. A41's tenancy words come from Nexus's statute words, not CaseTrace (left for that agent).

## Step 3 Insight

Date: 2026-12-02. Agent: Insight (drafting points from the sources, `agents/insight/analysis.py`).
Measure: the full local pipeline on HOLDOUT only (the coordinator dropped the dev runs to save time), then
`eval_rag/agent_blame.py`. Labels are the developer's, not a lawyer's; 12 questions, one run each, so a single
question can change by chance.

**For the blind grade (coordinator):** before `eval_rag/results/holdout_20261202-172205.json`,
after `eval_rag/results/holdout_20261202-174530.json` (blame files `.blame.md` next to each).

Diagnosis (22 "found, not used" cases in 4 earlier runs today: dev_20261202-094802, the two results_ab holdout runs,
holdout_20261202-113033): the drafts held 106 points from Act sections and 20 from judgments. In 15 of 22 all six
points came from sections, often 3 to 6 from ONE section (D07: 6 from the POSH Act; H02: 6 from one BNSS
section). The prompt asks for separate points per detail, and the statute-first note said "use a judgment only if it
adds something the sections do not say"; with six places the judgment never got one. Text length was not the cause:
judgment passages are about 1,250 characters (90% under 1,500), so the 1,400-character share rarely cut a holding.

| Blame (holdout) | Before | After |
|---|---|---|
| Insight: found, not used | 5 (H03, H04, H06, H08, H12) | 2 (H08, H12) |
| Counterpoint | 1 (H10) | 1 (H03) |
| CiteProof | 2 (H07, H11) | 4 (H02, H06, H10, H11) |
| Scribe | 0 | 1 (H07) |
| OK | 4 (H01, H02, H05, H09) | 4 (H01, H04, H05, H09) |

Per question: better H03, H04, H06 (a judgment point is now drafted), H07 and H10 (lost at a later stage); worse H02
(OK before; BNSS s.43 passed CiteProof but was not among the final points); same H01, H05, H08, H09, H11, H12.
H07's new verdict ("named a law not in the sources: Notice Before Act") looks like a false match in the blame rule.
Run totals: case_cited 5 -> 7, key 10 -> 11, law_cited 11 -> 10, off-topic Acts cited 3 -> 4 answers, answers with no
checked point 1 -> 0.

Kept (one question worse, within the limit of 1). What changed in `analysis.py` (MAX_CLAIMS stays 6, fair_shares
unchanged, nothing forced by code):
1. Judgments are numbered C1, C2 ... by legal score (relevance plus the leading-case bonus), best first.
2. A leading case's label reads "LEADING CASE on <topic>: the Supreme Court's settled rule on this topic".
3. Drafting prompt: a judgment marked THE COURT'S OWN RULING or LEADING CASE "may be a claim of its own" when it adds
   a condition, limit, duration or guideline the sections do not give; "at most 3 claims from one source".
4. Statute-first note (`STATUTE_FIRST_NOTE`): sections first, then one point from such a judgment if it adds something.
Tests: `tests/test_insight_evidence.py` (4 new); `pytest tests --ignore=tests/manual` 573 passed.
Cautions: the gain is on 12 questions and one run; dev was not rerun. Whether answers read better needs the blind grade.
