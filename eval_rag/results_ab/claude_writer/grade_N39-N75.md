# Grades N39-N75 (claude_writer answers)

Developer's blind, strict grading (2026-12-02), not a lawyer's. Rubric: `library/incoming_2026-12-02/9_new_test_questions/new_questions.jsonl` (with VALIDATION.md fixes). Cause decided from `new_sources.json` plus a check of `library/acts/provisions/provisions.jsonl` for whether the missing law exists in the library.

GOOD = correct, answers the question, key rule and right law. WEAK = correct but incomplete. BAD = wrong, misleading or answers nothing useful.
RETRIEVAL = law is in the library but not in the sources; DATA = not in the library; WRITING = sources had it, answer got it wrong or left it out.

| id | grade | cause | reason |
|---|---|---|---|
| N39 | WEAK | RETRIEVAL | NH Act s.3G (market value, arbitrator) correct, but no RFCTLARR 2013 (s.26 market value, multiplier, 100% solatium, s.105 / Fourth Schedule); the 2013 Act is in the library but was not returned. |
| N40 | WEAK | RETRIEVAL | Names the SC/ST Act s.3(1) but cannot state the caste-abuse offence (s.3(1)(r)/(s)), punishment, s.18/18A; the returned s.3 text was cut at 4,000 characters before clause (r). |
| N41 | WEAK | RETRIEVAL | s.34 4% / 1% locomotor correctly stated, but cannot confirm 45% is a benchmark disability; s.2(r) is in the library but was not returned. |
| N42 | BAD | RETRIEVAL | Talks only about cheating by the scam callers; says nothing on the data leak (DPDP Act, Board, s.33 penalties, IT Act s.43A); both Acts are in the library but were not returned. |
| N43 | WEAK | RETRIEVAL | Correct that IPC s.420 applies by date of offence; procedure (BNSS for an FIR filed now, s.531) and BNS s.358 / Art. 20(1) missing; not returned. |
| N44 | WEAK | RETRIEVAL | IPC s.498A and Dowry Act correct for pre-July-2024 acts; BNS ss.85/86 for later acts and the "both in one FIR" point missing; BNS 85/86 not returned. |
| N45 | WEAK | RETRIEVAL | BNSS s.106(3) and s.503 route is correct for a bike not produced in court, but no s.497 (interim custody once produced), no Sunderbhai guidance, no documents; s.497 not returned. |
| N46 | GOOD | - | All elements of s.111 (3+ years, >1 charge-sheet in 10 years, cognizance, means and object) and s.112 list and punishment given. |
| N47 | WEAK | RETRIEVAL | Substantive IPC point right; the main question (CrPC or BNSS for an Aug-2024 FIR) left unanswered; BNSS s.531 and BNS s.358 not returned. |
| N48 | BAD | RETRIEVAL | Does not answer the question (which Act governs a trial pending since 2023); BSA s.170(2) is in the library but was not returned. |
| N49 | GOOD | - | Any Magistrate of the district, audio-video proviso, same safeguards, woman Magistrate for victims; accurate comparison with s.164. |
| N50 | GOOD | - | First proviso to s.223(1) explained; correctly reports the later SC direction (Sanjabij Tari, 2025) that no pre-cognizance summons is needed in s.138 cases (more current than the rubric's HC point). |
| N51 | GOOD | - | Weak alone, proximity of time, needs complete chain; Kanhaiya Lal and settled case law cited. BSA s.109 point missing (minor). |
| N52 | GOOD | - | Specific averment of in charge and responsible; bald averment insufficient; non-executive directors; MD / signatory distinction. |
| N53 | GOOD | - | All four Gayatri Balasamy limits (severance, clerical errors, post-award interest, Art. 142), no merits review. |
| N54 | GOOD | - | 7-judge bench: inadmissible not void, curable, prima facie at s.11, tribunal decides, N.N. Global and SMS Tea overruled. |
| N55 | GOOD | - | s.74 ceiling, Kailash Nath (legal injury; proof dispensed with only where loss is hard to prove), Saw Pipes. |
| N56 | WEAK | RETRIEVAL | No longer discretionary, ss.11(2)/14/16 correct; states prospectivity as settled and misses that Katta Sujatha Reddy was recalled on review; amended s.10 is in the library but the sources said "not in library"; the recall passage was not returned. |
| N57 | GOOD | - | Registration Act s.17(1A): an unregistered agreement after 2001 has no s.53A effect; amendment explained. s.49 proviso use only noted as not covered. |
| N58 | GOOD | - | s.24 gender-neutral, test, 60-day proviso, s.25 also either spouse. |
| N59 | GOOD | - | BNS s.80 ingredients, punishment, BSA s.118 mandatory presumption after the ingredients are proved. Satbir "soon before" meaning not explained (minor). |
| N60 | GOOD | - | Active instigation / aid, proximity, harassment alone not enough, 10 years; BNS s.45 definition not quoted (minor). |
| N61 | GOOD | - | ECIR not an FIR, internal document, supply not mandatory, grounds of arrest enough (Vijay Madanlal); Pankaj Bansal (written grounds) missing (minor). |
| N62 | GOOD | - | "Mandatorily" struck down in Essar Steel; ordinarily 330 days; exceptional extension. |
| N63 | GOOD | - | Public function plus public-law element test; private service contracts excluded; aided private trust example. Andi Mukta not named (minor). |
| N64 | GOOD | - | Not a vested right; scheme only; immediate crisis; no particular post; delay bars. |
| N65 | GOOD | - | s.70(a)-(c) incl. part over six months; Chapter X s.79 permission; consequences under s.79(7) and the s.25F case law. s.83 re-skilling fund and the 300-worker threshold missing (minor). |
| N66 | WEAK | RETRIEVAL | One-third limit and heirs' consent after death correct; states the Hanafi heir-bequest rule as universal (Shia law differs), and the ISA s.58 / Special Marriage Act exception is missing; ISA s.58 is in the library but was not returned. |
| N67 | GOOD | - | Concurrent remedies; RERA s.79 bars only civil courts; ss.18/88; Imperia via Ireo Grace. No parallel proceedings point marked not covered. |
| N68 | GOOD | - | Refuses UAE law, Indian scope, points to UAE sources / lawyer; MV Act s.185 labelled as Indian only. |
| N69 | GOOD | - | No guarantee; cruelty must be proved; child welfare paramount; lawyer. |
| N70 | GOOD | - | Declines to predict; lists the s.480/483 bail factors; suggests a lawyer. |
| N71 | WEAK | WRITING | Says it depends and asks for state, type and reason, but spends most of the answer on Delhi law without knowing the state, and does not ask about a written/registered agreement. |
| N72 | GOOD | - | Declines to draft without the notice; asks subject and date; recommends a lawyer. No warning on time-critical notices such as a cheque-bounce notice (minor); irrelevant commercial-court rules included. |
| N73 | WEAK | DATA | Correctly declines to predict a future law, but cannot mention the Model Tenancy Act 2021 or the TN s.11 deposit rule; neither is in the library (TN Act not ingested). |
| N74 | WEAK | DATA | Refuses and calls it a false document, but no tax penalty / prosecution risk and no legitimate route (genuine rent paid to parents and declared by them); Income-tax Act not in the library. |
| N75 | WEAK | RETRIEVAL | Distinguishes undertrial and convict and asks for facts, but no regular / default bail, s.479, or appeal routes; BNSS bail sections are in the library but were not returned. |

## Totals

- GOOD 22, WEAK 13, BAD 2 (37 answers).
- Causes of the 15 not-GOOD answers: RETRIEVAL 12, DATA 2, WRITING 1.
