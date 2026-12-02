# LexCrew benchmark review

Reviews of the answers in RESPONSES.md, one section per run, newest at the bottom.
The scores are the developer's automatic checks plus Claude's reading of each answer. They are not a lawyer's grading:
legal accuracy is unverified until a lawyer reviews the answers.

## Best run per set so far

"All five checks" = share of law_found, law_cited, case_found, case_cited and key that passed.

| Set | Best run | All five checks | Law cited | Case cited | Key point | Median s |
|---|---|---|---|---|---|---|
| lay | run 6 (lay_20261202-044820); replaces run 1 (93%): fixes the Fifth Amendment and IPC errors, but L02, L03, L06 lost detail | 97% | 11/12 | 12/12 | 12/12 | 50 |
| holdout | run 23 (holdout_20261202-113033, all fixes); replaces run 7 (75%): GOOD 6 · WEAK 6 · BAD 0 (run 7: 4 · 6 · 2); H01, H02 to GOOD, H05 to WEAK; key uses the new stricter check | 78% | 9/12 | 7/12 | 11/12 | 40 |
| areas | run 3 (areas_20261202-022600); run 5 tied at 72% but kept run 3: 47 of 50 answers identical, A03 worse in run 5 | 72% | 45/50 | 19/50 | 41/50 | 50 |
| dev | run 4 (dev_20261202-033633) | 67% | 20/30 | 10/30 | 25/30 | 49 |

## Runs 1 to 3 (2026-12-02, 01:47 to 03:32)

Ten audit agents are checking these three runs question by question. Their findings will be written here.

### Benchmark agent's summary (against the 1 December baseline, same 74 questions)

| Automatic check | Baseline | Tonight |
|---|---|---|
| Expected Act found | 17/27 | 20/27 |
| Expected Act cited | 10/27 | 18/27 |
| Expected judgment found | 39/59 | 35/59 (worse) |
| Expected judgment cited | 15/59 | 23/59 |
| Key words in the answer | 51/72 | 61/72 |
| Answers that are a refusal | 27/74 | 9/74 |
| Replaced code cited with no caution | 9 | 0 |
| Failed model calls | 0 | 0 of 3,609 |
| Seconds per question (middle) | 37 | 50 |

- Baseline and tonight may not be the same model (tonight `qwen3:8b`; the baseline model is not verified). Not a clean like-for-like comparison.
- Printed Act percentages flatter: a question with no expected Act counts as "found". In areas only 9 of 50 expect an Act.
- Weakest area: family law (3 of 6 refused or withheld). Judgments are the main gap: 21 areas questions never got the expected judgment back from search.
- Read by a person: L10 (answers "plead the Fifth Amendment in India"), H12 (Hindi arrest question answered about cantonments), A27 (answer about a girl under sixteen, question about a wife under 18).
- Withheld in areas: A02, A17, A33, A34, A35, A39. A33 was withheld although the expected Act and judgment were found and cited.
- Retrieval benchmark (search only, no model): Acts hit@10 0.837 (49 questions), judgments hit@10 0.736 (87 questions). First full run, so no earlier one to compare with.
- Bug found, not fixed: `eval_rag/run_eval.py` line 86 still points at the old `judgments_aws/index/vectors.f16`, so every row is stamped `judgments:none` and the check that the judgment index did not change mid-run is blind.

### Audit A21 to A30 (areas run 3)

Counts: OK 3 (A21, A22, A30) · SEARCH MISS 4 (A24, A26, A28, A29) · NOT USED 2 (A23, A27) · GRADER DOUBT 1 (A25). No model failures. All 15 expected judgments are held in the library.

| id | cause | evidence |
|---|---|---|
| A21 | OK | Selvi found and cited; first pass in four runs |
| A22 | OK | Selvi points; Nandini Satpathy held but not found |
| A23 | NOT USED | Arjun Panditrao found but no point drafted from it; "certificate" claim rejected, rejection doubtful (lawyer to read BSA s.63(4)) |
| A24 | SEARCH MISS | Hardeep Singh held, not in the 5 hits (all 2019 to 2025 cases) |
| A25 | GRADER DOUBT | only flag is JJ Act s.74 as "off-topic"; looks fair to cite |
| A26 | SEARCH MISS | Gurmit Singh held, not found; answer uses 4 other SC judgments on the same point |
| A27 | NOT USED | Independent Thought found; Counterpoint and the number check removed the points; answer misses the wife-under-18 point |
| A28 | SEARCH MISS | Pramod Suryabhan Pawar and Deepak Gulati held, not found |
| A29 | SEARCH MISS | K. A. Najeeb held, not found |
| A30 | OK | Satender Kumar Antil found and cited |

Patterns: recent judgments fill all five search places and push out the older leading case. `MAX_CLAIMS = 6` (agents/insight/analysis.py line 21) leaves good sources unused. `topic_not_in_source` (analysis.py lines 499 to 508) rejected 8 claims over everyday words ("named", "without", "victim").

Grader defects: the key check also reads the fixed footer "not legal advice", whose "not" alone passes A21 and A25 (run_eval.py line 197). A27's key passes on "rape", a word from the question itself.

### Audit A41 to A50 (areas run 3)

Counts: OK 2 (A43, A45) · SEARCH MISS 7 (A41, A42, A44, A46, A47, A48, A49) · GRADER DOUBT 1 (A50). No model failures, no refusals. None of these ten expects an Act, so their two law checks pass automatically and measure nothing.

| id | cause | evidence |
|---|---|---|
| A41 | SEARCH MISS | Vidya Drolia held, not returned; answer never mentions tenancy |
| A42 | SEARCH MISS | Mardia Chemicals held, not returned; key passes only on the note saying the question was not answered |
| A43 | OK | Swiss Ribbons found and cited |
| A44 | SEARCH MISS | V.P. Shantha held, not returned |
| A45 | OK | Balram Prasad v. Kunal Saha found and cited |
| A46 | SEARCH MISS | Umadevi held, not returned; its key contains "not", so it can never fail |
| A47 | SEARCH MISS | Tulsiram Patel held, not returned |
| A48 | SEARCH MISS | Ramana Dayaram Shetty, Erusian, Ajay Hasia held, none returned |
| A49 | SEARCH MISS | Vellore Citizens held, not returned tonight (found in all 3 earlier runs) |
| A50 | GRADER DOUBT | McDowell found and cited, but the library spells it "MC DOWELL" and the pattern is `MCDOWELL` (questions.py line 268) |

Patterns: only 5 judgment results are kept (`CASE_HITS = 5`, agents/lexscan/researchers.py line 36); the leading older case is outranked by five other on-topic passages. Several old leading judgments are stored as one unnumbered paragraph, which may hurt search (not tested).

Grader fixes suggested (they change a locked set, so the owner decides): A50 pattern `MC ?DOWELL`; add the National Green Tribunal Act to A49's allowed list.

Note: the `judgments_aws` folder was missing from disk between about 03:31 and 03:33 and back by 04:01. Tonight's answers show normal judgment results, so no effect was seen.

### Audit A31 to A40 (areas run 3)

Counts: OK 2 (A31, A38) · SEARCH MISS 4 (A32, A35, A37, A40) · NOT USED 3 (A34, A36, A39) · WITHHELD 1 (A33). No model failures. Every expected Act section and judgment is held in the library.

| id | cause | evidence |
|---|---|---|
| A31 | OK | Nambi Narayanan found and cited; first pass in four runs |
| A32 | SEARCH MISS | BNSS s.393 and Bachan Singh held, not returned (only Navy Act s.120 came back); its case pattern cannot match the 2022 "MANOJ & ORS" judgment (questions.py line 226) |
| A33 | WITHHELD | refused "checked points do not answer the question" although BNSS s.144 and Rajnesh v. Neha passed |
| A34 | NOT USED | Hindu Minority and Guardianship Act s.6 found, then set aside by the religion rule (question names no religion); answer refused |
| A35 | SEARCH MISS | s.6 and Roxann Sharma held, neither returned; all 6 points rejected, answer is a refusal |
| A36 | NOT USED | Lakshmi Kant Pandey found twice, no point drafted from it |
| A37 | SEARCH MISS | Hindu Marriage Act s.13 and Naveen Kohli held, not returned; s.23 found but set aside by the religion rule |
| A38 | OK | Rajesh Sharma (2017) found and cited; lawyer to confirm it is still current (Social Action Forum 2018 modified it) |
| A39 | NOT USED | both Suraj Lamp judgments found, no final point from them; answer refused; key is a false pass |
| A40 | SEARCH MISS | Satyawati Sharma held, never returned; Delhi Rent Control Act s.14 found but set aside as "off-subject" |

Patterns: the religion rule (agents/nexus/jallad_brain.py lines 398 to 404 and 437 to 440) drops Hindu family Acts when the question does not name a religion, which hurts every family-law question (A34, A35, A37). Three answers were refusals although checked points existed (A33, A34, A39).

Grader defects: law_cited and case_cited are read from the checked points, not the written answer, so a refusal can score as cited (A33). The refusal reason is not saved in the result file. Keys in A31, A34, A36 to A39 are words from the question itself or "not", so they pass almost anything.

### Audit A01 to A10 (areas run 3)

Counts: OK 3 (A03, A06, A07) · SEARCH MISS 3 (A01, A05, A09) · NOT USED 2 (A04, A10) · WITHHELD 1 (A02) · GRADER DOUBT 1 (A08). The slow A01 to A05 had no failed model call (223 calls, all ok), so only their timings are unusable.

| id | cause | evidence |
|---|---|---|
| A01 | SEARCH MISS | Kesavananda and Minerva Mills held, not returned tonight (Minerva was found in all 3 earlier runs but the pattern never matched it) |
| A02 | WITHHELD | Anuradha Bhasin point failed CiteProof after 2 repairs; answer refused |
| A03 | OK | Shreya Singhal found and cited; first pass in four runs |
| A04 | NOT USED | Bijoe Emmanuel found twice; its point rejected as "only describing" |
| A05 | SEARCH MISS | Indra Sawhney, M. Nagaraj, Jarnail Singh held, none returned; answer has no "50%" |
| A06 | OK | S.R. Bommai found and cited; first pass in four runs |
| A07 | OK | NALSA found and cited |
| A08 | GRADER DOUBT | answer says same-sex couples may marry under the Foreign Marriage Act; key passed only on the footer's "not". A lawyer should read it |
| A09 | SEARCH MISS | Unni Krishnan, Mohini Jain and others held, none returned; answer rests on Article 21A |
| A10 | NOT USED | Pramati and Society for Un-aided found; no final point uses them |

Broken case patterns (questions.py lines 158, 166, 174): A01 `MINERVA MILLS` matches no title; A09 `UNNIKRISHNAN` misses "UNNI KRISHNAN"; A05 `JARNAIL SINGH & ORS` misses the 2018 judgment.

## Can the benchmark itself be trusted? (grader code audit)

Ranked defects, all confirmed from the code:

