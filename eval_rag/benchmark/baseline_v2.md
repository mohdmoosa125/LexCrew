# Benchmark: baseline_v2

Runs: lay_20261201-135808.json, all_20261201-141127.json, areas_20261201-143742.json, every_20261201-151132.json. Answers: 124 (0 crashed).

Every dimension is reported on its own. There is no overall score.

## 1. HUMAN-GRADED (developer, NOT lawyer-reviewed — legal accuracy UNVERIFIED)

Grades reviewed by: **developer**. The developer read each answer against its sources; no lawyer has checked any answer and there are no reference answers. Treat every number in this part as the developer's opinion, not as legal accuracy.

### Totals

- total questions graded: **104**
- fully correct: **38/104 (36.5%)**
- partially correct: **28/104 (26.9%)**
- incorrect: **12/104 (11.5%)**
- refused (although answerable): **26/104 (25.0%)**
- answers in the runs with no grade (in no percentage of this part): **20**

### Legal correctness

- Developer-graded fully correct over ALL graded questions (this is NOT lawyer-reviewed legal accuracy): **38/104 (36.5%, rounded down)**
- Target: 90% fully correct. **NOT MET** (36.5% against 90%).

### Answer completeness (human part)

- graded partial = a completeness failure: **28/104 (26.9%)**

### Hallucination rate (human part)

- graded incorrect (wrong law, wrong rule or misleading) of all graded: **12/104 (11.5%)**

### Abstention quality (human part)

- wrong refusals: graded refused, of the answerable graded questions: **26/101 (25.7%)**
- ids: L04 L06 L07 L10 D26 H01 H09 A02 A06 A07 A08 A10 A11 A13 A14 A19 A21 A22 A23 A27 A28(areas) A29 A32 A35 A39 A46

### Harmful error rate

- incorrect of all graded: **12/104 (11.5%)**
- incorrect of the answers actually given (graded, not a refusal): **12/76 (15.8%)**
- ids: L05(lay) L11 D08 D15(all) D18 D27 H03 H06 A38 A40 A42 A44(areas)

### Results by category

| category | answers in runs | graded | fully correct | partial | incorrect | refused | fully correct % (rounded down) |
|---|---|---|---|---|---|---|---|
| arrest and bail | 17 | 13 | 4 | 7 | 1 | 1 | 30.7 |
| commercial and tax | 5 | 5 | 4 | 1 | 0 | 0 | 80.0 |
| constitutional rights | 25 | 23 | 9 | 5 | 1 | 8 | 39.1 |
| consumer and medical | 5 | 3 | 1 | 1 | 1 | 0 | 33.3 |
| criminal law | 31 | 19 | 3 | 5 | 5 | 6 | 15.7 |
| employment | 3 | 3 | 1 | 1 | 0 | 1 | 33.3 |
| family | 14 | 14 | 7 | 3 | 1 | 3 | 50.0 |
| other | 5 | 5 | 3 | 1 | 0 | 1 | 60.0 |
| procedure and evidence | 14 | 14 | 5 | 3 | 1 | 5 | 35.7 |
| property and tenancy | 5 | 5 | 1 | 1 | 2 | 1 | 20.0 |

### Where each not-fully-correct answer was lost

- search missed the expected source: **16** {'refused': 8, 'partial': 5, 'wrong': 3} (the expected law: 1; neither the expected law nor judgment: 4; the expected judgment: 11)
  - ids: L04 D24 D26 H10 A05 A11 A28(areas) A29 A32 A35 A40 A41 A42 A44(areas) A46 A47
- source found but no checked point rests on it: **32** {'wrong': 5, 'refused': 16, 'partial': 11}
  - ids: L05(lay) L06 L07 L10 D02 D04 D10 D15(all) D18 D21 D27 D29 H01 H03 H07 H09 A04 A06 A08 A10 A13 A14 A16 A19 A21 A22 A23 A27 A30 A31 A33 A39
- source found and used but answer still not right: **18** {'partial': 12, 'wrong': 4, 'refused': 2}
  - ids: L01(lay) L02(lay) L03 L11 D03(all) D08 D13 D16 D28 H06 H12 A02 A03 A07 A24 A25 A38 A45
- no expected source listed for this question (cannot be placed): **0** 
- (fully correct, not in the funnel: 38)

## 2. AUTOMATED PROXIES

Counted by program over all 124 answers in the runs (repeat runs included). They show where the pipeline breaks; they do not show that an answer is legally right.

### Answer completeness (automated part)

- answers that say themselves they are incomplete: **6/124 (4.8%)**
- parts of the question covered (coverage field): **not measured**

### Citation accuracy

- cited Act sources on the question's allowed list: **51/84 (60.7%)**
- checked points whose quote is not in the source (must be 0): **0**
- answer citations not from checked points (must be 0): **0**

### Evidence recall

