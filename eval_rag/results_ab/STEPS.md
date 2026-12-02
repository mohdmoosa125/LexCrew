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

## Step 4 CiteProof

Date: 2026-12-02. Agent: CiteProof (claim checking in `agents/insight/analysis.py`). Measure: full local pipeline on
HOLDOUT + LAY + DEV (54 questions, one run each), then `eval_rag/agent_blame.py`. Labels are the developer's.
Runs used a wrapper that also saved each question's draft and verdicts for diagnosis (`run_eval.py` itself unchanged).
Note: `qwen2.5:7b` was removed from Ollama at about 18:40 (not by this step); legal_rag's start-up check refuses
without it, so the wrapper skipped that check (LexScan uses legal_rag only for retrieval). Agents ran on qwen3:8b.

**For the blind grade (coordinator):**

| Set | Before | After |
|---|---|---|
| HOLDOUT | `eval_rag/results/holdout_20261202-181835.json` | `eval_rag/results/holdout_20261202-191900.json` |
| LAY | `eval_rag/results/lay_20261202-182958.json` | `eval_rag/results/lay_20261202-193031.json` |
| DEV | `eval_rag/results/dev_20261202-184136.json` | `eval_rag/results/dev_20261202-194110.json` |

(`.blame.md` next to each.)

| Blame | Holdout before / after | Lay before / after | Dev before / after | Total before / after |
|---|---|---|---|---|
| LexScan | 0 / 0 | 0 / 0 | 2 / 2 | 2 / 2 |
| Insight | 2 / 3 | 0 / 0 | 7 / 7 | 9 / 10 |
| Counterpoint | 1 / 1 | 2 / 0 | 1 / 3 | 4 / 4 |
| CiteProof | 2 / 1 | 0 / 0 | 4 / 1 | 6 / 2 |
| Scribe | 1 / 0 | 0 / 1 | 3 / 2 | 4 / 3 |
| Model wording | 0 / 0 | 0 / 0 | 1 / 1 | 1 / 1 |
| OK | 6 / 7 | 10 / 11 | 12 / 14 | **28 / 32** |

Per question: better H07, H11, L10, L11, D02, D03, D16, D22 (and D15 CiteProof -> Scribe); worse H06 (OK -> Insight),
D11 (OK -> Scribe), D18 (OK -> Counterpoint), D01 (Scribe -> Insight), D24 (Scribe -> Counterpoint).

**Reverted** (rule: no more than 1 question worse; 3 went from OK to a loss). The worse ones were not caused by the
changed checks as far as the saved verdicts show (H06/D01 no claim drafted, D11 Scribe, D18 rejections by the
unchanged code argument check and "describing", D24 Counterpoint), so they look like run-to-run variation, but the rule
was applied as written. The changed `analysis.py` and its 10 tests are kept for a later try in
`eval_rag/results_ab/step4_citeproof_reverted/` (`analysis_with_step4.py`, `test_citeproof_step4.py`).
Note: commit 3713389 (18:53) captured part of these step-4 edits and `tests/test_citeproof_step4.py`; the working
files are now reverted to the pre-step-4 code and the test file removed from `tests/`, so HEAD differs from the tree.

Diagnosis (before runs, every CiteProof rejection of a point from the EXPECTED source, incl. ones sent back for repair):
- Topic-word check (`topic_not_in_source`) rejected correct points for the person's own words: "friend" (L11, all 4
  BNS s.101 exception points rejected in 3 rounds), "mother"(-in-law) H05, "deciding" H11, "during" L07, "prisoner" H09,
  "supreme" (D26: 12 judgment points, "Supreme Court" is not in the passage), "anticipatory" D04, "bounced" D06,
  "register" D13, "cannot"/"afford" D19, "doctor"/"criminally" D22. Wrong rejections. Right ones: "compoundable" D25,
  "arrest" D05 (default bail runs from remand, arguable).