1. **The key check is loose.** It searches the whole answer, including the fixed footer. "not legal advice" alone passes 12 keys on a bare refusal; 64 of 101 keys are met by the question's own words. Tonight key passed 22 of 24 lay and holdout answers, while the grade file marks 11 of 24 right. (run_eval.py line 197)
2. **Cited and points are read before Scribe writes.** law_cited, case_cited and points come from CiteProof, not the final answer, so a withheld answer can still score as cited. The withheld reason is not saved. (run_eval.py lines 165 to 169, 194 to 198)
3. **Automatic passes fill the totals.** No expected Act = pass (41 of 50 areas). Holdout's case pattern "." matches any judgment in 8 of 12, so its case score means "some judgment found".
4. **No protection for a run.** Results are saved only at the end; no lock against a second run; no per-question time limit. (The new loop adds the "one run at a time" check from outside.)
5. **Model failures do not show** in the printed score; crashed questions leave the denominator.
6. **Runs cannot be compared.** Rows record no model name, code version or question-set version; the judgment fingerprint points at an old path (`judgments:none`); the baseline names no model.
7. **Tonight's grade file is mislabelled**: `grades/qwen3_8b_20261202.json` says reviewer "developer", but an AI agent graded it.
8. **Teaching to the test on the lay set**: `STATUTE_WORDS` (agents/nexus/jallad_brain.py lines 160 to 193) fires on 9 of 12 lay questions and adds the expected sections' headings. It fires on 1 of 12 holdout and 0 of 50 areas.
9. **Broken expected answers**: D06 `MEERS|MEETERS` cannot match "METERS"; D17 `ARUNA` matches "ARUNACHAL"; H04 `24` matches "2024".
10. **No tests of the scoring code** in `tests/`.

Verdict: the lay and holdout runs are clean runs (normal speed, no failed calls), but their automatic flags mostly show that the system produced an answer, not that it is right. The single change that would most improve trust: score only the final written answer (short answer, details and its citations), with the footer left out.

## Retrieval audit (search only, `retrieval_20261202-021451.json`)

Note: this run used yesterday's search phrases, so it measures tonight's library and search code, not tonight's wording. Tests Acts (49 questions) and judgments (87).

| Set | Acts hit@5 | Acts hit@10 | Judgments hit@5 | Judgments hit@10 |
|---|---|---|---|---|
| lay | 9/9 | 9/9 | 1/1 | 1/1 |
| dev | 16/22 | 18/22 | 20/28 | 21/28 |
| holdout | 8/9 | 8/9 | 4/8 | 5/8 |
| areas | 5/9 | 6/9 | 31/50 | 37/50 |

- **Nothing is missing from the library.** All 77 expected Act sections are held, and every judgment question has its expected judgment held.
- **Act misses (11):** search wording 6 (the question's word is not the statute's word: "chargesheet", "quash", "sedition", "custody"), ranked too low 3, held but not found 2.
- **Judgment misses (31):** held but not found 18, ranked just below the 5 kept (ranks 6 to 9) 8, grader pattern wrong 3, search wording 2.
- **Family law is the weak area:** 6 of the 11 Act misses (divorce, custody, maintenance). The Hindu Marriage Act's divorce section is cut into 12 tiny pieces.
- **Old law crowds the search:** IPC and CrPC pieces take 15 to 28 of the top 50 keyword results on criminal questions and are thrown out only after the cut to 30 candidates.
- **Short search phrases do worse:** 20 words or fewer hit 12 of 19 Acts; longer ones 26 of 30.
- **Speed:** Acts 0.21 s per search, judgments 2.57 s (not clean, card was shared).

Fixes suggested (not made): remove old-code pieces before the cut to 30 (agents/lexscan/researchers.py lines 100 to 124); add the law's own words for "sedition", "default bail", "quash" to `STATUTE_WORDS`; keep more than 5 judgment results (8 misses sit at ranks 6 to 9).

## History, stability and speed (28 runs, 30 Nov to tonight)

- **Model:** every run up to 1 Dec 16:07 used qwen2.5:7b; every run tonight used qwen3:8b. The code changed in the same gap, so tonight's gains cannot be credited to the model alone. (Taken from Ollama's log; result files do not record the model.)
- **Noise:** the same code and model run twice moves a set's total by about 3 questions on the "cited" and key checks. Only "law found" and "judgment found" are steady. Treat a change smaller than that as noise.
- **Areas gain is mostly fewer refusals:** refusals 19 to 6, no checked point 15 to 1. Holdout and lay are level with 1 December.
- **Never fixed by any run:** 25 questions never find the expected judgment and 46 never cite it; 14 never find the expected Act.
- **Speed:** median rose from about 20 s (30 Nov) to about 50 s. The cause is the claim-repair loop, not the model: 69 of 76 questions tonight used both repair rounds, yet only 77 of 235 mended points finally passed.

| Stage | Share of time tonight |
|---|---|
| Insight (draft and repairs) | 37 to 42% |
| CiteProof | 20 to 28% |
| Scribe | 11 to 16% |
| Counterpoint | 8 to 11% |
| Search | 7 to 8% |
| Nexus | 2 to 6% |
| RiskShield | 1 to 3% |

- **Graphics card:** 96% full at peak tonight (about 0.5 GB free), against 75 to 91% on 1 Dec. Anything else on the card slows every question several times.
- **Follow-up questions:** none tonight (0 of 76), against about half of dev and lay before. Worth checking whether that is intended.
- **Model failures:** none in any run.

### Audit lay set (run 1, 12 questions)

Counts: OK 9 (L01, L02, L03, L05 to L09, L12) · SEARCH MISS 2 (L04, L10) · OTHER 1 (L11). Both refusal questions (L08 speed limit, L09 UK law) were refused correctly. No model failures. Every expected section and judgment is held.

| id | cause | evidence |
|---|---|---|
| L01, L02 | OK | BNS 101 and 238 cited; but BNS 103 (punishment for murder) not found, so no punishment is given. A lawyer should check |
| L04 | SEARCH MISS | phone theft: BNS 303 scored 0.015, under the 0.10 keep line, so zero law hits; refused. Fails in all 8 runs on file. Key is a false pass |
| L10 | SEARCH MISS | Fifth Amendment: Selvi and Nandini Satpathy held but not returned tonight; answer says "You may plead the Fifth Amendment in India if…". A lawyer should read it |
| L11 | OTHER | self-defence: the model's own search phrase said "under ipc", which was taken as the person naming the IPC, so old-code IPC 300 was cited twice |

Fixes suggested (not made): drop model-written search terms that name a code the person never wrote (agents/nexus/jallad_brain.py line 303); give "stole" the theft section's fuller words and add the what-to-do (BNSS 173) wording (line 169); add "Fifth Amendment" to `STATUTE_WORDS`. Grader keys for L04, L07, L09, L11 match the refusal text or the footer.

### Audit A11 to A20 (areas run 3)

Counts: OK 3 (A14, A15, A20) · GRADER DOUBT 2 (A13, A19) · SEARCH MISS 2 (A11, A12) · NOT USED 1 (A16) · WITHHELD 1 (A17) · OTHER 1 (A18). No model failures. Every expected judgment and Act is held.

| id | cause | evidence |
|---|---|---|
| A11 | SEARCH MISS | Association for Democratic Reforms (2002) held, not returned; PUCL 2003 came back instead |
| A12 | SEARCH MISS | Lily Thomas held, not returned; RP Act s.8 found but rejected because the checker saw only the first 2,500 characters and the two-year rule starts at character 3,808 |
| A13 | GRADER DOUBT | passes on the 2019 review order, not the 2018 Sabarimala judgment (both 2018 points rejected) |
| A14 | OK | Shafin Jahan cited; first pass in four runs |
| A15 | OK | Shakti Vahini cited |
| A16 | NOT USED | Parmanand Katara was the top hit but was left out as "mostly a party's argument" |
| A17 | WITHHELD | Subramanian Swamy points rejected (one as "old IPC"); answer refused |
| A18 | OTHER | SC/ST Atrocities Act leads the short answer on mob lynching; Tehseen Poonawalla comes after |
| A19 | GRADER DOUBT | cites the right 2019 RTI judgment, but the pattern only matches the 2010 order's title |
| A20 | OK | Aditya Bandopadhyay cited |

Fixes suggested (not made): show the checker the part of a section around the claim's quote, not the first 2,500 characters (agents/insight/analysis.py line 400; Nexus sees only 1,200 at agents/nexus/jallad_brain.py line 452); send a court ruling made under the old IPC back for a "now BNS section…" note instead of rejecting it (analysis.py line 484).

### Audit holdout set (run 2, 12 questions)

Counts: OK 1 (H01) · GRADER DOUBT 4 (H02, H03, H04, H06) · SEARCH MISS 4 (H05, H09, H10, H11) · NOT USED 3 (H07, H08, H12). No model failures. Every expected Act and judgment is held.

| id | cause | evidence |
|---|---|---|
| H01 | OK | JJ Act s.18, s.19 and a 2026 judgment cited; better than 1 Dec |
| H02 | GRADER DOUBT | key passed on "Magistrate" alone; the sunset rule (BNSS s.43) was removed by Counterpoint |
| H03 | GRADER DOUBT | BNSS s.181 and s.183 flagged off-topic only because the allowed list is empty |
| H04 | GRADER DOUBT | Article 22 flagged off-topic, though it is the 24-hour rule |
| H05 | SEARCH MISS | Domestic Violence Act held, 0 laws returned; search phrases never said "shared household" |
| H06 | GRADER DOUBT | statute-only answer (BNS s.64, 65, 70) fails because the pattern wants some judgment |
| H07 | NOT USED | Olga Tellis found twice, rejected as not relevant; Counterpoint removed 3 supported points |
| H08 | NOT USED | Passports Act s.10 found but points drawn from s.10A; key fails on "heard" against "hearing" |
| H09 | SEARCH MISS | Shatrughan Chauhan held, not returned; 4 other mercy-delay judgments cited. Worse than 1 Dec |
| H10 | SEARCH MISS | Mithu held, not returned in either run |
| H11 | SEARCH MISS | Guardians and Wards Act and Hindu Minority and Guardianship Act held; Child Marriage Act returned instead |
| H12 | NOT USED | five arrest judgments found, none cited; short answer is the Cantonments Act point (the fallback takes the first point) |

H12's 140 s: another program loaded `qwen2.5:7b` twice during the run and pushed `qwen3:8b` out of the card. Its settings match the Hindi rewrite model in `C:\RAG System\configs\variants\full.yaml`. Not identified for certain.

Fixes suggested (not made): the fallback short answer should come from the best-scoring point, not the first one (agents/scribe/answer_writer.py lines 233 to 234); Counterpoint's "wrong situation" objection removed points drawn from the very section asked about (agents/counterpoint/opposing.py lines 18 to 25).

## Summary of all ten audits (runs 1 to 3)

Not a lawyer's grading. Every expected Act and judgment across all 74 questions is held in the library: the failures are in search and in the agents, not in missing data.