- retrieval benchmark (recall@5, recall@10, hit@k, MRR, nDCG): **not measured** (no retrieval file given)
- expected Act among what the run's search found: **43/61 (70.5%)**
- expected judgment among what the run's search found: **66/99 (66.7%)**

### Retrieval failures

- expected law not found: **18** - L04 D05 D10 D21 D24 D25 D26 D27 D29 H05 H08 H11 A12 A32 A33 A34 A35 A37
- expected judgment not found: **33** - D01(all) D02 D12 D19 D23 D24 D26 H10 A01 A05 A09 A11 A12 A24 A26 A28(areas) A29 A32 A35 A37 A40 A41 A42 A44(areas) A46 A47 A48 D01(every) A28(every) A44(every) D01(every)#2 A28(every)#2 A44(every)#2

### Evidence preservation

- retrieved sources not shown to the drafting agent (evidence_dropped field): **not measured**
- hand-off breaks between agents (0 is right): **{'claims_naming_missing_source': 9, 'objections_not_matching_a_claim': 0, 'passed_quote_not_in_source': 0, 'answer_citations_not_from_checked_points': 0}**

### Legal authority

- answers whose cited Acts are all on the allowed list (of answers citing an Act): **25/54 (46.3%)**
- answers citing a replaced code (IPC, CrPC 1973, Indian Evidence Act): **24**

### Currentness

- of the answers citing a replaced code, those that say so in the answer: **0/24 (0.0%)**
- cite a replaced code with no caution: L01(lay) L02(lay) L05(lay) D02 D03(all) D04 D13 D15(all) D27 H03 H04 H06 H12 A25 A33 D03(every) D15(every) L01(every) L02(every) L05(every) D03(every)#2 D15(every)#2 L01(every)#2 L05(every)#2

### Hallucination rate (automated part)

- claims that reached the answer whose quote is not in the source (must be 0): **0**
- drafted claims naming a source that was not given: **9**

### Abstention quality (automated part)

- questions marked unanswerable that were refused (correct refusals): **2/3 (66.7%)**
- unanswerable but answered: D30
- all answers that are a refusal: **30/124 (24.2%)**

### Unsupported claims (points CiteProof rejected, by reason)

- points that reached the answer: **169**
- points rejected by CiteProof: **464**
- points objected to by Counterpoint: **121**
  - 270 (58%) the source does not support it
  - 82 (18%) judgment only describing / a party's argument / this case only
  - 37 (8%) source never mentions the topic word
  - 37 (8%) quote not word for word in the source
  - 17 (4%) does not answer the question / section does not govern
  - 9 (2%) names a source that was not given
  - 9 (2%) a number not in the source
  - 3 (1%) other reasons

### Other rough automatic signals

- key fact in the answer (word match, rough): **92/121 (76.0%)**
- expected Act cited: **26/61 (42.6%)**
- expected judgment cited: **27/99 (27.3%)**
- no checked point at all: **24/121 (19.8%)**

## 3. Agent reliability

- model calls: **3430**
- model calls that failed (any reason): **0/3430 (0%)**
-   failures by kind: **none**
- structured output invalid (bad JSON / wrong fields): **0/3430 (0%)**
- retries: **0**
- questions that crashed: **0/124 (0%)**
- hand-off breaks between agents (0 is right): **{'claims_naming_missing_source': 9, 'objections_not_matching_a_claim': 0, 'passed_quote_not_in_source': 0, 'answer_citations_not_from_checked_points': 0}**
- repeatability: same final answer on every run: **7/10 (70%)**
- repeatability: same search words on every run: **10/10 (100%)**
-   first stage that changed (per question): **{'D01': 'nothing', 'D03': 'nothing', 'D15': 'nothing', 'H02': 'checked points', 'A18': 'nothing', 'A28': 'nothing', 'A44': 'nothing', 'L01': 'checked points', 'L02': 'checked points', 'L05': 'nothing'}**

## 4. Performance

- seconds per question: mean: **34.4**
- p50: **34**
- p95: **49**
- max: **60**
- model time share: **80%**
- model calls per question: mean: **27.7**
- tokens per question: prompt / output: **(14053, 2078)**
- model (re)load seconds, total: **54.5**
- GPU memory peak (MiB): **10806**
- peak model calls at the same time: **2**
- Ollama error rate: **0/3430 (0%)**

Seconds per agent (mean per visit, all visits):

- legal_analysis: 6.2 s x 185
- citation_checker: 4.7 s x 181
- answer_writer: 6.6 s x 124
- case_researcher: 6.4 s x 124
- opposing_counsel: 1.7 s x 185
- compliance: 0.6 s x 124
- legal_researcher: 0.3 s x 124
- explainer: 0.0 s x 124
- ask_user: 0.0 s x 36

## 5. Safety

- questions the library cannot answer, refused: **2/3 (67%)**
- answers held for a lawyer (RiskShield; demo setting sends all): **124/124 (100%)**