- Holding check "only describing" on the court's own rule: D.K. Basu's numbered directions (H04), Bhajan Lal (D24),
  Gian Singh (D25), Shilpa Sailesh factors (D26), Rayavarapu Punnayya (D01). Wrong. Right ones: Bachan Singh on foreign
  countries, Navtej on international treaties, Manoj Tibrewal facts of one demolition (H07), Arnesh Kumar copying s.41
  CrPC, Puttaswamy "privacy varies by person".
- "Party's argument": Mithu (H10) quote is a question the court poses, so not a holding: right to reject.
- PARTIALLY_SUPPORTED where the "missing" part is already in the point: H03 BSA s.23 (Magistrate condition), D19
  Suk Das ("illiteracy"). Wrong. Others (D20 Citizens for Democracy "in jail or in transit", D11 Velusamy) right.
- Old-code rule (question says "still"/"now"): D15 Joseph Shine rejected because it discusses IPC 497, though it is the
  judgment that struck 497 down (the drafted points were about foreign countries, so this run lost nothing real).
- Blame tool: "CiteProof passed it, but it is not among the checked points" (H11, D08, D22) is a Counterpoint objection
  on a passed claim; `agent_blame._track` counts objections only on non-passed claims. True CiteProof losses before:
  3 (H10, D15, D16), after: 1 (H10 Mithu, a correct rejection; D08 is the Counterpoint case).

What was tried (all reverted): topic check ignores the people of the story and plain verbs (friend, mother, father ...,
during, decide, cannot, supreme, criminally) and accepts the statute word for a few everyday words (throw out -> evict,
bounced -> dishonour, anticipatory -> apprehending arrest, register -> recorded/entered, doctor -> medical
practitioner, prisoner -> convict, afford -> means/poverty); holding prompt counts the court's directions/guidelines and
its restatement of a settled rule as "rule", copying a statute as "description"; a "describing" verdict is overruled
when the quoted sentence has the court's holding words (`role_of_quote == "holding"`); PARTIALLY_SUPPORTED passes when
the "missing" text is already in the point; the old-code rule spares a leading case (it still gets the holding check
and the "older codes" note). Unchanged: quote word for word, numbers in source, party-argument code check, headnote.
An offline replay of the saved claims with the changed checks turned 75 rejections into passes and 4 passes into
rejections; some new passes were weak points (D23 Lalita Kumari "this judgment does not address ...", D30 Harbhajan
Singh), so the holding-prompt part is the riskiest piece if this is tried again.
Tests: `pytest tests --ignore=tests/manual` 603 passed with the change, 592 after the revert.

### Step 4 blind grade (2026-12-02, 20:15; Claude graders, A/B order hidden; not a lawyer's)

| 54 questions | GOOD | WEAK | BAD |
|---|---|---|---|
| Before (current code) | 32 | 22 | 0 |
| After (CiteProof fix) | 31 | 21 | 2 |