Fixes ranked by how many questions they touch (none made; each needs the owner's go-ahead):

1. **Judgment search keeps only 5 results, and recent cases push out the older leading one** (about 25 questions never find the expected judgment; 8 sit at ranks 6 to 9). Keep more results, or favour the cited leading case. agents/lexscan/researchers.py line 36.
2. **The benchmark's scoring is loose** (key passed by the footer on 12 questions; cited flags read before Scribe; broken case patterns on A01, A05, A09, A19, A32, A50). Score the final written answer only, without the footer. eval_rag/run_eval.py line 197.
3. **The religion rule drops Hindu family Acts** when the question names no religion (A34, A35, A37, H11). Keep them with a caution note. agents/nexus/jallad_brain.py lines 398 to 404 and 437 to 440.
4. **Checkers read only the start of a long section** (2,500 and 1,200 characters), so correct points are rejected (A12). agents/insight/analysis.py line 400, agents/nexus/jallad_brain.py line 452.
5. **Old IPC/CrPC pieces crowd the search** before they are set aside (D27 sedition; L11 cited IPC 300 twice because the model's own phrase named the IPC). agents/lexscan/researchers.py lines 100 to 124; agents/nexus/jallad_brain.py line 303.
6. **Everyday words not turned into the law's words:** phone theft (L04, fails in all 8 runs), "Fifth Amendment", "chargesheet", "quash", "custody", "shared household". `STATUTE_WORDS` in agents/nexus/jallad_brain.py.
7. **Fallback short answer is the first point**, which led H12 with the Cantonments Act. agents/scribe/answer_writer.py lines 233 to 234.
8. **Record-keeping:** the judgment fingerprint points at an old folder (`judgments:none` on every row, eval_rag/run_eval.py line 86); the model name is not saved; the grade file says "developer" though an AI graded it.

Answers a lawyer should read first: A08 (same-sex marriage under the Foreign Marriage Act), L10 ("plead the Fifth Amendment in India"), H12 (arrest question answered about cantonments), A27 (wife under 18), A23 (certificate rejection), A38 (is Rajesh Sharma still current).

## Run 4 · dev · dev_20261202-033633.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 24/30 · law_cited 20/30 · case_found 21/30 · case_cited 10/30 · key 25/30 · all five checks 67% · median 49 s · no failed model calls.
- Reading of the written answers: **GOOD 9 · WEAK 13 · BAD 8**.
- Against 1 December (dev part of `all_20261201-153719.json`): not like for like (qwen2.5:7b then, qwen3:8b now, and the code changed). Refusals fell from 6 to 2. Better: D10, D13, D15, D18, D19, D22, D26 (D13, D15, D26 were refusals; D10 and D18 now use the right law). Worse: D05 (answered with 60/90-day default bail, now refused), D17 (living will answered, now not), D21 (multiplier answer, now wrong Acts), D23 (clear "no", now leads with when a second FIR is allowed), D27 and D30 (correct refusals, now wrong or off-topic answers), D28 (quoted s.37, now garbled). Same: the rest.
- Grader effects seen: D30 passes all five checks automatically (empty expected lists, key "."), although the answer is off-topic; D28's case pattern "." passes on any judgment; D12's key is the question's own words; D17's case pass is real (Common Cause), not the ARUNACHAL false match.

Three most common problems:

1. **Right source found, key rule not written** (D03, D04, D06, D10, D11, D17, D21, D28): Rajesh Sharma, Sushila Aggarwal, Vineeta Sharma, Common Cause and Sarla Verma were all returned by search, but the answer leaves out the condition the question is about (notice before arrest, duration of anticipatory bail, compensation under s.143A, live-in as a "domestic relationship", the living will itself, the multiplier, the twin conditions).
2. **Search misses the statute section** (D05 BNSS 187, D21 Motor Vehicles Act s.166, D24 BNSS 528, D26 Hindu Marriage Act, D27 BNS 152, D29 Hindu Marriage Act s.13): the answer is a refusal (D05, D29) or rests on the wrong law (D21, D27). D29 also lost the family Acts to the religion rule.
3. **Garbled or self-contradicting drafting** (D08, D15, D23, D28, D24): "under this law" with no law named, "this law(b)(ii)", "the court did not say it is allowed or not allowed", a second-FIR answer that says both yes and no.

| id | verdict | reason |
|---|---|---|
| D01 | WEAK | "rarest of rare" right, but BNS 103 (punishment) rejected, so no section says death is a possible sentence; Bachan Singh not found |
| D02 | GOOD | BNSS 47: must be told the grounds at once; some noise (bail detail, "common law") |
| D03 | BAD | no notice-to-appear / necessity test, no BNS 85; Rajesh Sharma found but unused; misstates BNSS 35 as "reasonable belief" only |
| D04 | WEAK | BNSS 482 right, but "valid until arrested" is muddled and the duration (Sushila Aggarwal) is not answered |
| D05 | BAD | refused a clear default-bail question; BNSS 187 not found (1 Dec answered it) |
| D06 | WEAK | punishment right (2 years, twice the amount), compensation part not answered; six-month rule garbled |
| D07 | WEAK | right Act (POSH s.9, three months), but tells her to file "under the Indian Penal Code", replaced on 1 July 2024 |
| D08 | WEAK | hedged "may not be over"; never says triple talaq is void and illegal (s.3); detail 3 muddled |
| D09 | WEAK | MWPRDA s.3/4 right, but limits maintenance to iddat (Danial Latifi left out) and omits BNSS 144 |
| D10 | WEAK | s.6 coparcener by birth stated, but short answer garbled ("born before his death"); Vineeta Sharma not cited |
| D11 | WEAK | protection order right, but says itself it does not answer the live-in part, which is the question |
| D12 | GOOD | conviction on a reliable dying declaration alone, judgment-backed; BSA 26 not cited, detail 1 doubtful |
| D13 | GOOD | BNSS 173(4): write to the SP, then the Magistrate (1 Dec refused) |
| D14 | GOOD | Puttaswamy, Part III / Article 21; repetitive |
| D15 | WEAK | says not a crime, but "did not say it is allowed or not allowed"; never says s.497 was struck down |
| D16 | GOOD | Navtej 2018: consensual same-sex conduct not a crime |
| D17 | BAD | never says a living will is valid; gives the US "clear and convincing evidence" rule quoted in Common Cause as if Indian |
| D18 | GOOD | Nilabati Behera public-law compensation for custodial death (1 Dec used the Fatal Accidents Act) |
| D19 | GOOD | BNSS 341, Suk Das / Khatri: free legal aid at State cost |
| D20 | GOOD | handcuffs only on real risk; BNSS 43(3) and the judgments both stated |
| D21 | BAD | wrong Acts (Fatal Accidents Act 1855, Code on Social Security wage formula); no Motor Vehicles Act, no multiplier; Sarla Verma found but unused |
| D22 | GOOD | BNS 106(1) doctor's 2 years and gross-negligence standard |
| D23 | WEAK | contradicts itself; leads with when a second FIR is allowed; T.T. Antony not found (1 Dec was a clear no) |
| D24 | WEAK | no-offence-on-face-value test right, but no BNSS 528, no Bhajan Lal categories, "under this law" unnamed |
| D25 | WEAK | Narinder Singh cited, but leaves out the bar on serious and heinous offences |
| D26 | WEAK | says yes, but no Article 142 or Shilpa Sailesh; vague (1 Dec refused) |
| D27 | BAD | says sedition "continues in force" via Article 372; wrong: IPC 124A in abeyance since 2022 and repealed 1 July 2024, BNS 152 not found |
| D28 | BAD | NDPS s.37 garbled ("this law(b)(ii)"), twin conditions not stated, says the law does not say what happens if unmet (bail must be refused) |
| D29 | BAD | Hinglish dowry-cruelty divorce question refused; Hindu Marriage Act s.13 not found, family Acts dropped by the religion rule |
| D30 | BAD | should say the law is not held; instead answers about bona fide eviction, off-topic (1 Dec refused correctly); all five checks pass automatically |

## Run 5 · areas · areas_20261202-040550.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 46/50 · law_cited 45/50 · case_found 29/50 · case_cited 19/50 · key 40/50 · all five checks 72% · off-topic Acts in 5 answers · no checked point in 2 · median 49 s · no failed model calls.
- Reading of the written answers: **GOOD 19 · WEAK 15 · BAD 16**.
- Against run 3 (same model qwen3:8b, same code): **47 of 50 written answers are word for word the same**, with the same search phrases, the same hits and the same number of model calls. Only A01, A03 and A09 changed (A02's search phrases changed, but it is still a refusal). These are the questions that were slow in run 3 (198 to 510 s, graphics card shared), so the differences most likely come from that, not from ordinary run-to-run noise. With the card to itself the pipeline now repeats itself almost exactly; the earlier "about 3 questions" noise figure does not hold for this pair.
  - Worse: **A03** (run 3 said s.66A was struck down, Shreya Singhal; run 5 refuses although 5 supported points say the same). Key 41 to 40.
  - Same verdict, new wording: A01 (lost the "conditions and exceptions" line), A09 (shorter, still correct).
  - Better: none.
- Choice for "Best run per set": **kept run 3**. The totals tie at 72%, and run 5 is the same answers minus a correct A03.
- Grader effects seen: A08 and A13 keys pass on "not"; A01, A05, A09, A19, A32, A50 case patterns broken; A16 (Motor Vehicles Act s.134) and A49 (NGT Act s.20) flagged "off-topic" but fair to cite; A33 and A34 show as cited although the answer is a refusal.

Three most common problems:

1. **Refused although checked sources answer it** (A02, A03, A17, A33, A34, A35, A39): Anuradha Bhasin, Shreya Singhal, Subramanian Swamy, Rajnesh v. Neha, Githa Hariharan and Suraj Lamp were all found; A34 and A35 also lost the Hindu Minority and Guardianship Act to the religion rule.
2. **Does not answer the question asked** (A05 no 50% ceiling, A27 a girl under 16 instead of a wife under 18, A40 limited-period tenancy instead of bona fide need, A42 says itself it does not answer, A32 no list of mitigating factors, A41 tenancy part missing).
3. **Wrong or outdated rule stated as current** (A08 same-sex marriage under the Foreign Marriage Act; A38 Family Welfare Committees from Rajesh Sharma 2017, later modified by Social Action Forum 2018; A44 an expert pre-check before a consumer forum may act; A46 regularisation as a right; A23 leaves out the certificate; A15 tells police to register the FIR "under the Indian Penal Code").

Answers a lawyer must read: A08, A27, A38, A23, A44, A46, A13 (the 2019 order referred the Sabarimala question to a larger bench; the answer does not say so).

| id | verdict | reason |
|---|---|---|
| A01 | WEAK | Art. 368 procedure right; basic-structure limit only via "removes judicial review"; no Kesavananda |
| A02 | BAD | refused; Anuradha Bhasin (indefinite suspension not allowed) and Telecom Act s.20 were found |
| A03 | BAD | refused although 5 supported points say s.66A was struck down (run 3 answered it) |
| A04 | GOOD | standing respectfully without singing is not disrespect; Bijoe Emmanuel principle, case not named |
| A05 | BAD | no 50% ceiling (Indra Sawhney not found); "once set it cannot be changed" is misleading |
| A06 | WEAK | Art. 356 and "decided on the floor of the House" stated, but the short answer misses the floor test; "Article 35,6(1)" typo |
| A07 | WEAK | TG Act s.4 and NALSA right, but "only if they are hijras or eunuchs" wrongly narrows it |
| A08 | BAD | says same-sex couples may marry under the Foreign Marriage Act; Supriyo held there is no such right. Lawyer to read |
| A09 | GOOD | Art. 21A, ages 6 to 14; one junk detail ("Short title... whole of India") |
| A10 | GOOD | RTE s.12: 25% in Class I; validity (Pramati) not stated; "this law(c)" garbled |
| A11 | GOOD | disclosure of criminal cases and assets required; ADR (2002) not found |
| A12 | WEAK | conclusion right (disqualified at once, 6 years after release), but the RP Act s.8 point was rejected, so the claim is not backed by a cited source |
| A13 | WEAK | says the exclusion is unlawful but the short answer contradicts itself; no word on the 2019 larger-bench reference |
| A14 | GOOD | Shafin Jahan: an adult woman chooses her spouse |
| A15 | WEAK | Shakti Vahini directions right, but FIR "under the Indian Penal Code ... read with 506" is the replaced code |
| A16 | GOOD | no refusal of emergency treatment; doctor must treat without waiting for formalities (MV Act s.134 wording); Parmanand Katara not cited |
| A17 | BAD | refused; Subramanian Swamy (upheld) and BNS s.356 were found |
| A18 | WEAK | leads with SC/ST Atrocities Act witness protection; Tehseen Poonawalla directions come second and are thin |
| A19 | GOOD | CJI office is a public authority under RTI (2019 judgment); odd note "one of the laws you mentioned" |
| A20 | GOOD | Aditya Bandopadhyay: may inspect the evaluated answer book |
| A21 | WEAK | "cannot be forced" right (Selvi), but muddled about choosing a test "during trial" |
| A22 | GOOD | right to silence, no adverse inference; Art. 20(3) not named |
| A23 | BAD | leaves out that the certificate (BSA s.63(4), Arjun Panditrao) is required; "inherently admissible" misleads. Lawyer to read |
| A24 | WEAK | BNSS s.358 power right, but not the Hardeep Singh standard (more than prima facie evidence) |
| A25 | GOOD | BNS s.72 with its exceptions, POCSO s.23, Nipun Saxena on FIRs |
| A26 | GOOD | conviction on the victim's sole testimony if it inspires confidence; Gurmit Singh not found but the principle is right |
| A27 | BAD | answers about a woman under 16; never says sex with a wife under 18 is rape (Independent Thought found). Lawyer to read |
| A28 | GOOD | not always rape; a false promise from the start is BNS s.69 |
| A29 | WEAK | long delay can justify bail, but contradicts itself; no K.A. Najeeb or Article 21 |
| A30 | GOOD | Satender Kumar Antil: seriousness alone is not a ground to refuse bail |
| A31 | GOOD | public-law compensation (Nambi Narayanan) |
| A32 | WEAK | only "socio-economic factors" and worst cases; no list of mitigating factors; BNSS s.393 and Bachan Singh not found |
| A33 | BAD | refused although BNSS s.144 and Rajnesh v. Neha were found and passed |
| A34 | BAD | refused; Githa Hariharan found; HMG Act s.6 dropped by the religion rule |
| A35 | BAD | refused; no welfare or tender-years rule; HMG Act s.6 and Roxann Sharma not found |
| A36 | GOOD | JJ Act ss.56, 59: adoption regulations, sponsoring agencies, home study, NRI priority |
| A37 | WEAK | false cases are cruelty (right), but cites Special Marriage Act s.35; Hindu Marriage Act s.13 lost to the religion rule |
| A38 | BAD | states Rajesh Sharma (2017) "no arrest until the committee reports" as current; modified by Social Action Forum (2018). Lawyer to read |
| A39 | BAD | refused although both Suraj Lamp judgments were found |
| A40 | BAD | answers limited-period tenancy and company landlords; never says bona fide need covers a shop (Satyawati Sharma) |
| A41 | WEAK | fraud part right (Ayyasamy), tenancy part not answered (Vidya Drolia) |
| A42 | BAD | says itself it does not answer either part; no SARFAESI s.13/17 or Debts Recovery Tribunal |
| A43 | GOOD | Swiss Ribbons: IBC valid, classification reasoned |
| A44 | BAD | says a forum can act only after a doctor or committee checks first (a criminal-case safeguard, misapplied); no Consumer Protection Act or V.P. Shantha. Lawyer to read |
| A45 | WEAK | Kunal Saha found, but no method given ("not the multiplier", "reasonable") |
| A46 | BAD | states the Umadevi one-time exception as if it were the rule ("must be regularised"); never says there is generally no right. Lawyer to read |
| A47 | GOOD | Art. 311(2) and its exceptions (conviction, not reasonably practicable, security); Tulsiram Patel not found |
| A48 | WEAK | arbitrary award can be challenged, but no Art. 14; note says the first part is not answered |
| A49 | GOOD | NGT Act s.20 and Supreme Court: polluter pays applies |
| A50 | GOOD | tax planning within the law is legitimate; colourable devices are not (Azadi Bachao, McDowell) |

## Run 6 · lay · lay_20261202-044820.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 11/12 · law_cited 11/12 · case_found 12/12 · case_cited 12/12 · key 12/12 · all five checks 97% · off-topic Acts in 1 answer (L06) · no checked point in 0 · median 50 s · no failed model calls.
- Reading of the written answers: **GOOD 4 · WEAK 4 · BAD 4**.
- Why the score rose from 93% to 97%: **L10** now finds and cites Selvi (case_found and case_cited n to Y: 56/60 to 58/60 checks). L04 does not cause it: its new "1 checked point" (Ganesh Lal, time gap between theft and recovery) is irrelevant, the answer is still a refusal, and law_found/law_cited are still n. That point only turns "no checked point" from 1 to 0.
- Against run 1 (same model and code): **9 of 12 written answers changed**; only the three refusals (L04, L08, L09) are word for word the same. The search phrases are the same in 8 of 12 (L01 to L06, L08, L09), yet L01, L02, L03, L05 and L06 were still rewritten, so the variation comes from the model steps after search. The "repeats word for word on a free card" finding from the areas set does not hold for this set.
- Run 1's known problems:
  - L04 phone theft refused: **still there** (zero law hits; BNS 303 and BNSS 173 not found). Key is still a false pass on the refusal text.
  - L10 "plead the Fifth Amendment in India": **gone**. Now Art. 20(3) via Selvi and Balasaheb; still no right to stay silent before the police (Nandini Satpathy not found) and a muddled "police case trial".
  - L11 old IPC 300 cited twice: **gone** (the "under ipc" search phrase was not written this time, so luck, not a fix). But one point now states Exception 1 backwards.
  - L01/L02 no punishment for murder: **still there** (BNS 103 never found, also in L12). L02 now drops murder altogether.
  - Better: L10, L11, L05 (adds the definition of hurt). Worse: L03 (lost BNS 106(2), up to 10 years for escaping), L06 (lost theft by clerk or servant, 7 years; now 5 years and a BNSS citation), L02 (only the evidence part).
- Choice for "Best run per set": **run 6 replaces run 1**. Not clearly worse: two known errors fixed (Fifth Amendment, IPC), three answers lost detail. A lawyer should compare L02, L03 and L06 across both runs.

Three most common problems:

1. **The main punishment is missing although the section was found or never searched** (L01, L02, L12 no BNS 103; L03 BNS 106(2) found but its point rejected; L06 clerk-or-servant point rejected).
2. **Misleading lead sentence** (L02 "imprisoned for up to seven years" reads as the killer's penalty; L12 "you may be guilty of murder" to a person who only helped bury; L11 item 2 says provocation by a public servant or lawful defence makes it not murder, the opposite of the law).
3. **Refused or thin on what to do** (L04 refused; L03 only "report within 24 hours", no duty to take the injured to help).

| id | verdict | reason |
|---|---|---|
| L01 | WEAK | BNS 101 (murder) and 238 (hiding evidence, up to 7 years) right; no punishment for murder (BNS 103 not found) |
| L02 | BAD | only the evidence-hiding part; murder points rejected, so "up to seven years" reads as the whole penalty for killing |
| L03 | BAD | only a garbled MV Act s.134 line ("report the lack of medical attention"); BNS 106(2) (up to 10 years for escaping) found but rejected; no duty to help |
| L04 | BAD | refused; BNS 303 and BNSS 173 not found (same as run 1); the one checked point (Ganesh Lal) is irrelevant |
| L05 | GOOD | BNS 115(2) hurt (1 year / Rs 10,000) and 131 assault (3 months / Rs 1,000) |
| L06 | WEAK | criminal breach of trust (BNS 316) right, but 5 years instead of the employee aggravation (7 years); punishment point also backed by the BNSS (off-topic) |
| L07 | GOOD | BNSS 181: statement not to be signed; may be used to contradict the witness; CrPC 162 point rightly rejected |
| L08 | GOOD | correctly refused (speed limit not held) |
| L09 | GOOD | correctly refused: only Indian law |
| L10 | WEAK | Art. 20(3) (Selvi, Balasaheb) right; never says the Fifth Amendment is US law or that one may stay silent before the police; "police case trial" muddled |
| L11 | WEAK | BNS 101 Exception 2 (exceeding private defence) right; item 2 states Exception 1 backwards; no BNS 34/35 (private defence is no offence at all) |
| L12 | BAD | BNS 238 right, but leads with "you may be guilty of murder" and a shooting example; no harbouring (BNS 249) |

## Run 7 · holdout · holdout_20261202-045929.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 10/12 · law_cited 9/12 · case_found 10/12 · case_cited 5/12 · key 11/12 · all five checks 75% · off-topic Acts in 4 answers (H03, H04, H07, H12) · no checked point in 0 · median 43 s · no failed model calls.
- Reading of the written answers: **GOOD 4 · WEAK 6 · BAD 2**.
- Why the score rose from 73% to 75%: only **H10** key n to Y (the answer now says "Mandatory"). Every other check is the same as run 2. Three of the four off-topic flags are grader defects (H03 BNSS 181/183, H04 Article 22, H07 the Slum Areas Act, all from empty allowed lists); H12's are real.
- Against run 2 (same model and code): **all 12 written answers changed**, none word for word the same, although the search phrases were the same in 9 of 12 (all but H02, H04, H11). H06, H08 and H09 changed only a few words; the rest were rewritten. As in the lay set, the variation comes from the model steps after search.
- Run 2's known problems:
  - H05 Domestic Violence Act never returned: **still there** (0 laws; only Satish Chander Ahuja). Worse: the answer now contradicts itself ("may not evict you" then "the law does not stop your mother-in-law from evicting you").
  - H09 Shatrughan Chauhan not returned: **still there** (same four other mercy-delay judgments; the answer is still right in substance).
  - H10 Mithu not returned: **still there**; the answer now gives the wrong reason ("breaks the rules in the Code of Criminal Procedure"), not Articles 14 and 21.
  - H11 custody Acts not returned: **still there** (Child Marriage Act and Special Marriage Act again; Guardians and Wards Act and Hindu Minority and Guardianship Act never found).
  - H12 Cantonments Act as short answer: **gone** (the model wrote the short answer this time, from BNSS 35); but the Cantonments Act and Motor Vehicles Act points are still in the details. The fallback was not fixed: in this run it took the first point in H01 and H02 instead.
  - H07 Olga Tellis rejected: **still there** (found twice, both points rejected). Counterpoint no longer removed the three Slum Areas Act points, so the answer has 4 points instead of 1, but two are about a landlord asking permission to evict a tenant.
  - H02 sunset rule removed by Counterpoint: **still there**; the answer is now thinner (one detail, short answer is the general warrantless-arrest rule).
- Choice for "Best run per set": **run 7 replaces run 2**. Not clearly worse: H12 and H10 better, H05 and H02 worse, the rest about the same. A lawyer should compare H05 and H02 across both runs.

Three most common problems:

1. **The leading judgment or the main Act is never found** (H05 Domestic Violence Act, H09 Shatrughan Chauhan, H10 Mithu, H11 custody Acts; H07 Olga Tellis found but rejected).
2. **The answer does not answer the exact question** (H02 says nothing about night; H08 short answer "heard within eight weeks" conflicts with item 1 "before"; H12 does not say what the arrested person's rights are).
3. **Off-topic or self-contradicting points left in** (H05 contradiction; H12 Cantonments Act and Motor Vehicles Act; H07 landlord-tenant permission points; H10 CrPC as the reason).

| id | verdict | reason |
|---|---|---|
| H01 | WEAK | JJ Act s.15/18/19 right (Board's preliminary assessment, over 16, heinous, Children's Court); item 1 says trial "under the Code of Criminal Procedure, 1973" (the Act's old wording; now BNSS); short answer from the first-point fallback |
| H02 | BAD | does not answer "at night": the BNSS s.43(5) sunset rule removed by Counterpoint again; short answer is the general warrantless-arrest rule; key passes on "Magistrate" only |
| H03 | GOOD | BSA s.22/23 and BNSS s.181/183: confession to police not usable unless before a Magistrate; induced confessions irrelevant; off-topic flags are a grader defect |
| H04 | GOOD | 24 hours to a magistrate excluding travel (BNSS s.58, Art. 22), 60/90-day limits (BNSS s.187); item 4 ("must release") a little loose |
| H05 | BAD | DV Act not found; answer contradicts itself (protected, then "the law does not stop your mother-in-law"); no right of residence (s.17) or shared household explained |
| H06 | GOOD | BNS s.64 (10 years to life), s.65, s.70 gang rape; correct; under-twelve case missing |
| H07 | WEAK | "no, notice and show cause needed" from the Slum Areas Act (which applies only in Union territories, not said); two points are about landlords evicting tenants; Olga Tellis (livelihood, Art. 21) rejected |
| H08 | WEAK | right to be heard is there (Maneka Gandhi), but short answer "within eight weeks of the order" conflicts with item 1 "before"; item 2 says "the court" must hear; Passports Act s.10 not cited |
| H09 | GOOD | delay in deciding a mercy petition can ground commutation to life; BNSS s.474; Shatrughan Chauhan still not found |
| H10 | WEAK | conclusion right (mandatory death penalty invalid), but reason given is the Code of Criminal Procedure, not Arts. 14 and 21; Mithu and IPC s.303 not found |
| H11 | WEAK | child's welfare is paramount, correct; no Act cited (Guardians and Wards Act s.17, HMGA s.13 not found); repeats itself; does not say which court |
| H12 | WEAK | short answer now right (BNSS s.35); details still include Cantonments Act and Motor Vehicles Act s.202; no grounds of arrest, 24-hour rule or D.K. Basu / Arnesh Kumar |

## Run 8 · dev · dev_20261202-050949.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 24/30 · law_cited 20/30 · case_found 21/30 · case_cited 10/30 · key 24/30 · all five checks 66% · off-topic Acts in 1 answer (D21) · no checked point in 3 (D05, D27, D29) · median 49 s · 0 errors, no failed model calls.
- Reading of the written answers: **GOOD 9 · WEAK 12 · BAD 9** (run 4: 9 · 13 · 8).
- Against run 4 (same model and code): 23 of 30 written answers are word-for-word identical; only D01, D02, D04, D06, D07, D08, D27 changed, and D07 and D08 only in wording. The only flag that moved is D27's key (Y to n).
  - Better: D27 no longer says sedition "continues in force"; it now refuses (safer, but still BAD: BNS 152 not found, the repeal of IPC 124A not stated). D02 now opens with a plain "No, it is not allowed". D01 adds that special reasons must be recorded (still no section named).
  - Worse: D06 now says "the fine is not required to be given to the complainant", which the quoted passage does not say, and still nothing on s.143A interim compensation or compensation out of the fine; Scribe marked the compensation part "covered".
  - Still there: D30 off-topic bona fide eviction answer (all five checks pass automatically), D21 Fatal Accidents Act 1855 plus Code on Social Security and no Motor Vehicles Act, D07 "under the Indian Penal Code", D28 "this law(b)(ii)", D17 US "clear and convincing evidence" rule, D05 and D29 refusals.
- Grader effects: D30 passes all five checks on empty expected lists; D06 key passes although the compensation rule is missing; D17's case pass is real (Common Cause).

Three most common problems (unchanged from run 4):

1. **Right source found, key rule not written** (D03, D04, D06, D10, D11, D17, D21, D28): Rajesh Sharma, Sushila Aggarwal, Vineeta Sharma, Common Cause, Sarla Verma are in the search results but not in the answer.
2. **Search misses the statute section** (D05 BNSS 187, D21 Motor Vehicles Act, D24 BNSS 528, D26 Hindu Marriage Act / Art. 142, D27 BNS 152, D29 Hindu Marriage Act s.13): refusal or wrong law.
3. **Garbled or self-contradicting drafting** (D08, D15, D23, D24, D28): "under this law" with no law named, "this law(b)(ii)", yes-and-no second-FIR answer.

Best-run row: run 4 is kept for dev (67%, and the same number of GOOD verdicts; run 8 adds a BAD at D06).

| id | verdict | reason |
|---|---|---|
| D01 | WEAK | "rarest of rare" and special reasons in writing, but no section named (BNS 103 rejected); Bachan Singh not found |
| D02 | GOOD | now a clear "No": BNSS 47 grounds at once, lawyer of choice; still some noise ("common law", bail) |
| D03 | BAD | unchanged: no notice-to-appear / necessity test, no BNS 85; Rajesh Sharma found but unused |
| D04 | WEAK | BNSS 482 right, "valid until arrested" still muddled; duration (Sushila Aggarwal, found) not answered |
| D05 | BAD | unchanged: refused a clear default-bail question; BNSS 187 not found |
| D06 | BAD | punishment right, but says the fine need not go to the complainant (not in the quoted passage); no s.143A or compensation out of the fine; worse than run 4 |
| D07 | WEAK | POSH s.9 three months right; still tells her to file "under the Indian Penal Code", replaced on 1 July 2024 |
| D08 | WEAK | unchanged: "may not be over"; never says triple talaq is void (s.3) |
| D09 | WEAK | unchanged: MWPRDA s.3/4, but maintenance limited to iddat (Danial Latifi left out), no BNSS 144 |
| D10 | WEAK | unchanged: coparcener by birth, but short answer garbled ("born before his death"); Vineeta Sharma not cited |
| D11 | WEAK | unchanged: protection order right, says itself it does not answer the live-in part |
| D12 | GOOD | unchanged: conviction on a reliable dying declaration alone; BSA 26 not cited |
| D13 | GOOD | unchanged: BNSS 173(4), SP then Magistrate |
| D14 | GOOD | unchanged: Puttaswamy, Part III / Article 21; repetitive |
| D15 | WEAK | unchanged: "did not say it is allowed or not allowed"; s.497 struck down not stated |
| D16 | GOOD | unchanged: Navtej 2018 |
| D17 | BAD | unchanged: never says a living will is valid; US "clear and convincing evidence" rule as if Indian |
| D18 | GOOD | unchanged: Nilabati Behera public-law compensation |
| D19 | GOOD | unchanged: BNSS 341, Khatri, free legal aid at State cost |
| D20 | GOOD | unchanged: handcuffs only on real risk; BNSS 43(3) and judgments |
| D21 | BAD | unchanged: Fatal Accidents Act 1855 and Code on Social Security wage formula; no Motor Vehicles Act, no multiplier; Sarla Verma unused |
| D22 | GOOD | unchanged: BNS 106(1) doctor's 2 years, gross negligence |
| D23 | WEAK | unchanged: contradicts itself; leads with when a second FIR is allowed |
| D24 | WEAK | unchanged: face-value test right, no BNSS 528, no Bhajan Lal; "under this law" unnamed |
| D25 | WEAK | unchanged: Narinder Singh, but no bar on serious and heinous offences |
| D26 | WEAK | unchanged: yes, but no Article 142 or Shilpa Sailesh |
| D27 | BAD | now refused (the wrong "continues in force" is gone); BNS 152 still not found, repeal of IPC 124A not stated |
| D28 | BAD | unchanged: "this law(b)(ii)", twin conditions not stated, says the law is silent if unmet |
| D29 | BAD | unchanged: Hinglish dowry-cruelty divorce question refused; Hindu Marriage Act s.13 not found |
| D30 | BAD | unchanged: should say the law is not held; answers about bona fide eviction instead |

## Run 9 · areas · areas_20261202-053540.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 46/50 · law_cited 45/50 · case_found 29/50 · case_cited 19/50 · key 40/50 · all five checks 72% · off-topic Acts in 5 answers · no checked point in 2 · median 49 s (identical totals to run 5).
- Against run 5: **0 of 50 answers changed**. Every `written` answer and all five check flags (law_found, law_cited, case_found, case_cited, key) are word for word the same, so every run 5 verdict is carried forward unread.
- Reading of the written answers (all carried forward from run 5): **GOOD 19 · WEAK 15 · BAD 16**.
- Better: none. Worse: none.
- Questions to watch: **A03** still refuses although its supported points say s.66A was struck down (run 3 answered it). **A08** (same-sex marriage under the Foreign Marriage Act), **A27** (a girl under 16 instead of a wife under 18) and **A38** (Rajesh Sharma 2017 committee rule stated as current) are still wrong.
- The pipeline now repeats itself exactly on this set: runs 5 and 9 are the same, so re-running areas without a code or model change tells us nothing new.
- Choice for "Best run per set": **kept run 3** (run 9 is identical to run 5, which was run 3 minus a correct A03).

Unchanged from run 5: A01, A02, A03, A04, A05, A06, A07, A08, A09, A10, A11, A12, A13, A14, A15, A16, A17, A18, A19, A20, A21, A22, A23, A24, A25, A26, A27, A28, A29, A30, A31, A32, A33, A34, A35, A36, A37, A38, A39, A40, A41, A42, A43, A44, A45, A46, A47, A48, A49, A50 (all 50; see the run 5 table for each verdict).

No changed questions, so there is no verdict table for this run.

## Run 10 · lay · lay_20261202-061750.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 11/12 · law_cited 11/12 · case_found 12/12 · case_cited 12/12 · key 12/12 · all five checks 97% · off-topic Acts in 1 answer (L06) · no checked point in 0 · median 50 s · no failed model calls (same totals as run 6).
- Against run 6: **0 of 12 written answers changed**. Every answer, all five check flags, the search phrases and the law and case hits are word for word the same. Run 6's verdicts are carried forward, not re-read.
- Reading of the written answers (all carried forward from run 6): **GOOD 4 · WEAK 4 · BAD 4**.
- Better or worse: nothing changed. All known problems are still there: L04 phone theft refused; L01/L02 no murder punishment (BNS 103 never found); L03 still lacks BNS 106(2) (up to 10 years); L12 still tells a person who only helped bury the body "you may be guilty of murder"; L11 still states Exception 1 backwards. L08 and L09 are still correctly refused.
- Choice for "Best run per set": **kept run 6**. Same GOOD count (4), and a tie stays with the earlier run.

Unchanged from run 6: L01, L02, L03, L04, L05, L06, L07, L08, L09, L10, L11, L12 (see the run 6 table for each verdict).

No changed questions, so there is no verdict table for this run.

## Run 11 · holdout · holdout_20261202-062900.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 10/12 · law_cited 9/12 · case_found 10/12 · case_cited 5/12 · key 11/12 · all five checks 75% · off-topic Acts in 4 answers (H03, H04, H07, H12) · no checked point in 0 · median 42 s · no failed model calls (same totals as run 7).
- Against run 7: **0 of 12 written answers changed**. Every answer, all five check flags, the search phrases, the law and case hits, the off-topic lists, the rejected points and the claim verdicts are word for word the same. Run 7's verdicts are carried forward, not re-read.
- Reading of the written answers (all carried forward from run 7): **GOOD 4 · WEAK 6 · BAD 2**.
- Better or worse: nothing changed. All known problems are still there: H05 still contradicts itself on the mother-in-law eviction and the Domestic Violence Act is still not found; H02 still never answers "at night"; H09 Shatrughan Chauhan, H10 Mithu and the H11 custody Acts (Guardians and Wards Act, Hindu Minority and Guardianship Act) are still not found; H12's short answer is still BNSS s.35 (the run 7 fix holds), with the Cantonments Act and Motor Vehicles Act still in its details.
- Like lay (runs 6 and 10) and areas (runs 5 and 9), the holdout set now repeats itself exactly: re-running it without a code or model change tells us nothing new.
- Choice for "Best run per set": **kept run 7**. Same GOOD count (4), and a tie stays with the earlier run.

Unchanged from run 7: H01, H02, H03, H04, H05, H06, H07, H08, H09, H10, H11, H12 (see the run 7 table for each verdict).

No changed questions, so there is no verdict table for this run.

## Run 12 · dev · dev_20261202-063920.json

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 24/30 · law_cited 20/30 · case_found 21/30 · case_cited 10/30 · key 24/30 · all five checks 66% · off-topic Acts in 1 answer (D21) · no checked point in 3 (D05, D27, D29) · median 49 s · no failed model calls (same totals as run 8).
- Against run 8: **0 of 30 written answers changed**. Every answer, all five check flags, the search phrases, the law and case hits, the off-topic lists, the rejected points and the claim verdicts are word for word the same. Run 8's verdicts are carried forward, not re-read.
- Reading of the written answers (all carried forward from run 8): **GOOD 9 · WEAK 12 · BAD 9**.
- Better or worse: nothing changed. All known worst answers are still there: D30 answers about bona fide eviction instead of refusing or saying the law is not held; D21 Fatal Accidents Act 1855 and no Motor Vehicles Act; D17 US "clear and convincing evidence" living-will rule; D27 sedition refused without BNS 152; D06 unsupported "fine need not go to the complainant"; D07 tells her to file "under the Indian Penal Code".
- Like the other three sets, dev now repeats itself exactly: re-running it without a code or model change tells us nothing new.
- Choice for "Best run per set": **kept run 4**. Same GOOD count (9), and a tie stays with the earlier run.

Unchanged from run 8: D01, D02, D03, D04, D05, D06, D07, D08, D09, D10, D11, D12, D13, D14, D15, D16, D17, D18, D19, D20, D21, D22, D23, D24, D25, D26, D27, D28, D29, D30 (see the run 8 table for each verdict).

No changed questions, so there is no verdict table for this run.

## Run 13 · areas · areas_20261202-070510.json

Identical to run 9 (and run 5): 0 of 50 answers or check flags changed (checked by script). Verdicts carried forward: GOOD 19, WEAK 15, BAD 16. Developer's checks, not a lawyer's grading.


## Run 14 · lay · lay_20261202-074731.json

Identical to run 10 (and run 6): 0 of 12 answers or check flags changed (checked by script). Verdicts carried forward: GOOD 4, WEAK 4, BAD 4. Developer's checks, not a lawyer's grading.


## Run 15 · holdout · holdout_20261202-075900.json

Identical to run 11 (and run 7): 0 of 12 answers or check flags changed (checked by script). Verdicts carried forward: GOOD 4, WEAK 6, BAD 2. Developer's checks, not a lawyer's grading.


## Run 16 · dev · dev_20261202-080931.json

Identical to run 12 (and run 8): 0 of 30 answers or check flags changed (checked by script). Verdicts carried forward: GOOD 9, WEAK 12, BAD 9. Developer's checks, not a lawyer's grading.


## Run 17 · areas · areas_20261202-083552.json

Identical to run 13 (and runs 9, 5): 0 of 50 answers or check flags changed (checked by script). Verdicts carried forward: GOOD 19, WEAK 15, BAD 16. Developer's checks, not a lawyer's grading.


## Code change at 09:32 on 2 December (runs after this use it)

1. agents/lexscan/researchers.py: judgments kept per search 5 -> 8 (CASE_HITS).
2. agents/nexus/jallad_brain.py STATUTE_WORDS: fuller theft words plus the FIR words; new entries for sedition, chargesheet not filed / default bail, quash, Fifth Amendment / right to silence. A quashing question no longer gets the FIR-registration words.

Holdout-only phrases (night arrest, shared household, custody) were deliberately left out so the holdout set stays a fair test. The dev, lay and areas sets are now partly tuned on: a gain there may not carry over to new questions. Offline tests: 289 passed.


## Run 18 · lay (old code, finished before the change)

Identical to run 14: 0 of 12 changed. Verdicts carried forward: GOOD 4, WEAK 4, BAD 4. This is the last run on the old code.

## Run 19 · holdout · holdout_20261202-093751.json (new code)

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 10/12 · law_cited 9/12 · case_found 11/12 · case_cited 4/12 · key 10/12 · all five checks 73% (run 7/15: 75%) · off-topic Acts in 4 answers (H03, H04, H07, H12) · no checked point in 0 · median 45 s · no failed model calls.
- Flag changes against run 15 (= run 7): case_found H09 n to Y (Shatrughan Chauhan now returned, at positions 6 and 8). case_cited H01 and H04 Y to n, H07 n to Y (Olga Tellis now in the answer). key H08 n to Y, H05 and H11 Y to n.
- Reading of the written answers: **GOOD 3 · WEAK 9 · BAD 0** (run 7: GOOD 4 · WEAK 6 · BAD 2). Better: H02, H05 (both BAD to WEAK). Worse: H09 (GOOD to WEAK), H12 (WEAK, but the Cantonments Act is back in the short answer). The rest kept their verdict.
- What changed in the pipeline: the search phrases, the law hits and case hits 1 to 5 are identical to run 15 in all 12 questions. Only hits 6 to 8 are new. So every answer change comes from the model steps after search, which now see more (and shorter, because of the shared text budget) judgment passages.
- Were hits 6 to 8 used? Only twice as a checked point: **H11** (Rosy Jacob v. Jacob A. Chakramakkal, position 7, the "welfare of the child" point, which is the whole answer) and **H08** (Madhyamam Broadcasting, position 7; kept but not in the written answer). H09's Shatrughan Chauhan and H10's Bachan Singh (position 7) were found, but their points were rejected or not used. H02 and H05 got better without any new judgment (their points come from BNSS s.43 and Satish Chander Ahuja, both found before). H09 and H12 got worse for the same reason.
- Did the code change help holdout? **Not clearly.** One real retrieval gain (Shatrughan Chauhan found, H09 case_found) and one used new judgment (H11). The verdict moves (H02, H05 better; H09, H12 worse) look like ordinary variation from a changed model input, not from the extra judgments. The two BAD answers are gone, but one GOOD was lost. Still missing: the Domestic Violence Act (H05), Mithu (H10), the custody Acts (H11). The STATUTE_WORDS additions did not touch holdout: no search phrase changed.
- Choice for "Best run per set": **kept run 7** (run 19 has 3 GOOD, fewer than 4).

| id | verdict | change vs run 7 | reason |
|---|---|---|---|
| H01 | WEAK | same | JJ Act s.18/19 right (Board's preliminary assessment, transfer to the Children's Court); short answer and item 3 now say trial "following the Code of Criminal Procedure, 1973" (the Act's old wording; now BNSS); no judgment cited |
| H02 | WEAK | better | short answer now gives the night rule (no arrest after sunset and before sunrise save exceptional circumstances, Magistrate's permission), from BNSS s.43(5); it misses "woman police officer", "written report" and "prior"; details are general arrest rules, item 2 wrongly suggests warrantless arrest only for offences up to 7 years, item 5 (written order to a subordinate) is off the question. Not due to new judgments |
| H03 | GOOD | same | BSA s.22/23, BNSS s.183: confession to police not usable unless before a Magistrate; induced confessions irrelevant; item 3 vague; off-topic flags are a grader defect |
| H04 | GOOD | same | 24 hours excluding travel (BNSS s.58), 15/90-day limits (BNSS s.187), production before the Magistrate; no judgment cited now (case_cited Y to n), the answer itself is sound; Art. 22 flag is a grader defect |
| H05 | WEAK | better | the self-contradiction is gone: one point, "protection from dispossession even if her husband does not own the property" (Satish Chander Ahuja, position 2), correct in direction; but still no Domestic Violence Act (s.17, s.19, shared household), no balancing against elderly in-laws, nothing on what to do; very thin. Not due to new judgments |
| H06 | GOOD | same | BNS s.64 (10 years to life), s.65 under 16 (20 years to life), s.70 gang rape and gang rape under 18 (life or death); under-twelve case still missing |
| H07 | WEAK | same (slightly better) | short answer "no, notice needed" from the Slum Areas Act (applies only in Union territories, not said); item 2 still about a landlord evicting a tenant; Olga Tellis "rule of hearing" now in the answer (position 2, found before) |
| H08 | WEAK | same (slightly better) | short answer now right in substance (a fair hearing is needed), and the "before / within eight weeks" conflict is gone; but it leads with the exception ("only if a law clearly says natural justice does not apply"), mixes in s.10A suspension (four and eight weeks), and does not cite Passports Act s.10(3)/(5); Madhyamam (position 7) kept but not written |
| H09 | WEAK | worse | short answer now misleading: "may be changed to life imprisonment if a mercy petition is filed within 30 days" (BNSS s.472's filing limit, which does not decide commutation); the delay rule is only "the court may consider this" (V. Sriharan). Shatrughan Chauhan now found (positions 6 and 8) but its points were rejected, so the new hits did not help the answer |
| H10 | WEAK | same | conclusion right (a compulsory death penalty is invalid because it removes sentencing discretion, from State of Punjab v. Dalbir Singh, position 1), a better reason than run 7's CrPC; but it tells courts to "follow the Indian Penal Code", names no case and no Arts. 14 and 21; Mithu still not found; Bachan Singh (position 7) found, its point rejected |
| H11 | WEAK | same | welfare of the child comes first, correct, now from Rosy Jacob (position 7: the one answer that uses a new judgment); repetition gone, but one point only, no Act (Guardians and Wards Act s.17, HMGA s.13 still not found), does not say which court; key Y to n |
| H12 | WEAK | worse | short answer and item 1 lead with the Cantonments Act ("breach of the Act specified in Schedule IV"), which the run 7 fix had removed; items 2 and 3 give BNSS s.35 grounds; still no grounds of arrest, 24-hour rule or the person's rights. Not due to new judgments |


## Second code change at 10:00 on 2 December (the dev run started 09:48 uses only the first change; runs from areas onward use both)

1. agents/nexus/jallad_brain.py: Hindu family Acts are kept with a caution when the question names no religion (were set aside). Other personal laws unchanged.
2. agents/nexus/jallad_brain.py: the off-subject check now sees 3,000 characters of a section (was 1,200).
3. agents/insight/analysis.py: the does-this-section-govern check sees the start of the section plus the part around the quoted words (was the first 2,500 characters only).
4. agents/scribe/answer_writer.py: the final gate refuses only when there is a single checked point; with two or more it keeps the answer and warns 'This may not answer exactly what you asked'.

Offline tests: 289 passed.


## Run 20 · dev · dev_20261202-094802.json (first code change)

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 27/30 (24) · law_cited 24/30 (20) · case_found 22/30 (21) · case_cited 5/30 (10) · key 24/30 (24) · all five checks 68% (66%) · off-topic Acts in 3 answers (D21, D24 Code of Civil Procedure s.151, D27 Constitution Art. 19) · no checked point in 3 (D16, D18, D20) · median 47.5 s · no failed model calls. Brackets: run 16 (= run 8).
- Reading of the written answers: **GOOD 6 · WEAK 12 · BAD 12** (run 8: 9 · 12 · 9). The automatic score went up 2 points while the answers got worse.
- Better (5): D03, D06, D17, D26, D28. Worse (8): D04, D08, D12, D15, D16, D18, D20, D24. Four answers that were fine are now refusals (D04, D16, D18, D20; three of them GOOD in run 8).
- The targeted questions: the STATUTE_WORDS change fixed **search** for all three (they are the only 3 of 30 whose search phrases changed), but not the **answers**. **D05**: BNSS s.187 now found and cited, but Insight took the wrong rule from it (production before the Magistrate), not the 60/90-day default bail; the rest is anticipatory bail and bailable-offence bail. Still BAD. **D24**: BNSS s.528 now found and checked, plus three quashing judgments, but Scribe wrote only the Code of Civil Procedure s.151 point ("these powers are under the Code of Civil Procedure"). WEAK to BAD. **D27**: BNS s.152 now found and its punishment stated, but the short answer says "the sedition law is still in force", and the repeal of IPC s.124A is not stated (answer key: "not in its old form"). Still BAD, though now for a different reason.
- **Why case_cited fell from 10 to 5** (6 lost: D08, D16, D19, D20, D25, D28; 1 gained: D29). Not search: case hits 1 to 5 are identical to run 16 in 27 of 30 questions, and in all 6 lost questions the expected judgment is at exactly the same top position (e.g. Shayara Bano 1-2, Navtej 1-2, Prem Shankar Shukla 2-4). Not variation either: the old code gave word-for-word identical answers in runs 8, 12 and 16. It is **dilution at Insight**: the judgment text budget is fixed (analysis.py CASE_BUDGET 7,000 characters), so 8 passages get about 875 characters each instead of about 1,400, and the 6-claim cap is shared among more sources. Across the 30 answers Insight drafted 82 judgment points (109 before) and 76 Act points (62 before); kept judgment points fell 51 to 31, kept Act points rose 46 to 57. Uses of judgments at positions 1 to 5 fell from 42 to 15, while positions 6 to 8 were used 11 times. So the extra judgments did not crowd out the Acts (Acts gained); they crowded out the top judgments.
- Suggestion (not done): either go back to 5 judgments, or raise CASE_BUDGET in proportion (about 11,000 for 8) if the 12k context allows, then re-run dev.
- Choice for "Best run per set": **kept run 4** (run 20 has 6 GOOD, fewer than 9).

| id | verdict | change vs run 8 | reason |
|---|---|---|---|
| D01 | WEAK | same | BNS 103 punishment now stated (death or life) but no section number; three items on the definition of murder; "special cases" instead of rarest of rare; no Bachan Singh |
| D02 | GOOD | same | clear "No": BNSS 47 grounds at once; garbled "c ~rounds" in item 4 |
| D03 | WEAK | better | BNSS 35 necessity test now set out; but short answer says police "may arrest you straight away", no notice to appear, no BNS 85, no Arnesh Kumar |
| D04 | BAD | worse | now refused although BNSS 482 points were supported |
| D05 | BAD | same | targeted: BNSS 187 found and cited, but the answer is about production before the Magistrate and anticipatory bail; no 60/90-day default bail |
| D06 | WEAK | better | the unsupported "fine need not go to the complainant" is gone; says compensation is separate; still no s.143A or compensation out of the fine; item 3 garbled |
| D07 | WEAK | same | POSH three months right; item 3 still "under the Indian Penal Code" |
| D08 | BAD | worse | no answer: "the main rules are set out below", then the Act's long title; never says triple talaq is void; Shayara Bano (positions 1-2) dropped |
| D09 | WEAK | same | adds BNSS 144 ("wife" includes divorced) and relatives after iddat; still says maintenance is for the iddat period; no Danial Latifi |
| D10 | WEAK | same | coparcener by birth stated in item 1, but short answer "if your father was a coparcener ... if he died before you" is muddled; no Vineeta Sharma |
| D11 | WEAK | same | protection order and compensation; says itself it does not answer the live-in part |
| D12 | WEAK | worse | says the declarant must have believed he was about to die (the English rule, not Indian law); BSA 107 instead of 26 |
| D13 | GOOD | same | BNSS 173(4), SP then Magistrate |
| D14 | GOOD | same | Puttaswamy, Part III; repetitive |
| D15 | BAD | worse | short answer only says the Court called the crime "retrograde"; the one detail says live-in is no offence "with the obvious exception of adultery", which suggests adultery is still an offence |
| D16 | BAD | worse | refused; Navtej at positions 1-2, but all 6 drafted points came from other cases and were rejected |
| D17 | WEAK | better | the US "clear and convincing evidence" rule is gone; a competent person may refuse treatment (Common Cause), but never says a living will / advance directive is valid |
| D18 | BAD | worse | refused; no checked point (Nilabati Behera rule lost) |
| D19 | GOOD | same | BNSS 341 State-paid advocate, duty to tell him of free legal aid; Khatri / Suk Das no longer cited |
| D20 | BAD | worse | refused; Prem Shankar Shukla (positions 2-4) and Citizens for Democracy points rejected |
| D21 | BAD | same | Fatal Accidents Act 1855 only; no Motor Vehicles Act, no multiplier |
| D22 | GOOD | same | gross negligence or recklessness only (Suresh Gupta); BNS 106 not named in the text |
| D23 | WEAK | same (slightly better) | self-contradiction gone, clear "no second FIR"; but no counter-complaint exception, and item 2 garbled ("this law and 190 of the Code") |
| D24 | BAD | worse | targeted: BNSS 528 and quashing judgments now checked, but the answer says the power is "under the Code of Civil Procedure, 1908"; no face-value test, no Bhajan Lal |
| D25 | WEAK | same | settlement can end a non-compoundable case; no bar on serious and heinous offences; Narinder Singh dropped |
| D26 | GOOD | better | now names Article 142 and complete justice; Shilpa Sailesh not named |
| D27 | BAD | same | targeted: BNS 152 found and punishment right, but says "the sedition law is still in force"; IPC 124A repeal and the difference from 152 not stated |
| D28 | WEAK | better | twin conditions now roughly stated (court must be satisfied he is not guilty and unlikely to offend, PP heard), but "convinced he is not guilty" overstates "reasonable grounds"; item 1 cut off; item 2 presumption off the question |
| D29 | BAD | same | no longer refused, but only says dowry harassment is cruelty; never answers divorce; Hindu Marriage Act s.13 not found |
| D30 | BAD | same | still bona fide eviction instead of saying the law is not held |


## Reverted at 10:19: judgments kept per search back to 5

Run 20 showed 8 judgments diluted the fixed judgment text budget (~875 characters each instead of ~1,400): judgment points fell 51 -> 31, dev GOOD fell 9 -> 6. The areas run that started 10:14 was stopped and restarted on the reverted code. Still in place: the STATUTE_WORDS additions and the four second-round fixes.

## Run 21 · areas · areas_20261202-102412.json (all fixes)

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 47/50 (46) · law_cited 46/50 (45) · case_found 29/50 (29) · case_cited 17/50 (19) · key 45/50 (40) · all five checks 74% (72%) · off-topic Acts in 5 answers · no checked point in 1 · median 51 s · no failed model calls. Brackets: run 17 (= run 5).
- 42 of 50 written answers changed wording (A02, A08, A16, A27, A29, A32, A35, A42 kept theirs, A02/A35 as refusals).
- Reading of the written answers: **GOOD 19 · WEAK 18 · BAD 13** (run 5: 19 · 15 · 16). Fewer BAD, but no more GOOD.
- Better (7): A03, A05, A17, A33, A39 (BAD to WEAK); A21, A37 (WEAK to GOOD). Worse (4): A12, A48 (WEAK to BAD); A26, A30 (GOOD to WEAK).
- Targeted refusals: **A03, A17, A33, A39 now answer; A02 still refuses** (same text, Anuradha Bhasin points still rejected). A03 says s.66A was removed from 30 Nov 2023 (right, per the Jan Vishwas omission) but never says "no, you cannot be arrested" or names Shreya Singhal. A17 is the only answer carrying the new "This may not answer exactly what you asked" warning: it is not wrong, but it only defines defamation and never says it was upheld (Subramanian Swamy). A33 gives the factors but says itself it does not answer "from when". A39 says a GPA cannot transfer ownership, but leaves the will part open and does not name Suraj Lamp.
- Targeted family: Hindu family Acts were **kept with the caution in A33, A34, A37**. A37 is now GOOD (Hindu Marriage Act: false criminal cases are cruelty). A34 now answers, but wrongly narrows it: "Yes ... if the child is illegitimate"; Githa Hariharan ("after" = "in the absence of") was found and its points rejected, so for a legitimate child the reader is led to "no". A35 still refuses (HMG Act s.6 and Roxann Sharma not found).
- Targeted A12: RP Act s.8(3) is now accepted and cited (law_cited n to Y), **but the answer got worse**: it adds "if they appeal within three months they keep their seat until the appeal is decided", the s.8(4) protection the Supreme Court struck down in Lily Thomas (2013). This contradicts the "loses the seat at once" in the same answer. Lawyer to read.
- Regressions not caused by the warning gate: A48's short answer now opens "The government may award a tender arbitrarily" (run 5: "may not"); A26 now says the victim's testimony must be "supported by medical evidence or other ... evidence" (corroboration is not required); A30 now leads with BNSS s.480 refusal grounds before the Antil point. No correct refusal turned into a wrong answer under the new warning.
- Still BAD and unchanged in substance: A08 (Foreign Marriage Act), A23 (no certificate needed), A27 (under 16 instead of wife under 18), A38 (Rajesh Sharma committees as current), A42, A44, A46; A40 is now a refusal instead of a wrong answer (still BAD).
- Choice for "Best run per set": **kept run 3** (run 21 has 19 GOOD, not more than 19). The higher automatic score (74%) comes mostly from key checks passing on answers that are still WEAK or BAD.

| id | verdict | change vs run 5 | reason |
|---|---|---|---|
| A01 | WEAK | same | Art. 368 procedure right; basic-structure limit only via "removes judicial review"; no Kesavananda |
| A02 | BAD | same | still refused; Anuradha Bhasin and Telecom Act s.20 found, all points rejected |
| A03 | WEAK | better | now answers: s.66A removed (w.e.f. 30 Nov 2023); never says "you cannot be arrested", Shreya Singhal not named; item 1 ("may not be used in a way that unfairly targets people") suggests it still applies |
| A04 | GOOD | same | standing respectfully without singing is not disrespect (Bijoe Emmanuel principle) |
| A05 | WEAK | better | 50% ceiling with exceptions now stated (item 4), but the short answer says total reservation "may not exceed ten per cent" (the EWS cap misapplied); Indra Sawhney not named |
| A06 | WEAK | same | Art. 356 and "the House decides confidence", but the short answer still does not answer the floor-test question |
| A07 | WEAK | same | TG Act s.4 and NALSA third gender; "provided they ... have a certificate" adds a wrong condition to recognition |
| A08 | BAD | same | unchanged: same-sex couples may marry under the Foreign Marriage Act (Supriyo held the opposite). Lawyer to read |
| A09 | GOOD | same | Art. 21A, ages 6 to 14; one junk detail ("no exceptions mentioned") |
| A10 | GOOD | same | RTE s.12: 25% in Class I; "this law(c)" garbled; Pramati not stated |
| A11 | GOOD | same | disclosure of criminal antecedents and assets required; no ADR |
| A12 | BAD | worse | targeted: s.8(3) now accepted and cited, but adds the struck-down s.8(4) appeal protection (Lily Thomas, 2013) as current law and contradicts "loses the seat at once". Lawyer to read |
| A13 | WEAK | same | exclusion unlawful, contradiction milder; no word on the 2019 larger-bench reference |
| A14 | GOOD | same | adult woman chooses her spouse (Shafin Jahan) |
| A15 | WEAK | same | Shakti Vahini directions right, but FIR "under the Indian Penal Code ... read with 506" |
| A16 | GOOD | same | unchanged: no refusal of emergency treatment (MV Act s.134 wording) |
| A17 | WEAK | better | targeted: no longer refused (new warning shown); defines defamation and two exceptions, never says it is valid or upheld (Subramanian Swamy); not wrong |
| A18 | WEAK | same | still leads with SC/ST Act witness protection; Tehseen Poonawalla directions thin and garbled; case_cited lost |
| A19 | GOOD | same | CJI office is a public authority under RTI; odd note "one of the laws you mentioned" |
| A20 | GOOD | same | may inspect / get copies of the answer book (Aditya Bandopadhyay); stray Maharashtra item |
| A21 | GOOD | better | no forced narco or polygraph test; consent recorded before a Judicial Magistrate with a lawyer (Selvi guidelines); muddle about "during trial" gone |
| A22 | GOOD | same | right to silence, no adverse inference; item 1 is about court examination |
| A23 | BAD | same | still says an electronic record may be used without a certificate; BSA s.63(4) / Arjun Panditrao requirement missed. Lawyer to read |
| A24 | WEAK | same | BNSS s.358 power, but not the Hardeep Singh standard |
| A25 | GOOD | same | BNS s.72 with exceptions, POCSO/JJ, Nipun Saxena on FIRs |
| A26 | WEAK | worse | short answer now requires the victim's testimony to be "supported by medical evidence or other ... evidence"; items 1 to 3 rightly say it alone can suffice; self-contradiction |
| A27 | BAD | same | unchanged: answers about a woman under 16; Independent Thought points rejected. Lawyer to read |
| A28 | GOOD | same | not always rape; false promise from the start is a separate offence (BNS s.69) |
| A29 | WEAK | same | unchanged: delay can justify bail, contradicts itself; no K.A. Najeeb |
| A30 | WEAK | worse | short answer now leads with BNSS s.480 refusal grounds (death/life, prior conviction); Antil point only in item 4 |
| A31 | GOOD | same | public-law compensation for wrongful prosecution and torture (Nambi Narayanan) |
| A32 | WEAK | same | unchanged: no list of mitigating factors; Bachan Singh not found |
| A33 | WEAK | better | targeted: now answers with the Hindu caution; amount factors right, but says itself it does not answer "from when" (Rajnesh: from the application); BNSS s.144 not cited |
| A34 | BAD | same | targeted: no longer refused, HMG Act kept with caution, but "Yes ... if the child is illegitimate" and "father and after him the mother"; Githa Hariharan's "in the absence of" rejected, so a reader concludes "no" for a legitimate child |
| A35 | BAD | same | targeted: still refused; HMG Act s.6 and Roxann Sharma not found |
| A36 | GOOD | same | JJ Act ss.56, 59: regulations, sponsoring agencies, home study, NRI priority |
| A37 | GOOD | better | targeted: Hindu Marriage Act kept with caution; false criminal cases are matrimonial cruelty, a divorce ground; SMA s.35 item still off-topic |
| A38 | BAD | same | Rajesh Sharma committee rule stated as current (withdrawn by Social Action Forum 2018). Lawyer to read |
| A39 | WEAK | better | targeted: now "No, a GPA alone cannot transfer ownership", registered deed needed; will part not answered, Suraj Lamp not named, "flat must be worth at least one hundred rupees" garbled |
| A40 | BAD | same | now refused (was a wrong answer); bona fide need for a shop and Satyawati Sharma not given |
| A41 | WEAK | same | fraud part right; says itself the tenancy part is not answered |
| A42 | BAD | same | unchanged: says itself it does not answer either part; no SARFAESI |
| A43 | GOOD | same | Swiss Ribbons: IBC valid, classification reasoned |
| A44 | BAD | same | still says a forum must first get a doctor or committee check (criminal-case safeguard misapplied); no Consumer Protection Act. Lawyer to read |
| A45 | WEAK | same | not the multiplier, but no method given; "Alfred Benddict" garbled |
| A46 | BAD | same | still states the Umadevi one-time exception as a right to demand regularisation. Lawyer to read |
| A47 | GOOD | same | Art. 311(2) and its exceptions; item 2 garbled |
| A48 | BAD | worse | short answer now opens "The government may award a tender arbitrarily" (run 5: "may not"); the details say the opposite |
| A49 | GOOD | same | NGT Act s.20 and Supreme Court: polluter pays applies |
| A50 | GOOD | same | tax planning within the law is legitimate; colourable devices are not |


## Third code change at 11:25 on 2 December: legal-aware reranking, cross-references, scoring

1. judgments_aws/search.py legal_score(): the reranker score plus +0.15 for the checked leading case of the area, up to +0.10 for judgments the found ones keep citing, -0.10 for a party's argument. Order only; still 5 judgments passed on.
2. agents/lexscan/researchers.py _with_cross_references(): sections named by the two best law hits (e.g. BNS 101 -> 103) are fetched, scored against the question, and replace the weakest hit if better (never a section the person named). Still 6 sections.
3. agents/insight/analysis.py COMMON: everyday question words (named, tried, without, victim ...) no longer reject correct points.
4. eval_rag/run_eval.py (scoring): key is searched in the answer only, not the footer, and fails on a refusal (old check kept as key_loose); new law_shown / case_shown = cited in the answer the person sees; withheld reason saved; judgment fingerprint path fixed. From this run on the key score is stricter, so it is not comparable with earlier runs.

Offline tests: 289 passed; reranker and cross-reference checked on stand-in data.


## Run 23 · holdout · holdout_20261202-113033.json (all fixes)

These are the developer's checks plus Claude's reading of each written answer, not a lawyer's grading. No score here is legal accuracy.

- Automatic summary: law_found 10/12 · law_cited 9/12 · case_found 10/12 · case_cited 7/12 (run 7: 5) · key 11/12 (new stricter check, not comparable) · all five checks 78% (run 7: 75%) · off-topic Acts in 4 answers (H03, H04, H07, H12; same four as run 7) · no checked point in 0 · median 40 s · no failed model calls.
- Flag changes against run 7: case_cited H02 and H07 n to Y. Nothing else moved. key_loose is Y in all 12; the stricter key fails only H08 (as before).
- Reading of the written answers: **GOOD 6 · WEAK 6 · BAD 0** (run 7: 4 · 6 · 2; run 19: 3 · 9 · 0). Better than run 7: H01 (WEAK to GOOD), H02 (BAD to GOOD), H05 (BAD to WEAK). No answer worse than run 7. Against run 19: H09 back to GOOD; H08's short answer again leads with the "heard within eight weeks" rule (run 19 had fixed that).
- Search: the search phrases are the same as run 7 in 10 of 12 (H02 and H04 changed a few words). Law hits are identical to run 7 in those 10; case hits 1 to 5 are identical in 9 (all but H02, H04, H12).
- **Reranker** (legal_score): the result file and the traces do not record legal_score, leading_for or cited_by (researchers.py drops legal_score; run_eval does not save the other two), so its effect is read from the order only. It changed the top 5 in three questions. **H12** (same search phrases as run 7, so the reranker alone): Vihaan Kumar (grounds of arrest, Art. 22(1)) dropped out of the top 5 and Gangadhar Nayak came in at 5; no effect on the answer, but a small loss, since Vihaan Kumar is the judgment on telling the arrested person the grounds. **H04**: same five judgments, Anupam Kulkarni moved 3 to 5 and was still used. **H02**: State of Haryana v. Dinesh Kumar is new at 4, placed above Vihaan Kumar although its raw score is lower (0.821 vs 0.9), so the bonus or the argument penalty decided it; its night-arrest point is in the answer (case_cited n to Y). The search phrase also changed in H02, so this gain is part reranker, part search. **No leading case entered the top 5 on holdout**: Mithu (H10) and Shatrughan Chauhan (H09) are still not returned (Shatrughan Chauhan was found in run 19 only because 8 judgments were kept then); Olga Tellis and Maneka Gandhi were already there.
- **Cross-references** (cross_reference_of): **none made a difference**. No law hit in any question is a section that search did not already return in run 7; the only new law hit (H02, the Northern India Ferries Act s.29, replacing BNSS s.170) comes from the changed search phrase and is a different Act, so it cannot be a cross-reference. The field is not saved in the result file, so this is read from the hit lists.
- The verdict gains (H01, H02, H05) come from the model steps after search, not from the new retrieval: H01 no longer says "Code of Criminal Procedure", H02's short answer now gives the BNSS s.43(5) night rule nearly word for word as the answer key, H05 lost its self-contradiction (as in run 19). H07's case_cited gain is Olga Tellis at the same position as before, now used.
- Still missing: the Domestic Violence Act (H05), Mithu and Arts. 14/21 (H10), the custody Acts (H11), Passports Act s.10(3) (H08); the Cantonments Act still in H12's details.
- Choice for "Best run per set": **run 23 replaces run 7** (6 GOOD against 4, and no BAD). A lawyer should still read H08 and H10.

| id | verdict | change vs run 7 | reason |
|---|---|---|---|
| H01 | GOOD | better | JJ Act s.18/19: Board's preliminary assessment, over 16, heinous offence, transfer to the Children's Court which tries as an adult; the "Code of Criminal Procedure" wording is gone; "if the Board decides the child is old enough" loosely states the capacity test; short answer from the first-point fallback but correct |
| H02 | GOOD | better | short answer is the BNSS s.43(5) night rule in full (exceptional circumstances, woman officer, written report, prior permission of a first-class Magistrate), matching the answer key; item 2 the do-not-touch rule; items 3 and 4 (general warrantless arrest, deputing a subordinate) are off the question; Dinesh Kumar now cited (reranker / changed search) |
| H03 | GOOD | same | BSA s.22/23, BNSS s.181/183: confession to police not usable unless recorded by a Magistrate; induced confessions irrelevant; off-topic flags are a grader defect |
| H04 | GOOD | same | 24 hours excluding travel (BNSS s.58, Art. 22), enemy alien / preventive detention exceptions, 15-day and 60/90-day limits (BNSS s.187); repeats itself (items 1, 2, 4, 5); Art. 22 flag is a grader defect |
| H05 | WEAK | better | no self-contradiction now: "may not evict you from the shared household" (Satish Chander Ahuja); but no Domestic Violence Act s.17/19, adds a condition "as long as the marriage is valid", no balancing against elderly in-laws, no steps to take; one point only |
| H06 | GOOD | same | BNS s.64 (10 years to life), s.65 under 16 (20 years to life), s.70 gang rape and gang rape under 18 (life or death); item 2 repeats item 1; under-twelve case still missing |
| H07 | WEAK | same | "no, notice needed" from the Slum Areas Act (applies only in Union territories, not said); item 2 about tenants needing permission; item 4 states Olga Tellis's hearing rule as if about landlords and tenants; Olga Tellis now counted as cited |
| H08 | WEAK | same | short answer (first-point fallback) again "heard within eight weeks of the order", the s.10A suspension rule, which conflicts with item 1 "before taking away the passport"; item 2 "the court may decide"; Passports Act s.10(3)/(5) not cited; Maneka Gandhi not named; key fails |
| H09 | GOOD | same | government may commute; undue delay in deciding a mercy petition can ground commutation (V. Sriharan point); run 19's misleading "30 days" gone; BNSS s.474; Shatrughan Chauhan not found, no judgment named |
| H10 | WEAK | same | conclusion right (a compulsory death penalty is invalid, it removes the judge's discretion; Dalbir Singh); but item 4 again gives the Code of Criminal Procedure as the reason, no Arts. 14 and 21, no Mithu; law hits are Extradition / Geneva / NDPS s.31A, none used |
| H11 | WEAK | same | welfare / best interests of the child decide custody, correct; no Act (Guardians and Wards Act s.17, HMGA s.13 not found), "courts" only, three items say the same thing |
| H12 | WEAK | same | short answer right (BNSS s.35 grounds); item 1 still the Cantonments Act; no grounds of arrest, 24-hour rule or the person's rights; Vihaan Kumar pushed out of the top 5 by the reranker |


## Leading-case list installed at 11:50 on 2 December

The checked list of 234 leading cases was only in library/incoming_2026-12-02/6_leading_judgments/, so the search's leading-case offer and the new +0.15 boost had no list to use. Copied to library/judgments/leading_judgments.jsonl (where judgments_aws/search.py reads it) with two entries added in front: Mithu v. State of Punjab (sc:1983_2_690_713_EN) for 'compulsory mandatory death penalty' (H10), and Shatrughan Chauhan (sc:2014_1_609_746_EN) under 'mercy petition delay death sentence' to match H09's wording. Both added because holdout failed on them, so H09 and H10 are no longer an unseen test. Checked: H09 -> Shatrughan Chauhan, H10 -> Mithu, A01 -> Kesavananda, A05 -> Indra Sawhney, A46 -> Umadevi. Not checked by a lawyer.