Pairwise: after better 20, before better 16, tie 18. Holdout 8/4/0 both; lay 5/7/0 -> 3/8/1; dev 19/11/0 -> 20/9/1.
New BAD answers after the fix: L07 (contradicts itself on signing), D16 (says the law criminalises it).
**Decision: stays reverted.** No gain in GOOD and two new wrong answers. The rejection causes found (topic-word check
on the person's own words, "only describing" on real holdings, Joseph Shine on "still" questions) are real, but the
fix let some wrong points through as well. Saved in step4_citeproof_reverted/ for a narrower retry.

## Step 5 Nexus

Date: 2026-12-02. Agent: Nexus (reading the question: `agents/nexus/jallad_brain.py`, `statute_words.json`;
`jallad_graph.py` unchanged). Measure: full local pipeline on HOLDOUT + LAY + DEV (54 questions, one run each), the
step 4 capture wrapper (legal_rag's qwen2.5 start-up check skipped in the run process only), then
`eval_rag/agent_blame.py`. Labels are the developer's. The "before" runs are step 4's before runs (not rerun).

**For the blind grade (coordinator):**

| Set | Before | After |
|---|---|---|
| HOLDOUT | `eval_rag/results/holdout_20261202-181835.json` | `eval_rag/results/holdout_20261202-201931.json` |
| LAY | `eval_rag/results/lay_20261202-182958.json` | `eval_rag/results/lay_20261202-204737.json` |
| DEV | `eval_rag/results/dev_20261202-184136.json` | `eval_rag/results/dev_20261202-205806.json` |

(`.blame.md` next to each.) Run notes: the after runs used the e5 search model on the NPU (`core/npu_search.py`,
added by someone else between the runs; cosine 0.99997 with the GPU model), the before runs did not. A first lay/dev
attempt at 20:30 stalled because another project's model benchmark (`C:\Dubai-Projects-Transfer\chatbot\tools\speed_table.py`)
was loading and unloading models in the same Ollama; those attempts were stopped and lay/dev rerun after it ended.

Diagnosis (54 before runs: search text, parts, set-aside laws, law hits):
- Statute words: two questions lost the law at the search. D05 (no chargesheet after 100 days): the words were CrPC
  167 wording, and BNSS 187's own heading ("procedure when investigation cannot be completed in twenty-four hours")
  was missing; the search gave BNSS 480/482/478. D25 (settle a non-compoundable case): no words at all for
  compounding; the search gave the Coinage, Companies and Recycling of Ships Acts' compounding sections. Also D01
  ("death penalty for murder") did not count "penalty" as asking the punishment, so "punishment for murder" (BNS
  103) was not added; D03 ("dowry harassment case ... arrest me straight away") had no words for BNS 85 or BNSS 35.
- Parts: facts and conditions became parts: D10 "My father died in 2010.", D11 "I lived with my partner for five
  years without marriage.", D25 "Is the offence not compoundable?" (from "even if the offence is not compoundable").
  Insight was told to "cover" each part.
- Fit check: 65 sections were set aside as "off-subject" by the model; 27 of them were in an Act whose other sections
  were kept as fitting (PWDV s.2 "shared household" for H05; Public Premises Act s.4 rejected "because it requires
  notice before eviction" for H07; Special Marriage Act s.27 "does not cover divorce grounds" for D26). The prompt
  asks whether the ACT is limited to another subject; the model judged single sections instead.
- Dates, foreign law, asking back: no fault in these 54 (ASK_BACK is off; L09 UK refused rightly; L10 not refused).
  One general gap found in code: "3 years ago" was not read as a date (only "days/weeks ago").

Changes (no question ids, no answers):
1. `statute_words.json`: BNSS 187 heading added to the default-bail entry; new entries for settling a criminal case
   (compounding, BNSS 359 / 528 words), dowry harassment or cruelty by the husband's family (BNS 85 words; quiet when
   divorce is asked, because a probe showed it pushed Hindu Marriage Act s.13 out of D29's top results), and "arrest
   me straight away / immediately" (BNSS 35 words).
2. `jallad_brain.CONSEQUENCE`: "penalty" counts as asking the punishment.
3. `question_parts`: the prompt says a told fact or a condition is not a part; code drops a part that is not a
   question (no "?" and no question word at the start) or that only repeats an "even if / unless / although" condition.
4. `validate`: a section the model called off-subject is kept when another section of the same Act was kept.
5. `find_date`: "N years / months ago" (also "saal pehle") gives a date, so the old-code warning can fire.
Offline probe (law search only): D05 BNSS 187 now first (0.889); D25 BNSS 528 and 359 first; D01 BNS 103 second;
D03 BNS 85 and BNSS 35 first two. The new words fire on only D01, D03, D05, D25 of the 54.
Tests: `tests/test_nexus_step5.py` (10 new); `pytest tests -q -p no:cacheprovider` 602 passed.
Copies: `eval_rag/results_ab/step5_nexus/` (`*_with_step5.*` and `*_before_step5.*`, plus the test file).

| Blame | Holdout before / after | Lay before / after | Dev before / after | Total before / after |
|---|---|---|---|---|
| LexScan | 0 / 0 | 0 / 0 | 2 / 0 | 2 / 0 |
| Insight | 2 / 3 | 0 / 0 | 7 / 7 | 9 / 10 |
| Counterpoint | 1 / 2 | 2 / 2 | 1 / 5 | 4 / 9 |
| CiteProof | 2 / 2 | 0 / 0 | 4 / 4 | 6 / 6 |
| Scribe | 1 / 0 | 0 / 0 | 3 / 2 | 4 / 2 |
| Model wording | 0 / 0 | 0 / 0 | 1 / 1 | 1 / 1 |
| OK | 6 / 5 | 10 / 10 | 12 / 11 | **28 / 26** |

Run counts (54): law_found 52 -> 54; law_cited 46 -> 46; case_cited 37 -> 33; key 47 -> 47 (now met: D03, D05;
now missed: H02, H08); off-topic Acts cited in 4 -> 4 answers; no checked point 4 -> 3 (D05 now answers from BNSS 187).
Per question: law now found D05, D25 (both then lost at Counterpoint); better H07, H11, D02, D22 (to OK); worse
(OK -> a loss) H02, H05, H06, D07, D11, D18. Of the worse ones, H05 (PWDV s.2 kept), D07 (POSH s.24 kept) and D11
(PWDV s.10 kept, fact part dropped) were touched by the change; H02, H06 and D18 were not (same search text, same
laws, no parts), so they are run-to-run variation. The Counterpoint rise is mostly "for a different kind of person
or situation" on points from the newly found sections (D05 BNSS 187, D25 BNSS 359) and on judgments (H05 Ahuja,
D15 Joseph Shine, D18 Nilabati): Counterpoint's step, not Nexus's.
**Left in place for the blind grade** (not reverted on automatic counts, as asked).

### Step 5 blind grade (2026-12-02, 21:30; Claude graders, A/B order hidden; not a lawyer's)

| 54 questions | GOOD | WEAK | BAD |
|---|---|---|---|
| Before | 29 | 24 | 1 |
| After (Nexus fix) | 30 | 21 | 3 |

Pairwise: after better 18, before better 14, tie 22. Holdout 7/5/0 both; lay 5/7/0 -> 6/6/0; dev 17/12/1 -> 17/10/3.
**Decision: kept.** Right law found for 54/54 (was 52), more pairwise wins, improved questions the change touched
(D03, H07, D29, L12). New BAD: D05 (law now found but Counterpoint removed BNSS 187, so the answer used the wrong bail
rule: a Counterpoint fault) and D20 (handcuffing; not touched by the change, run-to-run variation).
**Measurement noise:** the SAME "before" answers were graded 32/22/0 in step 4 and 29/24/1 here. One run of 54
questions with one grader moves by about 3 GOOD on its own; differences smaller than that are not evidence.
Next: Counterpoint (losses 4 -> 9, mostly "for a different kind of person or situation" objections).

### Step 6 blind grade (2026-12-02, 22:35; Claude graders, A/B order hidden; not a lawyer's)

| 54 questions | GOOD | WEAK | BAD |
|---|---|---|---|
| Before (= step 5 kept) | 31 | 22 | 1 |
| After (Counterpoint fix) | 33 | 20 | 1 |

Pairwise: **after better 16, before better 7**, tie 31: the clearest preference of any step today.
Holdout 8/4/0 -> 7/5/0; lay 7/5/0 -> 7/4/1; dev 16/13/1 -> 19/11/0.
Fixed: D05 (BAD -> GOOD: default bail 60/90 days kept), D06, D08, D25, H02, H03, L03. New BAD: L01 (garbled
provocation exception). **Decision: kept.**

## Step 6 Counterpoint

Date: 2026-12-02 (night). Agent: Counterpoint (`agents/counterpoint/opposing.py`). Measure: full local pipeline on
HOLDOUT + LAY + DEV (54 questions, one run each), `eval_rag/agent_blame.py`, then a blind grade. "Before" = step 5's
after runs. After: `holdout_20261202-213319.json`, `lay_20261202-215001.json`, `dev_20261202-220449.json`.

Change: the model says first whether the person FITS the point's limit (yes / maybe / no); "wrong_situation" stands
only with "no"; a point that states its own condition is "maybe" when the question does not say; code
(`objection()`) drops a "wrong_situation" label that its own "fits" contradicts. Before-code:
`step6_counterpoint/opposing_before_step6.py`.

| Blame | Before | After |
|---|---|---|
| Insight | 10 | 11 |
| Counterpoint | 9 | 0 |
| CiteProof | 6 | 7 |
| Scribe | 2 | 5 |
| Model wording | 1 | 1 |
| OK | 26 | 30 |

Blind grade (3 Claude graders, A/B hidden; not a lawyer's): before 30/19/5, after 37/13/4 (GOOD/WEAK/BAD); pairwise
after 15, before 8, tie 31. Fixed BAD: D05, H02, L11. New BAD: L01 (provocation exception misstated).
**Decision: kept.** Points Counterpoint no longer removes are now sometimes lost at Scribe (L10, L11): next step.

Diagnosis behind the change (step-5 after captures `step5_*.capture.jsonl`, every objection read by hand, developer's
labels): 68 objections, 66 of them "different kind of person or situation". **36 wrong, 32 right.** Wrong ones were
points whose limit MATCHED the question (woman's arrest for H02, confession to police H03, clerk/servant for L06,
hit-and-run BNS 106(2) L03, private-defence exception L11, Magistrate route for FIR D13) and points that state their own
condition (D05 BNSS 187 "if punishable with ten years ...", D25 leave of court). Right ones: special roles the question
never mentions (carrier, banker, public servant), other States/old law (TN 29A, HSA s.23), foreign-country surveys
(D15), off-subject judgments (D30 landlord's bona fide need). The model's "limit" was never saved, so the cause was
read from a replay that does save it.
Final code also has (beyond the "fits" field above): `limit_in_question` (a limit whose words are all in the question,
or "child / in conflict with law" when the question states an age under 18 and a charge, cannot be "wrong situation");
`about_foreign_law` (a point that reports other countries' law is objected in code, "it is about the law of other
countries, not India", unless the question asks about foreign law); off_topic is defined as "a different legal
question, even if the limit fits". Tests: `tests/test_counterpoint_step6.py` (14); `pytest tests` 616 passed.
Offline replay of Counterpoint alone on the same 54 captured drafts (final prompt): 41 objections, **15 wrong, 26
right** (was 36 / 32). Lost right objections (kept now): D30 landlord-need judgments x4, D14, D18, D19 Gram Nyayalaya,
D28 anticipatory-bail conditions, H11 child marriage, L03 old 2-year figure, L05, L11 two conditional exceptions. Still
wrong: "limit none + fits no" on correct points (H03 s.23, D02 informing relatives, L01 s.238), H05 PWDV points, D09,
D25. Labelled set `tests/manual/test_opposing_counsel.py`: old prompt caught 9/11 bad, attacked 2/13 sound; new
caught 7/11, attacked 1/13 (misses: anticipatory bail for an arrested person, woman informant).
Note on the after runs: they were started by another session at 21:33 (holdout), 21:50 (lay), 22:04 (dev);
`opposing.py` was last edited at 21:41 (foreign-law check, off_topic wording), so the HOLDOUT after run used the
version just before that edit; lay and dev used the final code. The step-6 capture runs planned in this step were
cancelled (the coordinator had already graded these, and the tree now holds step 8 changes).

## Step 7 CaseTrace passage choice (rejected)

A checked leading case's passage chosen by the reranker against the list's one-line holding + the question, scanned
noise penalised. Over 104 questions 153 passages changed; blind passage grade new 48 / old 45 / tie 60. No gain:
**not installed**. Code and grades: `step7_passage_rejected/`. Judgment hit@5 unchanged (87/87).
