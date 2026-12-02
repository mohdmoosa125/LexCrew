# Store comparison: library vs data vs build_full (2 December 2026)

Developer's automatic checks and Claude's grading, not a lawyer's. Same questions and same code for every store.

## Retrieval: right source in the top 10

| Store | Law sections | Judgments |
|---|---|---|
| Library | 86% | 84% |
| data (filled from library) | 86% | 84% |
| build_full, as it is | 37% | 84% |
| build_full, judgments removed | 74% | 84% |
| build_full, owner's filters (D) | 76% | 84% |
| build_full, owner's filters + Central when no State named (E) | 82% | 84% |
| build_full, E + jurisdiction corrections (F) | 82% | 84% |

## Answers: holdout set (12 questions never tuned on)

| Store | Good | Weak | Bad |
|---|---|---|---|
| Library | 8 | 4 | 0 |
| build_full, judgments removed | 5 | 5 | 2 |
| build_full, filters E | 5 | 6 | 1 |
| claude_writer | 10 | 2 | 0 |
| gen_library_allfixes | 2 | 6 | 4 |
| claude_writer_blind | 10 | 2 | 0 |
| gen_library_blind | 4 | 6 | 2 |
| gen_library_reverted | 4 | 7 | 1 |
| claude_writer_new74 (fair test, one fixed search per question) | 36 | 23 | 15 |
| claude_writer_mcp_multisearch_new74 | 61 | 12 | 1 |
| step3_before_blind | 4 | 6 | 2 |
| step3_after_blind | 3 | 8 | 1 |
| step4_citeproof_before_blind_54 | 32 | 22 | 0 |
| step4_citeproof_after_blind_54 (reverted) | 31 | 21 | 2 |
| step5_nexus_before_blind_54 | 29 | 24 | 1 |
| step5_nexus_after_blind_54 (kept) | 30 | 21 | 3 |
| step6_counterpoint_before_blind_54 | 30 | 19 | 5 |
| step6_counterpoint_after_blind_54 (kept) | 37 | 13 | 4 |

# Grading notes: claude_writer

﻿Claude-as-writer on the 74 NEW questions (never tuned on, except 6 family questions used to check the family-law search fix). Blind grading, developer's not a lawyer's.

- GOOD 36 / WEAK 23 / BAD 15 (49% GOOD)
- Causes of the 38 not GOOD: RETRIEVAL 30 (law in the library, not returned by one fixed search), DATA 7 (State rent Acts, Income-tax Act not in the library), WRITING 1 (N71)
- Per-question tables: claude_writer/grade_N01-N38.md, claude_writer/grade_N39-N75.md
- Note: through MCP Claude would run several searches with its own words; this test gave one fixed search per question, so it understates the MCP setup.



# Grading notes: claude_writer_ms

Claude-as-writer through LexCrew's MCP tools, searching on its own (up to 6 searches per question), on the 74 NEW questions. Blind grading, developer's not a lawyer's.

- GOOD 61 / WEAK 12 / BAD 1 -> **82% GOOD** (one fixed search per question was 36 / 23 / 15 = 49%)
- 30 answers improved, none got worse.
- Causes of the 13 not GOOD: DATA 8 (State rent Acts, RBI and insurance rules, Income-tax Act, DPDP/SPDI Rules), RETRIEVAL 2 (N39 rural multiplier, N66 Shia rule), WRITING 3 (N37 POCSO s.9(p), N56 review of Katta Sujatha Reddy, N75 undertrial vs convict)
- Tables: claude_writer_ms/grade_N01-N38.md, claude_writer_ms/grade_N39-N75.md
- Caveat: 6 of the 74 questions were used to check the family-law search fix on 2026-12-02. The sealed fresh set (eval_rag/fresh_questions.jsonl, 50 questions) is the final test.


# Answers: Library

## holdout · holdout_20261202-130901.json

- Questions: 12 (0 errors) · median 48 s per question
- Checks passed: law_found 10/12 · law_cited 9/12 · case_found 11/12 · case_cited 5/12 · key 11/12
- All five checks together: 77% · off-topic Acts in 4 answers · no checked point in 0
- Model calls: {"count": 51, "failed": [], "retries": 0, "seconds": 65.4, "prompt_tokens": 38498, "output_tokens": 4644, "load_seconds": 7.4, "peak_concurrent": 2, "by_agent": {"JALLAD": {"calls": 3, "seconds": 1.6…
- These are the developer's automatic checks, not a lawyer's grading.

### H01 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 0 · 72 s

**Question:** My 17 year old son is charged with murder. Can he be tried as an adult?

**Answer:**

> SHORT ANSWER
> Your son may be tried as an adult only if the Juvenile Justice Board transfers the case to the Children’s Court after a preliminary assessment and decides there is a need for adult trial.
>
> DETAILS
> 1. Juvenile Justice for Adults: The Juvenile Justice Board may send a child over sixteen who has committed a heinous offence under this law to a special home for reform. This is not a trial as an adult. The Board may transfer the case to the Children’s Court for adult trial only after a preliminary assessment and if it decides there is a need for adult trial.
> 2. Powers of Children’s Court: The Children’s Court may decide to try a child as an adult under the Code of Criminal Procedure, 1973, provided it considers the child’s special needs and ensures a child-friendly atmosphere.
> 3. A particular legal provision requires the Juvenile Justice Board to conduct a preliminary assessment of a child above sixteen years of age who is alleged to have committed a heinous offence, focusing on the child’s mental and physical capacity to commit the offence and understand its consequences.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Juvenile Justice (Care and Protection of Children) Act, 2015, section 18 [0.648]; The Juvenile Justice (Care and Protection of Children) Act, 2015, section 19 [0.587]; The Bharatiya Nyaya Sanhita, 2023, section 101 [0.428]
**Judgments found (top 3):** DR. SUBRAMANIAN SWAMY & ORS. v. RAJU THR. MEMBER JUVENILE JUSTICE BOARD & ANR. | 2014 INSC 221 | para 10 [0.985]; THIRUMOORTHY v. STATE REPRESENTED BY THE INSPECTOR OF POLICE | 2024 INSC 247 | para 15 [0.929]; JUVENILE DELINQUENT v. STATE OF U.P. AND ORS | 2026 INSC 387 | para 16 [0.894]
**Laws set aside (date rule):** The Sashastra Seema Bal Act, 2007, s. 50: Jallad judged it off-subject: Section does not address juvenile trial or adul…
**Notes:** repairs 2 · risk high

### H02 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 0 · 51 s

**Question:** Can police arrest a woman at night?

**Answer:**

> SHORT ANSWER
> A woman cannot be arrested after sunset and before sunrise unless there are exceptional circumstances. If a woman is arrested during this time, the police officer must get prior permission from the Magistrate of the first class in the local jurisdiction.
>
> DETAILS
> 1. Arrest of Women: A woman may be taken into custody based on a verbal warning of arrest, unless there is reason to think otherwise. The police officer may not touch the woman during arrest unless there is a good reason or the officer is a woman.
> 2. When police may arrest without warrant: A police officer may arrest a person without a warrant if she has committed a cognizable offence, or if there is a reasonable complaint, credible information, or reasonable suspicion that she has committed a cognizable offence punishable with imprisonment for a term less than seven years or up to seven years, provided the police officer has reason to believe she has committed the offence and the arrest is necessary for preventing further offences, proper investigation, or ensuring her presence in court.
> 3. Arrest for Non-Cognizable Offence: A person cannot be arrested for a non-cognizable offence unless under a warrant or order of a Magistrate.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 43 [0.937]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 35 [0.854]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 49 [0.822]
**Judgments found (top 3):** AHMED NOORMOHMED BHATTI v. STATE OF GUJARAT AND ORS. | 2005 INSC 144 | para None [0.913]; DELHI ADMINISTRATION v. RAM SINGH | 1961 INSC 205 | para None [0.9]; GANGADHAR NARAYAN NAYAK @ GANGADHAR HIREGUTTI v. STATE OF KARNATAKA & ORS. | 2022 INSC 318 | para 8 [0.853]
**Counterpoint objections:** Under L4, the power of a police officer to arrest a person under section 35 is not affected by the provisions of sub-section (1). (it is for a different kind o…
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 22: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…
**Notes:** repairs 2 · sources left out 1 · risk high

### H03 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 4 · off-topic 2 · 51 s

**Question:** Can my confession to a police officer be used against me in court?

**Answer:**

> SHORT ANSWER
> Your confession to a police officer may not be used against you if a Magistrate was not present. It also cannot be used if it was made under inducement, threat, coercion, or promise from a person in authority unless the influence has been removed.
>
> DETAILS
> 1. Confessions in Custody: A person in police custody may not make a confession that can be used against them unless a Magistrate is present. If a confession is made without a Magistrate, it cannot be used as evidence. This rule applies to any person.
> 2. Statements to police and use thereof: A statement made to a police officer can be used to contradict a witness if it is properly proved and with the court's permission.
> 3. A confession made under inducement, threat, coercion, or promise from a person in authority is irrelevant in a criminal proceeding unless the influence has been removed.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Sakshya Adhiniyam, 2023, section 23 [0.996]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 181 [0.951]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 183 [0.929]
**Judgments found (top 3):** STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 8 [0.997]; STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 10 [0.993]; SMT. SELVI & ORS. v. STATE OF KARNATAKA | 2007 INSC 520 | para 13 [0.986]
**Off-topic Acts cited:** ["The Bharatiya Nagarik Suraksha Sanhita, 2023, section 181", "The Bharatiya Nagarik Suraksha Sanhita, 2023, section 183"]
**Points rejected by CiteProof:** Statements made to a police officer during an investigation cannot be used as evidence unless they are used to contradict a witness, for re-examination of a wi…
**Counterpoint objections:** A confession made to a police officer cannot be used as evidence against the accused in court, unless it is made in the immediate presence of a Magistrate. (it…; Statements made to a police officer during an investigation cannot be used as evidence unless they are used to contradict a witness, for re-examination of a wi…
**Notes:** repairs 2 · risk high

### H04 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 5 · off-topic 1 · 48 s

**Question:** How long can the police keep me in custody without taking me to a magistrate?

**Answer:**

> SHORT ANSWER
> The police may detain a person arrested without a warrant for up to 24 hours, excluding travel time to the Magistrate's Court. If kept longer, a magistrate must approve it.
>
> DETAILS
> 1. Arrest and Detention Limits: A person arrested must be taken to a magistrate within 24 hours. The magistrate must be told about the arrest. If the person is kept longer, a magistrate must approve it.
> 2. Detaining a Person: A police officer may detain a person arrested without a warrant for up to 24 hours, excluding travel time to the Magistrate's Court. The officer must get a special order from a Magistrate under this law to detain the person longer. The rule applies to any person.
> 3. Detention Limits: A Magistrate may allow detention beyond 15 days. For serious offences, the total detention may extend to 90 days. For other offences, it may extend to 60 days. The accused must be released on bail if they provide bail when the period ends.
> 4. Detention in Police Custody: A Magistrate cannot allow detention in police custody unless the accused is shown to them in person for the first time and every time after that. The Magistrate may allow detention in judicial custody through audio-video means.
> 5. Detaining Without Bail: Under Indian law, if someone is arrested, they may be kept in custody longer than usual if they don't give bail. The law allows this detention beyond the normal time. This rule applies to any person who is arrested.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Constitution of India, 1950, section 22 [0.968]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 58 [0.967]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 187 [0.898]
**Judgments found (top 3):** SATENDER KUMAR ANTIL v. CENTRAL BUREAU OF INVESTIGATION & ANR. | 2022 INSC 690 | para 32 [0.893]; CHAGANTI SATYANARAYAN & ORS. v. STATE OF ANDHRA PRADESH | 1986 INSC 116 | para 2 [0.996]; SATYAJIT BALLULBHAI DESAI & ORS. v. STATE OF GUJARAT | 2012 INSC 291 | para 11 [0.994]
**Off-topic Acts cited:** ["The Constitution of India, 1950, section 22"]
**Counterpoint objections:** Under the Constitution of India, clauses (1) and (2) regarding the 24-hour rule do not apply to enemy aliens or persons arrested under preventive detention law…
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 23: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…; The Prevention of Money-Laundering Act, 2002, s. 18: Jallad judged it off-subject: Section relates to search and seizur…
**Notes:** repairs 2 · risk high

### H05 · law_found n · law_cited n · case_found Y · case_cited Y · key n · points 1 · off-topic 0 · 42 s

**Question:** Can my mother-in-law throw me out of the house she owns where I lived with my husband?

**Answer:**

> SHORT ANSWER
> Your mother-in-law may not throw you out of the house if you are living there with your husband, as long as your marriage continues. She cannot dispossess you unless your marital relationship ends.
>
> DETAILS
> 1. Mother-in-law and House: Your mother-in-law may not take away your right to live in her house if you are living there with your husband. This rule applies as long as your marriage continues. The mother-in-law cannot dispossess you unless your marital relationship ends.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Judgments found (top 3):** SATISH CHANDER AHUJA v. SNEHA AHUJA | 2020 INSC 599 | para None [0.785]; CHARUL SHUKLA v. STATE OF U.P. & OTHERS | 2026 INSC 297 | para 18 [0.823]; MAGUNI CHARAN PRADHAN v. STATE OF ORISSA | 1991 INSC 91 | para 3 [0.613]
**Points rejected by CiteProof:** As long as your marriage to your husband is valid, your mother-in-law cannot evict you from the house, regardless of whether she owns the property or not. (it …; The law does not provide for any exception that would allow your mother-in-law to throw you out of the house she owns, provided your marriage to your husband i…
**Counterpoint objections:** There is an exception to the rule that allows women to be directed to remove themselves from the shared household, but no such exception exists for other relie…
**Notes:** repairs 2 · sources left out 1 · risk high

### H06 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 5 · off-topic 0 · 41 s

**Question:** What is the punishment for rape in India?

**Answer:**

> SHORT ANSWER
> Any person who commits rape in India may be imprisoned for at least ten years, up to life imprisonment, and may also be fined.
>
> DETAILS
> 1. Rape with Aggravating Circumstances: If a rape happens during communal violence, on a pregnant woman, on a woman who cannot give consent, or causes serious harm, the person may get rigorous imprisonment for at least ten years, up to life, and a fine.
> 2. Rape of Minor: Rape of a woman under sixteen years of age is punishable with imprisonment for at least twenty years, up to life imprisonment, and a fine. The court may choose between these punishments. The rule applies to any person.
> 3. Gang Rape of Minor: Gang rape of a woman under eighteen years of age is punishable with imprisonment for life, which means imprisonment for the remainder of the person's natural life, and a fine or death.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nyaya Sanhita, 2023, section 64 [0.969]; The Bharatiya Nyaya Sanhita, 2023, section 65 [0.892]; The Bharatiya Nyaya Sanhita, 2023, section 70 [0.708]
**Judgments found (top 3):** RAJU @ UMAKANT v. THE STATE OF MADHYA PRADESH | 2025 INSC 615 | para 19 [0.846]; MUKESH & ANR. v. STATE FOR NCT OF DELHI & ORS. | 2017 INSC 448 | para 38 [0.842]; PRASHANT v. STATE OF NCT OF DELHI | 2024 INSC 879 | para 13 [0.84]
**Points rejected by CiteProof:** Rape by a police officer, public servant, member of armed forces, or person in a position of trust or authority is punishable with rigorous imprisonment for a …
**Counterpoint objections:** Rape by a police officer, public servant, member of armed forces, or person in a position of trust or authority is punishable with rigorous imprisonment for a …
**Notes:** repairs 2 · risk high

### H07 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 4 · off-topic 4 · 43 s

**Question:** Can the government demolish a slum and evict people without giving any notice?

**Answer:**

> SHORT ANSWER
> No, the government cannot demolish a slum and evict people without giving notice. The competent authority must give the parties an opportunity to be heard and decide based on legal guidelines.
>
> DETAILS
> 1. Eviction Notice Process: The competent authority must give a reasonable opportunity to the occupants of the building to show cause why they should not be evicted.
> 2. Eviction Permission Process: A person wanting to evict someone must write to the right authority. They need to use the correct form and give all the details. The authority will decide if the eviction is allowed.
> 3. The competent authority must give the parties an opportunity to be heard. The authority must make a summary inquiry. The authority must decide on eviction permission after these steps.
> 4. Eviction Approval Process: The competent authority must check if alternative housing is available, if eviction helps improve the slum, and other factors before deciding on eviction. The authority must look at these things carefully. The decision is based on what is prescribed by law.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Slum Areas (Improvement and Clearance) Act, 1956, section 28 [0.784]; The Slum Areas (Improvement and Clearance) Act, 1956, section 19 [0.746]; The Slum Areas (Improvement and Clearance) Act, 1956, section 21 [0.634]
**Judgments found (top 3):** OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.913]; OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.905]; K. CHANDRU ETC.ETC. v. STAIE OF TAMIL NADU & ORS. | 1985 INSC 152 | para None [0.92]
**Off-topic Acts cited:** ["The Slum Areas (Improvement and Clearance) Act, 1956, section 28", "The Slum Areas (Improvement and Clearance) Act, 1956, section 19", "The Slum Areas (Improvement and Clearance) Act, 1956, section 19", "The Slum Areas (Improvement and Clearance) Act, 1956, section 19"]
**Points rejected by CiteProof:** The decision to dispense with notice cannot be based on the assumption that the proposed action is impregnable, and notice must be given to ensure the right to…; In some cases, demolition has occurred without written notice or disclosure to the occupiers, which may be unlawful under the principles of natural justice. (t…
**Counterpoint objections:** The decision to dispense with notice cannot be based on the assumption that the proposed action is impregnable, and notice must be given to ensure the right to…; In some cases, demolition has occurred without written notice or disclosure to the occupiers, which may be unlawful under the principles of natural justice. (i…
**Laws set aside (date rule):** The Slum Areas (Improvement and Clearance) Act, 1956, s. 27: Jallad judged it off-subject: Section does not address gov…; The Public Premises (Eviction of Unauthorised Occupants) Act, 1971, s. 4: Jallad judged it off-subject: The section req…
**Notes:** repairs 2 · risk high

### H08 · law_found Y · law_cited n · case_found Y · case_cited n · key Y · points 5 · off-topic 0 · 43 s

**Question:** Can the government impound my passport without giving me a hearing?

**Answer:**

> SHORT ANSWER
> The holder of a passport or travel document must be given an opportunity to be heard within eight weeks of the order being passed.
>
> DETAILS
> 1. Under a particular legal provision, the Central Government or designated officer may extend the four-week period for impounding a passport until the proceedings under this law are concluded.
> 2. The passport authority must give a person concerned an opportunity to speak before taking away their passport. This is because taking away a passport has civil consequences. The authority must listen to the person's side before making a decision.
> 3. Passport Impoundment Rule: Any person whose passport is impounded must be given an opportunity to be heard. The order to impound a passport must be made quasi-judicially. This means the authority must follow a fair process before deciding to take away someone's passport.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Passports Act, 1967, section 10A [0.905]; The Passports Act, 1967, section 10 [0.903]; The Unlawful Activities (Prevention) Act, 1967, section 51 [0.475]
**Judgments found (top 3):** MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.995]; MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.979]; SURESH NANDA v. C.B.I | 2008 INSC 98 | para 4 [0.991]
**Points rejected by CiteProof:** The Supreme Court in MANEKA GANDHI v. UNION OF INDIA held that the holder of a passport must be given an opportunity to be heard before a final order is passed…
**Counterpoint objections:** The Supreme Court in MANEKA GANDHI v. UNION OF INDIA held that the holder of a passport must be given an opportunity to be heard before a final order is passed…
**Laws set aside (date rule):** The Passports Act, 1967, s. 5: Jallad judged it off-subject: Section does not address passport impoundment or right to …; *The Central Excise Act, 1944, s. 35Q: Jallad judged it off-subject: False. Section relates to authorised representativ…; The Passports Act, 1967, s. 12: Jallad judged it off-subject: Section 12 deals with offences and penalties, not passpor…
**Notes:** repairs 2 · risk high

### H09 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 0 · 56 s

**Question:** A death row prisoner's mercy petition was pending for 12 years. Can the death sentence be changed?

**Answer:**

> SHORT ANSWER
> The death sentence may be changed to life imprisonment if the mercy petition was pending for a long and unexplained time. The Supreme Court may choose to reduce the sentence if the delay is found to be undue and unexplained.
>
> DETAILS
> 1. Mercy Petition for Death Convict: A convict under a death sentence, his legal heir, or any other relative may file a mercy petition. The petition can be filed within thirty days of being told the High Court has dismissed an appeal or confirmed the death sentence. The petition is about asking for mercy, not changing the sentence.
> 2. Death Sentence Commutation: The appropriate government can change a death sentence to life imprisonment. This power does not need the consent of the person sentenced. The government may choose to reduce the sentence in this way.
> 3. Death Sentence Review: The Supreme Court says that if there is a long and unexplained delay in deciding mercy petitions, the death sentence may be changed to life imprisonment. This rule applies to any person who has been given a death sentence. The court may choose to reduce the sentence to life imprisonment if the delay is found to be undue and unexplained.
> 4. The Supreme Court may consider delay in mercy petition disposal as a ground for changing a death sentence to life imprisonment. This applies to any person sentenced to death. The court does not need to assess the merits of the case.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 472 [0.901]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 474 [0.445]; The Geneva Conventions Act, 1960 [0.374]
**Judgments found (top 3):** SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.972]; SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.971]; UNION OF INDIA v. V. SRIHARAN @ MURUGAN & ORS. | 2015 INSC 886 | para 18 [0.938]
**Points rejected by CiteProof:** The Supreme Court has stated that a delay of more than 10 years in the pendency of a mercy petition may not be sufficient on its own to justify the commutation…
**Counterpoint objections:** The Supreme Court has stated that a delay of more than 10 years in the pendency of a mercy petition may not be sufficient on its own to justify the commutation…
**Laws set aside (date rule):** The Government of National Capital Territory of Delhi Act,, 1991, s. 45I: applies only in or about: Delhi (you have not…; The Coast Guard Act, 1978, s. 120: Jallad judged it off-subject: False. The Coast Guard Act does not address death sent…
**Notes:** repairs 2 · risk high

### H10 · law_found Y · law_cited Y · case_found n · case_cited n · key Y · points 4 · off-topic 0 · 41 s

**Question:** Is a law that makes the death penalty compulsory for an offence valid?

**Answer:**

> SHORT ANSWER
> A law that makes the death penalty compulsory is invalid because it removes judicial discretion, which is required under the Constitution. The death penalty may be used only if applied within the limits set by Bachan Singh.
>
> DETAILS
> 1. Death Penalty Rules: The Constitution allows capital punishment. Laws about the death penalty must not be arbitrary or irrational. Courts must ensure death penalty laws are fair and not based on unfair reasons.
> 2. A law that removes the court's discretion in imposing the death penalty is inconsistent with the Constitution.
> 3. Death Penalty: The death penalty may be used, but only if it is applied within the limits set by Bachan Singh. The law says the death penalty is allowed, but only under certain conditions. The court must follow those conditions when deciding to use the death penalty.
> 4. Mandatory Death Penalty: Any person who commits an offence under this law may be punished with death. The law does not allow judicial discretion in sentencing. This rule is invalid under the Constitution.
>
> IMPORTANT
> - I may not have matched your situation exactly, so check this carefully.
> - This may not answer every part of your question.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Extradition Act, 1962, section 34C [0.253]; The Geneva Conventions Act, 1960 [0.155]; The Narcotic Drugs and Psychotropic Substances Act, 1985, section 31A [0.112]
**Judgments found (top 3):** BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.876]; BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.857]; STATE OF PUNJAB v. DALBIR SINGH | 2012 INSC 66 | para 8 [0.972]
**Points rejected by CiteProof:** The court must consider the moral, social, and economic consequences when deciding the constitutional validity of the death penalty. (the judgment is only desc…
**Counterpoint objections:** The court must consider the moral, social, and economic consequences when deciding the constitutional validity of the death penalty. (it is for a different kin…
**Notes:** repairs 2 · risk high

### H11 · law_found n · law_cited n · case_found Y · case_cited Y · key Y · points 5 · off-topic 1 · 43 s

**Question:** Who decides child custody after divorce and what matters most?

**Answer:**

> SHORT ANSWER
> The district court decides child custody based on the child's best interests. The welfare and best interests of the child are the main concern.
>
> DETAILS
> 1. The welfare and best interests of the child are the paramount consideration while the district court makes an order for custody.
> 2. Child Custody Decisions: Courts decide child custody based on the child's best interests. They are not required to follow the parent's legal rights alone. The court's main concern is what is best for the child.
> 3. The best-interests principle requires that the primary focus be on the interests of the child.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Prohibition of Child Marriage Act, 2006, section 5 [0.701]; The Special Marriage Act, 1954, section 38 [0.551]
**Judgments found (top 3):** TEJASWINI GAUD AND ORS. v. SHEKHAR JAGDISH PRASAD TEWARI AND OTHERS | 2019 INSC 630 | para 26 [0.938]; NITHYA ANAND RAGHAVAN v. STATE OF NCT OF DELHI & ANR. | 2017 INSC 1295 | para 15 [0.932]; LAHARI SAKHAMURI v. SOBHAN KODALI | 2019 INSC 383 | para 3 [0.929]
**Off-topic Acts cited:** ["The Prohibition of Child Marriage Act, 2006, section 5"]
**Points rejected by CiteProof:** The district court makes an appropriate order for the custody of children born of child marriages. (the section does not govern this situation: Section is abou…
**Counterpoint objections:** The district court makes an appropriate order for the custody of children born of child marriages. (it is for a different kind of person or situation)
**Laws set aside (date rule):** The Divorce Act, 1869, s. 42: applies only to Christians (your question does not say this applies to you); The Divorce Act, 1869, s. 44: applies only to Christians (your question does not say this applies to you); The Divorce Act, 1869, s. 43: applies only to Christians (your question does not say this applies to you); The Divorce Act, 1869, s. 41: applies only to Christians (your question does not say this applies to you)
**Notes:** repairs 2 · risk high

### H12 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 3 · off-topic 0 · 50 s

**Question:** mujhe police ne bina warrant pakda, kya ye sahi hai?

**Answer:**

> SHORT ANSWER
> The police may arrest you without a warrant if they witness a cognizable offence being committed and are present when it happens. They may also do so if they believe it is needed to stop more crimes, help with an investigation, keep evidence safe, stop witnesses from being influenced or threatened, or ensure you come to court.
>
> DETAILS
> 1. Arrest Without Warrant: A police officer may arrest a person without a warrant if they witness a cognizable offence being committed. The officer must be present when the offence happens. This rule applies to any person.
> 2. When Police Can Arrest Without Warrant: A police officer may arrest someone without a warrant if they believe it is needed to stop more crimes, help with an investigation, keep evidence safe, stop witnesses from being influenced or threatened, or make sure the person comes to court.
> 3. When police may arrest without warrant: However, a police officer shall, in all cases where the arrest of a person is not required under the provisions of this rule, record the reasons in writing for not making the arrest.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 55 [0.976]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 35 [0.966]; The Cantonments Act, 2006, section 314 [0.95]
**Judgments found (top 3):** ARNESH KUMAR v. STATE OF BIHAR & ANR. | 2014 INSC 463 | para 8 [0.843]; D.K. BASU v. STATE OF WEST BENGAL | 1996 INSC 1508 | para None [0.842]; KASIREDDY UPENDER REDDY v. STATE OF ANDHRA PRADESH AND ORS. | 2025 INSC 768 | para 11 [0.98]
**Points rejected by CiteProof:** The Cantonments Act, 2006, section 314 allows police in a cantonment to arrest without a warrant for breaches of the Act specified in Schedule IV. (the section…; Under the Code of Criminal Procedure, 1973, the police cannot use more restraint than necessary to prevent the escape of an arrested person. (the judgment is o…
**Counterpoint objections:** Under the Bharatiya Nagarik Suraksha Sanhita, 2023, a person involved in a non-cognizable offence cannot be arrested without a warrant or order of a Magistrate…; Under the Code of Criminal Procedure, 1973, the police cannot use more restraint than necessary to prevent the escape of an arrested person. (it does not answe…
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 22: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…
**Notes:** repairs 2 · risk high



# Answers: build_full, judgments removed

## holdout · holdout_20261202-125557.json

- Questions: 12 (0 errors) · median 50 s per question
- Checks passed: law_found 9/12 · law_cited 7/12 · case_found 11/12 · case_cited 6/12 · key 9/12
- All five checks together: 70% · off-topic Acts in 1 answers · no checked point in 1
- Model calls: {"count": 41, "failed": [], "retries": 0, "seconds": 46.6, "prompt_tokens": 26953, "output_tokens": 2832, "load_seconds": 5.6, "peak_concurrent": 2, "by_agent": {"JALLAD": {"calls": 2, "seconds": 6.7…
- These are the developer's automatic checks, not a lawyer's grading.

### H01 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 0 · 56 s

**Question:** My 17 year old son is charged with murder. Can he be tried as an adult?

**Answer:**

> SHORT ANSWER
> The Juvenile Justice Board may order a child to be tried as an adult if they commit a heinous offence. This applies to any child. The Board must first conduct a preliminary assessment under this law.
>
> DETAILS
> 1. Child Trial Decision: The Children’s Court may decide whether a child should be tried as an adult or as a child. This decision is based on the preliminary assessment from the Juvenile Justice Board. The Court considers this assessment when making its decision.
> 2. Child Protection Process: A child aged 16 to 18 accused of a heinous offence must first be assessed by the Juvenile Justice Board. Then, an independent evaluation must be done by the Children’s Court. These steps ensure the child's rights are protected before any legal action is taken.
> 3. Juvenile Assessment: The Juvenile Justice Board must assess a child over 16 years old who is accused of a heinous offence. The assessment checks the child's mental and physical ability. This is done before deciding the case.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Juvenile Justice (Care and Protection of Children) Act, 2015., section 18 [0.706]; Juvenile Justice (Care and Protection of Children) Model Rules, 2016 [0.599]; A&N Islands Juvenile Justice (Care and Protection of Children) Rules, 2017 [0.508]
**Judgments found (top 3):** DR. SUBRAMANIAN SWAMY & ORS. v. RAJU THR. MEMBER JUVENILE JUSTICE BOARD & ANR. | 2014 INSC 221 | para 10 [0.985]; THIRUMOORTHY v. STATE REPRESENTED BY THE INSPECTOR OF POLICE | 2024 INSC 247 | para 15 [0.929]; JUVENILE DELINQUENT v. STATE OF U.P. AND ORS | 2026 INSC 387 | para 16 [0.894]
**Points rejected by CiteProof:** The Children’s Court cannot try a child as an adult without the Juvenile Justice Board conducting a preliminary assessment under Section 15 of the JJ Act. (the…
**Laws set aside (date rule):** Puducherry Juvenile Justice (Care and Protection of Children)Rules, 2017, s. None: applies only in or about: Puducherry…; Maharashtra State Juvenile Justice Care and Protection of Children (Rules), 2018, s. None: applies only in or about: Ma…
**Notes:** repairs 2 · risk high

### H02 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 6 · off-topic 0 · 35 s

**Question:** Can police arrest a woman at night?

**Answer:**

> SHORT ANSWER
> A woman cannot be arrested after sunset and before sunrise unless exceptional circumstances exist. A woman police officer must get permission from a first-class Magistrate before making an arrest. This rule applies to any woman.
>
> DETAILS
> 1. Police Arrest of Women: A police officer may not touch a woman's person to make an arrest unless the situation requires it or the officer is female. This rule applies to any police officer. The law does not say what happens if the rule is broken.
> 2. Use of Handcuffs During Arrest: A police officer may use handcuffs when arresting a person who has committed specific serious offences. These offences include rape, murder, and sexual offences against children. The use of handcuffs is allowed under this law.
> 3. Arrest Procedure: The police officer or other person making an arrest must touch or confine the body of the person to be arrested. This is required unless the person submits to custody by word or action. The rule applies to the police officer or other person making the arrest.
> 4. Arrest Resistance: If a person resists or tries to avoid arrest, the police officer may use all necessary means to complete the arrest.
> 5. When Police Can Use Lethal Force: A police officer may not use lethal force against any person unless that person is accused of an offence punishable with death or life imprisonment. The rule applies to all police officers. The police officer must not use lethal force in any other situation.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 43 [0.903]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 49 [0.756]
**Judgments found (top 3):** AHMED NOORMOHMED BHATTI v. STATE OF GUJARAT AND ORS. | 2005 INSC 144 | para None [0.911]; DELHI ADMINISTRATION v. RAM SINGH | 1961 INSC 205 | para None [0.894]; KASIREDDY UPENDER REDDY v. STATE OF ANDHRA PRADESH AND ORS. | 2025 INSC 768 | para 11 [0.889]
**Laws set aside (date rule):** The Goa Animal Preservation Act, 1995, s. 9A: applies only in or about: Dadra And Nagar Haveli And Daman And Diu, Goa (…; The West Bengal Panchayat Act, 1956, s. 53: applies only in or about: Assam, Bihar, Jharkhand, Odisha, West Bengal (you…; The Punjab Excise Act, 1914(Bare Act ), s. 50: applies only in or about: Punjab (you have not said you are there); The Odisha Forest Act, 1972., s. 68: applies only in or about: Odisha (you have not said you are there)
**Notes:** sources left out 1 · risk high

### H03 · law_found Y · law_cited n · case_found Y · case_cited n · key n · points 0 · off-topic 0 · 74 s

**Question:** Can my confession to a police officer be used against me in court?

**Answer:**

> SHORT ANSWER
> I don't have reliable information to answer this question.
>
> IMPORTANT
> - Please speak to a lawyer.
> - This is general information, not legal advice.

**Laws found (top 3):** Police Act 1861, 13 of 1861, (Rep., Act 8 of 1868), section 56 [0.998]; The Bharatiya Sakshya Adhiniyam, 2023, section 23 [0.997]; The Prevention of Terrorism Ordinance, 2001, section 32 [0.994]
**Judgments found (top 3):** STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 8 [0.997]; STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 10 [0.993]; SMT. SELVI & ORS. v. STATE OF KARNATAKA | 2007 INSC 520 | para 13 [0.986]
**Points rejected by CiteProof:** Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession made by a person before a police officer not lower in rank than a Superintendent of…; Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession recorded under sub-section (1) must be produced before the Court of a Chief Metropo…; Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession shall be recorded in an atmosphere free from threat or inducement and in the same l…; Under the Prevention of Terrorism Ordinance, 2001, section 32, after a confession is recorded under sub-section (1), the person must be produced before the Cou…
**Counterpoint objections:** Under the Bharatiya Sakshya Adhiniyam, 2023, section 23, a confession made to a police officer cannot be used as evidence against a person accused of any offen…; Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession made by a person before a police officer not lower in rank than a Superintendent of…; Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession recorded under sub-section (1) must be produced before the Court of a Chief Metropo…; Under the Prevention of Terrorism Ordinance, 2001, section 32, a confession shall be recorded in an atmosphere free from threat or inducement and in the same l…
**Laws set aside (date rule):** The Maharashtra Control of Organised Crime Act, 1999, s. 18: applies only in or about: Maharashtra (you have not said y…; The Andhra Pradesh Control of Organised Crime Act, 2001, s. 18: applies only in or about: Andhra Pradesh, Telangana (yo…; THE KARNATAKA CONTROL OF ORGANIZED CRIMES ACTS, 2000, s. 19: applies only in or about: Karnataka (you have not said you…
**Notes:** repairs 2 · send-backs 2 · risk high

### H04 · law_found n · law_cited n · case_found Y · case_cited Y · key Y · points 4 · off-topic 0 · 49 s

**Question:** How long can the police keep me in custody without taking me to a magistrate?

**Answer:**

> SHORT ANSWER
> A police officer must forward the accused to the nearest Magistrate if the investigation cannot be completed within 24 hours. The officer must also transmit the case diary entries. This rule applies to police officers.
>
> DETAILS
> 1. Release on Bail: If the allowed detention period ends, the accused person shall be released on bail if they furnish bail.
> 2. Arrest and Court: An arrested person must be taken to the nearest Magistrate within 24 hours. This time does not include the journey to the court. If the person is not brought before the Magistrate on time, it may be considered a violation.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** Police Act 1861, 13 of 1861, (Rep., Act 8 of 1868), section 60 [0.943]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 187 [0.935]
**Judgments found (top 3):** SATENDER KUMAR ANTIL v. CENTRAL BUREAU OF INVESTIGATION & ANR. | 2022 INSC 690 | para 32 [0.859]; CHAGANTI SATYANARAYAN & ORS. v. STATE OF ANDHRA PRADESH | 1986 INSC 116 | para 2 [0.995]; SATYAJIT BALLULBHAI DESAI & ORS. v. STATE OF GUJARAT | 2012 INSC 291 | para 11 [0.993]
**Points rejected by CiteProof:** Under the Police Act 1861, a police officer cannot detain an accused person in custody for more than twenty-four hours without the special order of a Magistrat…
**Counterpoint objections:** A Magistrate may authorise detention beyond 15 days, but the total period cannot exceed 90 days for offences punishable with death, life imprisonment, or 10 ye…
**Laws set aside (date rule):** The Goa Animal Preservation Act, 1995, s. 9A: applies only in or about: Dadra And Nagar Haveli And Daman And Diu, Goa (…; The Andaman and Nicobar Police Manual, 2023, s. None: applies only in or about: Andaman And Nicobar (you have not said …; The Manipur (Village Authorities in Hill Areas) Act, 1956, s. 16: applies only in or about: Manipur (you have not said …; The Madras District Police Act, 1859, s. 23: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…
**Notes:** repairs 2 · risk high

### H05 · law_found n · law_cited n · case_found Y · case_cited Y · key Y · points 3 · off-topic 0 · 49 s

**Question:** Can my mother-in-law throw me out of the house she owns where I lived with my husband?

**Answer:**

> SHORT ANSWER
> Your mother-in-law may not throw you out of the house if you are living there with your husband as long as your marriage continues. She cannot dispossess you unless your marital relationship ends.
>
> DETAILS
> 1. Mother-in-law and House: Your mother-in-law may not take away your right to live in her house if you are living there with your husband. This rule applies as long as your marriage continues. The mother-in-law cannot dispossess you unless your marital relationship ends.
> 2. Marriage and Household Rights: If you are married to your husband, you may live in the shared household even if your mother-in-law owns the house. This right continues as long as your marriage remains valid. You are entitled to stay in the home during the marriage.
> 3. The law does not provide for any other exception that would allow your mother-in-law to dispossess you from the house she owns.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Judgments found (top 3):** SATISH CHANDER AHUJA v. SNEHA AHUJA | 2020 INSC 599 | para None [0.785]; CHARUL SHUKLA v. STATE OF U.P. & OTHERS | 2026 INSC 297 | para 18 [0.823]; MAGUNI CHARAN PRADHAN v. STATE OF ORISSA | 1991 INSC 91 | para 3 [0.613]
**Counterpoint objections:** There is no exception that allows your mother-in-law to direct you to remove yourself from the shared household, and protection orders may provide you with leg…
**Notes:** repairs 2 · sources left out 1 · risk high

### H06 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 4 · off-topic 0 · 50 s

**Question:** What is the punishment for rape in India?

**Answer:**

> SHORT ANSWER
> Any person who commits rape shall be punished with rigorous imprisonment for a term not less than ten years, which may extend to life imprisonment, and a fine.
>
> DETAILS
> 1. Rape Punishment Rules: If a woman is raped and she has a mental or physical disability, or if serious harm is caused, or if the rape happens more than once, the person may be imprisoned for at least ten years, up to life, and may also be fined.
> 2. Punishment for rape in certain cases: If a man rapes a woman under sixteen, he must get at least twenty years in prison. The court may send him to life imprisonment instead. He may also have to pay a fine.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nyaya Sanhita, 2023, section 64 [0.972]; The Criminal Law (Amendment) Ordinance, 2018 No. 2 of 2018, section 4 [0.956]; The Criminal Law (Amendment) Act, 1983, section 2 [0.906]
**Judgments found (top 3):** PRASHANT v. STATE OF NCT OF DELHI | 2024 INSC 879 | para 13 [0.891]; STATE OF MADHYA PRADESH v. BABULAL | 2007 INSC 1215 | para None [0.884]; RAJU @ UMAKANT v. THE STATE OF MADHYA PRADESH | 2025 INSC 615 | para 19 [0.882]
**Points rejected by CiteProof:** Under section 64 of the Bharatiya Nyaya Sanhita, 2023, the term 'police officer' has the same meaning as assigned to 'police' under the Police Act, 1861. (the …
**Counterpoint objections:** Under section 64 of the Bharatiya Nyaya Sanhita, 2023, the term 'armed forces' includes naval, army, air forces, paramilitary forces, and auxiliary forces unde…; Under section 64 of the Bharatiya Nyaya Sanhita, 2023, the term 'police officer' has the same meaning as assigned to 'police' under the Police Act, 1861. (it i…
**Notes:** repairs 2 · risk high

### H07 · law_found Y · law_cited Y · case_found Y · case_cited n · key n · points 1 · off-topic 0 · 90 s

**Question:** Can the government demolish a slum and evict people without giving any notice?

**Answer:**

> SHORT ANSWER
> The government may demolish a slum and evict people only after asking slum area owners to explain why the area should not be declared for clearance and considering their reasons.
>
> DETAILS
> 1. Slum Clearance Process: The government must ask slum area owners to explain why the area should not be declared for clearance. The government must consider the owners' reasons before making a declaration. This rule applies to the government when declaring a slum area for clearance.
>
> IMPORTANT
> - This may not answer every part of your question.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Judgments found (top 3):** OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.913]; OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.905]; K. CHANDRU ETC.ETC. v. STAIE OF TAMIL NADU & ORS. | 1985 INSC 152 | para None [0.92]
**Points rejected by CiteProof:** The government cannot evict people from a slum without giving notice because it violates the rule of natural justice, which requires a hearing. (the source nev…; The court held that a provision allowing the demolition of a dwelling without notice is not just, fair or reasonable, implying that notice is required for such…; The court held that the absence of a written notice and disclosure of the basis of demarcation or the extent of the demolition constitutes a violation of due p…; The government is required to consider the impact of natural disasters on the documentation of occupation when determining the date-line for enumeration of slu…
**Counterpoint objections:** The government is required to consider the impact of natural disasters on the documentation of occupation when determining the date-line for enumeration of slu…
**Laws set aside (date rule):** The Maharashtra Slum Areas (Improvement, Clearance and Redevelopment) Act, 1971, s. 2: applies only in or about: Mahara…; The Arunachal Pradesh Property Rights to Slum Dwellers Act,2012., s. 3: applies only in or about: Arunachal Pradesh (yo…; TAMIL NADU SLUM AREAS (IMPROVEMENT AND CLEARANCE ACT,1971), s. 11: applies only in or about: Tamil Nadu (you have not s…; THE JAMMU AND KASHMIR PROPERTY RIGHTS TO SLUM DWELLERS ACT, 2012, s. 17: applies only in or about: Jammu And Kashmir (y…
**Notes:** repairs 2 · send-backs 1 · risk high

### H08 · law_found Y · law_cited n · case_found Y · case_cited Y · key n · points 6 · off-topic 0 · 39 s

**Question:** Can the government impound my passport without giving me a hearing?

**Answer:**

> SHORT ANSWER
> The government may impound a passport only after giving the holder an opportunity to be heard. The passport authority must provide this opportunity before taking away the passport.
>
> DETAILS
> 1. Passport Suspension Notice: If a passport is suspended without notice, the holder must be given a chance to speak. The Central Government may change or cancel the suspension order.
> 2. Passport Rights: The right to be heard is not excluded by the legislature. The passport holder may have this right before their passport is taken away. The right applies to the passport holder.
> 3. Passport Impounding Rule: The passport authority must give the person concerned an opportunity to be heard before impounding their passport. This is because impounding has civil consequences. The authority may not impound a passport without first giving this opportunity.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** Passports Ordinance, 1967, section 10 [0.919]; The Passports Act, 1967, section 10 [0.901]; The Passports (Amendment) Ordinance, 2001, section 1 [0.836]
**Judgments found (top 3):** MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.995]; MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.979]; SURESH NANDA v. C.B.I | 2008 INSC 98 | para 4 [0.991]
**Notes:** risk high

### H09 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 3 · off-topic 0 · 59 s

**Question:** A death row prisoner's mercy petition was pending for 12 years. Can the death sentence be changed?

**Answer:**

> SHORT ANSWER
> A convict under death sentence, their legal heir, or any relative may file a mercy petition with the President or State Governor within 30 days after being told the High Court has dismissed an appeal or confirmed the death sentence.
>
> DETAILS
> 1. Death Sentence Review: The Supreme Court says that if a death sentence is not decided quickly and there's no good reason for the delay, the court may change the sentence to life imprisonment. This rule applies to any person who has been given a death sentence. The court may choose to reduce the sentence to life imprisonment if there is a long and unexplained delay in reviewing the mercy petition.
> 2. Death Sentence Commute: A death row prisoner may ask to have their death sentence changed to life imprisonment if there is an undue long delay in carrying out the death sentence.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 472 [0.799]
**Judgments found (top 3):** SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.972]; SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.971]; UNION OF INDIA v. V. SRIHARAN @ MURUGAN & ORS. | 2015 INSC 886 | para 18 [0.938]
**Points rejected by CiteProof:** When commuting a death sentence to life imprisonment due to delay in the disposal of a mercy petition, the court does not need to consider the merits of the ca…; In a case where the mercy petition was pending for two years and three months, the court considered it a valid period for commutation of the death sentence to …; The Supreme Court has stated that an argument regarding a delay of more than 10 years in the pendency of a mercy petition cannot be sustained. (the words are a…
**Counterpoint objections:** In a case where the mercy petition was pending for two years and three months, the court considered it a valid period for commutation of the death sentence to …; The Supreme Court has stated that an argument regarding a delay of more than 10 years in the pendency of a mercy petition cannot be sustained. (it is for a dif…
**Laws set aside (date rule):** THE RAJASTHAN PRISONS RULES, 2022, s. None: applies only in or about: Rajasthan (you have not said you are there); THE RAJASTHAN PRISONS RULES, 2022, s. None: applies only in or about: Rajasthan (you have not said you are there); The Punjab Jail Manual 1996, s. None: applies only in or about: Punjab (you have not said you are there); The Assam Prisons Act, 2013, s. 43: applies only in or about: Assam (you have not said you are there)
**Notes:** repairs 2 · risk high

### H10 · law_found Y · law_cited Y · case_found n · case_cited n · key Y · points 5 · off-topic 0 · 49 s

**Question:** Is a law that makes the death penalty compulsory for an offence valid?

**Answer:**

> SHORT ANSWER
> A law that makes the death penalty compulsory is invalid because it removes judicial discretion, which is required by the Constitution and the Bachan Singh case principles.
>
> DETAILS
> 1. Death Penalty in India: The Indian Constitution allows the death penalty, but it must not be used unfairly or without reason. The death penalty is allowed only if it is given in a fair and just way. The court must ensure the punishment is not arbitrary or irrational.
> 2. The Indian Constitution allows the death penalty. It is a punishment that may be imposed by law. The Constitution does not say death penalty is wrong.
> 3. Mandatory Sentencing: A law that removes the judiciary's discretion in sentencing, such as a mandatory death penalty, is inconsistent with the Constitution.
> 4. Death Penalty Validity: The Supreme Court of India says the death penalty is allowed by the Constitution. It can be used only as decided in the Bachan Singh case. The court must follow those limits when giving the death penalty.
> 5. Death Penalty Rules: A law that requires a death penalty without letting judges decide is invalid. It goes against the Bachan Singh case principles. Judges cannot force a death sentence without considering circumstances.
>
> IMPORTANT
> - I may not have matched your situation exactly, so check this carefully.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** THE FOURTH SCHEDULE [0.251]; The Extradition Act, 1962, section 34C [0.162]
**Judgments found (top 3):** BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.876]; BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.857]; STATE OF PUNJAB v. DALBIR SINGH | 2012 INSC 66 | para 8 [0.972]
**Points rejected by CiteProof:** The Indian Constitution does not prohibit the death penalty in all cases, but only in certain circumstances, and it recognises death sentence as one of the pen…
**Notes:** repairs 2 · risk high

### H11 · law_found n · law_cited n · case_found Y · case_cited Y · key Y · points 3 · off-topic 2 · 51 s

**Question:** Who decides child custody after divorce and what matters most?

**Answer:**

> SHORT ANSWER
> The court decides child custody based on the child's best interest. The child's welfare is the most important factor considered.
>
> DETAILS
> 1. Child Custody Decision: The court decides child custody based on the best interest of the child. The court follows existing laws when making this decision. The court considers what is best for the child's well-being.
> 2. Children under three years old are in the custody of the mother. The court may decide the child is not with the mother if it finds her unfit. The child may stay with the mother unless the court decides otherwise.
> 3. Child Custody Priority: The Supreme Court says the child's welfare is the most important thing when deciding custody. No other factors may be considered more important than the child's welfare. The court must focus on what is best for the child.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Mizo Marriage, Divorce and Inheritance of Property Act, 2014, section 17 [0.841]; The Prohibition of Child Marriage Act, 2006, section 5 [0.698]; The Special Marriage Act, 1954, section 38 [0.212]
**Judgments found (top 3):** TEJASWINI GAUD AND ORS. v. SHEKHAR JAGDISH PRASAD TEWARI AND OTHERS | 2019 INSC 630 | para 26 [0.95]; YASHITA SAHU v. STATE OF RAJASTHAN & ORS. | 2020 INSC 58 | para 5 [0.947]; KIRAN RAJU PENUMACHA v. TEJUSWINI CHOWDHURY | 2025 INSC 358 | para 15 [0.94]
**Off-topic Acts cited:** ["The Mizo Marriage, Divorce and Inheritance of Property Act, 2014, section 17", "The Mizo Marriage, Divorce and Inheritance of Property Act, 2014, section 17"]
**Points rejected by CiteProof:** Courts are not bound by the mere legal rights of parents or guardians when deciding child custody cases and prioritize the child's welfare. (the judgment is on…
**Counterpoint objections:** In cases of child marriage, the district court is responsible for making an order regarding the custody of the children. (it is for a different kind of person …; Under the Prohibition of Child Marriage Act, the welfare and best interests of the child are the paramount consideration in custody decisions. (it is for a dif…
**Laws set aside (date rule):** The Divorce Act, 1869, s. 43: applies only to Christians (your question does not say this applies to you); The Divorce Act, 1869, s. 41: applies only to Christians (your question does not say this applies to you); The Parsi Marriage and Divorce Act, 1936, s. 49: applies only to Parsis (your question does not say this applies to you)
**Notes:** repairs 2 · risk high

### H12 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 6 · off-topic 0 · 44 s

**Question:** mujhe police ne bina warrant pakda, kya ye sahi hai?

**Answer:**

> SHORT ANSWER
> A police officer may arrest you without a warrant if you commit a cognizable offence in front of them or if they have a reasonable belief you did. The arrest may be illegal if the officer lacks this belief.
>
> DETAILS
> 1. Arrest Without Warrant: A police officer may arrest a person if they commit a cognizable offence in front of the officer. The officer can do this without needing a warrant. The person may be taken into custody immediately.
> 2. A police officer must have a reasonable belief that a person has committed a cognizable offence before arresting them without a warrant. The officer cannot arrest someone without a warrant unless they have this belief. If the officer arrests someone without a reasonable belief, the arrest may be illegal.
> 3. Arrest Conditions: A police officer must determine that an arrest is necessary to prevent further offences. The officer must ensure the arrest is needed. The officer must not make an arrest unless it is necessary to stop more crimes.
> 4. When police may arrest without warrant: The police officer may arrest without a warrant to prevent the disappearance or tampering of evidence.
> 5. The police officer may arrest without a warrant to prevent the person from influencing witnesses or others.
> 6. Arrest Reason Recording: A police officer must write down the reasons for an arrest if the person needs to go to court. The officer must record this in writing. The record must show why the person was arrested.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 35 [0.955]; The Indian Forest Act, 1927, section 64 [0.939]
**Judgments found (top 3):** TOFAN SINGH v. STATE OF TAMIL NADU | 2020 INSC 620 | para 14 [0.91]; KASIREDDY UPENDER REDDY v. STATE OF ANDHRA PRADESH AND ORS. | 2025 INSC 768 | para 11 [0.986]; SATENDER KUMAR ANTIL v. CENTRAL BUREAU OF INVESTIGATION | 2026 INSC 115 | para 17 [0.972]
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 22: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…; The Maharashtra Police Act., s. 73: applies only in or about: Maharashtra (you have not said you are there); The Maharashtra Police Act., s. 72: applies only in or about: Maharashtra (you have not said you are there); THE PUDUCHERRY GAMING ACT, 1965, s. 15: applies only in or about: Puducherry (you have not said you are there)
**Notes:** risk high



# Answers: build_full, filters E

## holdout · holdout_20261202-135012.json

- Questions: 12 (0 errors) · median 52 s per question
- Checks passed: law_found 9/12 · law_cited 9/12 · case_found 11/12 · case_cited 6/12 · key 8/12
- All five checks together: 72% · off-topic Acts in 4 answers · no checked point in 0
- Model calls: {"count": 44, "failed": [], "retries": 0, "seconds": 58.8, "prompt_tokens": 32808, "output_tokens": 4631, "load_seconds": 0.4, "peak_concurrent": 2, "by_agent": {"JALLAD": {"calls": 2, "seconds": 3.6…
- These are the developer's automatic checks, not a lawyer's grading.

### H01 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 4 · off-topic 0 · 72 s

**Question:** My 17 year old son is charged with murder. Can he be tried as an adult?

**Answer:**

> SHORT ANSWER
> Yes, he may be tried as an adult if the Juvenile Justice Board's preliminary assessment indicates the need, but only if the Board evaluates his mental and physical capacity and understanding of his actions.
>
> DETAILS
> 1. Child Trial Decision: The Children’s Court can decide if a child is tried as an adult or a child. This decision is based on the Juvenile Justice Board’s preliminary assessment. The Children’s Court uses this assessment to make its decision.
> 2. Powers of Children’s Court: The Children’s Court can decide to try a child as an adult if the preliminary assessment indicates the need for such a trial, while ensuring the child's special needs and fair trial are considered.
> 3. Child Trial Rules: A child cannot be tried as an adult unless a Juvenile Justice Board does a preliminary assessment. The child can take part in that assessment. The Board must check if the child should be treated as an adult.
> 4. A particular legal provision requires a preliminary assessment by the Juvenile Justice Board to evaluate a child's mental and physical capacity to commit a heinous offence, and whether they understand the consequences of their actions.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Juvenile Justice (Care and Protection of Children) Act, 2015., section 18 [0.706]; Juvenile Justice (Care and Protection of Children) Model Rules, 2016 [0.599]; The Juvenile Justice (Care and Protection of Children) Act, 2015., section 19 [0.456]
**Judgments found (top 3):** DR. SUBRAMANIAN SWAMY & ORS. v. RAJU THR. MEMBER JUVENILE JUSTICE BOARD & ANR. | 2014 INSC 221 | para 10 [0.985]; THIRUMOORTHY v. STATE REPRESENTED BY THE INSPECTOR OF POLICE | 2024 INSC 247 | para 15 [0.929]; JUVENILE DELINQUENT v. STATE OF U.P. AND ORS | 2026 INSC 387 | para 16 [0.894]
**Points rejected by CiteProof:** The Juvenile Justice Board may order a child to be tried as an adult if they commit a heinous offence, but only after a preliminary assessment and based on the…; A child aged 16 to 18 accused of a heinous offence must undergo a two-tiered process: first, a preliminary assessment by the Juvenile Justice Board to determin…
**Counterpoint objections:** A child aged 16 to 18 accused of a heinous offence must undergo a two-tiered process: first, a preliminary assessment by the Juvenile Justice Board to determin…
**Notes:** repairs 2 · risk high

### H02 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 6 · off-topic 0 · 88 s

**Question:** Can police arrest a woman at night?

**Answer:**

> SHORT ANSWER
> A police officer may arrest a woman at night only if she has committed a cognizable offence punishable with imprisonment for up to seven years. A woman cannot be arrested after sunset and before sunrise unless exceptional circumstances exist and permission from a first-class Magistrate is obtained.
>
> DETAILS
> 1. When Police Can Arrest Without Warrant: A police officer may arrest a person without a warrant if she has committed a cognizable offence. The officer may also arrest her if there is a reasonable complaint, credible information, or suspicion that she has committed such an offence. The offence must be punishable with imprisonment for up to seven years.
> 2. Arresting Women at Night: A woman cannot be arrested after sunset and before sunrise. If exceptional circumstances exist, a woman police officer may arrest her but must get permission from a first-class Magistrate first.
> 3. Police and Woman Arrest: A police officer may not touch a woman's person to arrest her unless she resists or the circumstances require it. Her submission to custody is presumed unless the circumstances show otherwise. The officer may not use force unless resistance occurs or the situation demands it.
> 4. Arresting a Woman: A police officer may use all necessary means to arrest a woman if she resists or tries to escape. The officer shall not touch the woman unless it is necessary or the officer is female.
> 5. When Police Can Use Handcuffs on Women: A police officer may use handcuffs to arrest a woman if she is a habitual offender. A police officer may use handcuffs to arrest a woman if she has committed murder, rape, or human trafficking. A police officer may use handcuffs to arrest a woman if she has escaped from custody.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 35 [0.947]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 43 [0.941]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 49 [0.793]
**Judgments found (top 3):** AHMED NOORMOHMED BHATTI v. STATE OF GUJARAT AND ORS. | 2005 INSC 144 | para None [0.911]; DELHI ADMINISTRATION v. RAM SINGH | 1961 INSC 205 | para None [0.894]; KASIREDDY UPENDER REDDY v. STATE OF ANDHRA PRADESH AND ORS. | 2025 INSC 768 | para 11 [0.889]
**Laws set aside (date rule):** Assam Rifles Regulation 2016, s. None: applies only in or about: Assam (you have not said you are there); The Madras District Police Act, 1859, s. 22: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…; The Delhi Police Act, 1978, s. 78: applies only in or about: Delhi (you have not said you are there)
**Notes:** repairs 1 · sources left out 1 · risk high

### H03 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 2 · 340 s

**Question:** Can my confession to a police officer be used against me in court?

**Answer:**

> SHORT ANSWER
> A confession to a police officer cannot be used in court unless made in the presence of a Magistrate. If made without a Magistrate, it may not be used against the accused.
>
> DETAILS
> 1. Confession Rules: A confession to a police officer cannot be used in court unless it is made in the presence of a Magistrate. If a confession is made without a Magistrate present, it may not be used against the accused. This rule applies to confessions made to police officers.
> 2. Confession Warning: A Magistrate must inform the person making a confession that it may be used as evidence against them.
> 3. Police Statements in Trials: A person's statement to a police officer during an investigation may not be used at an inquiry or trial related to the same offence. This rule applies to statements made under a particular legal provision. The statement may be used to contradict a witness in the manner provided by another provision of the law.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Sakshya Adhiniyam, 2023, section 23 [1.072]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 183 [1.004]; The Prevention of Terrorism Ordinance, 2001, section 32 [0.994]
**Judgments found (top 3):** STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 8 [0.997]; STATE (N.C.T. OF DELHI) v. NAVJOT SANDHU@AFSAN GURU | 2005 INSC 333 | para 10 [0.993]; SMT. SELVI & ORS. v. STATE OF KARNATAKA | 2007 INSC 520 | para 13 [0.986]
**Off-topic Acts cited:** ["The Bharatiya Nagarik Suraksha Sanhita, 2023, section 183", "The Bharatiya Nagarik Suraksha Sanhita, 2023, section 181"]
**Counterpoint objections:** Under section 32 of the Prevention of Terrorism Ordinance, 2001, a confession made to a police officer of a certain rank and recorded in writing or on a mechan…
**Notes:** repairs 2 · risk high

### H04 · law_found n · law_cited n · case_found Y · case_cited n · key n · points 3 · off-topic 0 · 63 s

**Question:** How long can the police keep me in custody without taking me to a magistrate?

**Answer:**

> SHORT ANSWER
> The police may keep you in custody up to 15 days, but a Magistrate may extend this to 90 days for serious offences. You must be shown to a Magistrate in person whenever you are in custody.
>
> DETAILS
> 1. Detention Limits: A Magistrate may allow detention beyond 15 days. The total time cannot be more than 90 days. This rule applies to offences that carry death, life imprisonment, or ten years or more of imprisonment.
> 2. Detention in Custody: The accused must be shown to a Magistrate in person for the first time and whenever they are in custody. The Magistrate may extend detention in judicial custody through audio-video means.
> 3. Explanation I.—For the avoidance of doubts, it is hereby declared that, notwithstanding the expiry of the period specified under this rule, the accused shall be detained in custody so long as he does not furnish bail.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 187 [0.935]; THE CONSTITUTION OF INDIA [0.911]; The Constitution of India in English 2026 [0.887]
**Judgments found (top 3):** SATENDER KUMAR ANTIL v. CENTRAL BUREAU OF INVESTIGATION & ANR. | 2022 INSC 690 | para 32 [0.859]; CHAGANTI SATYANARAYAN & ORS. v. STATE OF ANDHRA PRADESH | 1986 INSC 116 | para 2 [0.995]; SATYAJIT BALLULBHAI DESAI & ORS. v. STATE OF GUJARAT | 2012 INSC 291 | para 11 [0.993]
**Counterpoint objections:** Under the Bharatiya Nagarik Suraksha Sanhita, 2023, section 187, a Magistrate may authorise detention beyond 15 days, but the total period cannot exceed 90 day…; Under the Code of Criminal Procedure (Amendment) Act, 1978, section 13, a Magistrate may authorise detention beyond 15 days, but the total period cannot exceed…
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 23: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…; The Manipur (Village Authorities in Hill Areas) Act, 1956, s. 16: applies only in or about: Manipur (you have not said …
**Notes:** repairs 2 · risk high

### H05 · law_found n · law_cited n · case_found Y · case_cited Y · key n · points 2 · off-topic 0 · 51 s

**Question:** Can my mother-in-law throw me out of the house she owns where I lived with my husband?

**Answer:**

> SHORT ANSWER
> Your mother-in-law may not throw you out of the house she owns if you are living there with your husband, as long as your marriage continues. This rule does not apply if your marital relationship ends.
>
> DETAILS
> 1. Mother-in-law and Home: Your mother-in-law may not take away your home if you are living there with your husband. This rule applies as long as your marriage continues. The rule does not apply if your marital relationship ends.
> 2. The law does not provide for any other exception that would allow your mother-in-law to dispossess you from the house she owns.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Judgments found (top 3):** SATISH CHANDER AHUJA v. SNEHA AHUJA | 2020 INSC 599 | para None [0.785]; CHARUL SHUKLA v. STATE OF U.P. & OTHERS | 2026 INSC 297 | para 18 [0.823]; MAGUNI CHARAN PRADHAN v. STATE OF ORISSA | 1991 INSC 91 | para 3 [0.613]
**Counterpoint objections:** As long as your marriage to your husband continues, you have the right to live in the shared household, even if your mother-in-law owns the house. (it is for a…; There is an exception to the rule that allows women to be directed to remove themselves from the shared household, specifically mentioned in the proviso to 19(…
**Notes:** repairs 2 · sources left out 1 · risk high

### H06 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 5 · off-topic 1 · 46 s

**Question:** What is the punishment for rape in India?

**Answer:**

> SHORT ANSWER
> Anyone who commits rape shall be punished with rigorous imprisonment for a term not less than ten years, which may extend to life imprisonment, and a fine.
>
> DETAILS
> 1. Rape with Aggravating Factors: If a rape has specific aggravating factors, the offender may get rigorous imprisonment for at least ten years, up to life imprisonment, and a fine. These factors include rape during communal violence, on a pregnant woman, on a woman incapable of consent, or causing grievous harm. The court may also order a fine.
> 2. Punishment for rape in certain cases: If a man rapes a woman under sixteen, he must get at least twenty years in prison. The court may send him to life imprisonment instead. He may also have to pay a fine.
> 3. Rape of Young Girls: The punishment for rape of a woman under twelve years of age is rigorous imprisonment for at least twenty years, up to life imprisonment, and a fine or death. The court may choose any of these punishments. The rule applies to any person.
> 4. Gang Rape Punishment: Under this law, if a person commits gang rape on a woman under sixteen, they may be punished with imprisonment for life, which means they may be imprisoned for the rest of their natural life, and also may be fined.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nyaya Sanhita, 2023, section 64 [1.072]; The Bharatiya Nyaya Sanhita, 2023, section 65 [1.004]; The Criminal Law (Amendment) Ordinance, 2018 No. 2 of 2018, section 4 [0.956]
**Judgments found (top 3):** PRASHANT v. STATE OF NCT OF DELHI | 2024 INSC 879 | para 13 [0.891]; STATE OF MADHYA PRADESH v. BABULAL | 2007 INSC 1215 | para None [0.884]; RAJU @ UMAKANT v. THE STATE OF MADHYA PRADESH | 2025 INSC 615 | para 19 [0.882]
**Off-topic Acts cited:** ["The Criminal Law (Amendment) Act, 2018, section 6"]
**Points rejected by CiteProof:** Under the Criminal Law (Amendment) Ordinance, 2018, section 4, the punishment for rape on a woman under sixteen years of age was amended to be rigorous impriso…
**Counterpoint objections:** Under the Criminal Law (Amendment) Ordinance, 2018, section 4, the punishment for rape on a woman under sixteen years of age was amended to be rigorous impriso…
**Laws set aside (date rule):** The Criminal Law (Amendment) Act, 1983, s. 2: Jallad judged it off-subject: The section does not address punishment for…
**Notes:** repairs 2 · risk high

### H07 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 5 · off-topic 4 · 46 s

**Question:** Can the government demolish a slum and evict people without giving any notice?

**Answer:**

> SHORT ANSWER
> The government can evict people from a slum only if they haven't left due to a notice, order, or direction, and eviction must follow the authority's specified way and time. Eviction must include a hearing as part of natural justice.
>
> DETAILS
> 1. Eviction Rules: The authority must check that occupants haven't left the building because of a notice, order, or direction. If they haven't, the authority can order eviction. The eviction must happen in the way and time the authority says.
> 2. Eviction Notice Process: The authority must give occupants a chance to explain why they shouldn't be evicted. This chance must be reasonable. The authority can't make an eviction order without first giving this opportunity.
> 3. Eviction in Slum Areas: No person can start a legal case to evict a tenant from a building or land in a slum area without first getting written permission from the competent authority.
> 4. Eviction and Hearing: The Bombay Municipal Corporation wrongly thinks no notice is needed for eviction. Eviction must include a hearing. A hearing is required as part of natural justice.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Slum Areas (Improvement and Clearance) Act, 1956, section 28 [0.848]; The Slum Areas (Improvement and Clearance) Act, 1956 [0.706]; The Slum Areas (Improvement and Clearance) Act, 1956, section 19 [0.659]
**Judgments found (top 3):** OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.913]; OLGA TELLIS & ORS. v. BOMBAY MUNICIPAL CORPORATION & ORS. ETC. | 1985 INSC 151 | para None [0.905]; K. CHANDRU ETC.ETC. v. STAIE OF TAMIL NADU & ORS. | 1985 INSC 152 | para None [0.92]
**Off-topic Acts cited:** ["The Slum Areas (Improvement and Clearance) Act, 1956, section 28", "The Slum Areas (Improvement and Clearance) Act, 1956, section 28", "The Slum Areas (Improvement and Clearance) Act, 1956, section 19", "The Slum Areas (Improvement and Clearance) Act, 1956, section 19"]
**Points rejected by CiteProof:** In the case of Manoj Tibrewal Akash v. ABC, the demolition was preceded only by a Munadi, with no written notice or disclosure of the basis of demarcation or t…
**Counterpoint objections:** In the case of Manoj Tibrewal Akash v. ABC, the demolition was preceded only by a Munadi, with no written notice or disclosure of the basis of demarcation or t…
**Notes:** repairs 2 · risk high

### H08 · law_found Y · law_cited Y · case_found Y · case_cited n · key n · points 3 · off-topic 0 · 60 s

**Question:** Can the government impound my passport without giving me a hearing?

**Answer:**

> SHORT ANSWER
> The passport authority may take a passport from someone who is not allowed to have it. This can happen if the authority believes the person is holding the passport wrongly. The passport is kept by the authority until the situation is resolved.
>
> DETAILS
> 1. The passport authority may impound a passport if it deems it necessary. This applies to any person. The impoundment is for the interests of India's sovereignty, integrity, security, friendly relations with foreign countries, or the general public.
> 2. The passport authority must give the holder an opportunity to be heard before impounding their passport. This is because impounding a passport has civil consequences. The holder may present their case before the passport is taken away.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Passports Act, 1967, section 10 [0.951]; Passports Ordinance, 1967, section 10 [0.944]; The Passports (Amendment) Ordinance, 2001, section 1 [0.861]
**Judgments found (top 3):** MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.995]; MANEKA GANDHI v. UNION OF INDIA | 1978 INSC 16 | para None [0.979]; SURESH NANDA v. C.B.I | 2008 INSC 98 | para 4 [0.991]
**Counterpoint objections:** The passport authority may impound a passport if the holder has been convicted by a court in India for an offence involving moral turpitude and sentenced to im…; The passport authority may impound a passport if a warrant or summons for the arrest or appearance of the holder has been issued by a court, or an order prohib…; The Central Government or designated officer may extend the period of suspension of a passport beyond four weeks if proceedings under section 10 are ongoing, p…
**Notes:** repairs 2 · risk high

### H09 · law_found Y · law_cited Y · case_found Y · case_cited Y · key Y · points 4 · off-topic 0 · 52 s

**Question:** A death row prisoner's mercy petition was pending for 12 years. Can the death sentence be changed?

**Answer:**

> SHORT ANSWER
> The death sentence may be changed to life imprisonment if there is a long and unexplained delay in reviewing the mercy petition. The court may choose to reduce the sentence to life imprisonment even if the case details are not fully reviewed.
>
> DETAILS
> 1. Mercy Petition Filing: A convict under death sentence, his legal heir, or any other relative may file a mercy petition with the President of India or the Governor of the State. The petition must be filed within 30 days of being informed about the dismissal of an appeal or the confirmation of the death sentence by the High Court. The petition is about asking for clemency.
> 2. Death Sentence Review: The Supreme Court says that if a death sentence is not decided quickly and there's no good reason for the delay, the court may change the sentence to life imprisonment. This rule applies to any person who has been given a death sentence. The court may choose to reduce the sentence to life imprisonment if there is a long and unexplained delay in reviewing the mercy petition.
> 3. Death Sentence Commutation: The Supreme Court says that if a death sentence is delayed in being reviewed, it may be changed to life imprisonment without needing to check the case's merits. This rule applies to any person facing a death sentence. The court may choose to reduce the sentence to life imprisonment even if the case details are not fully reviewed.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 472 [0.859]; THE FOURTH SCHEDULE [0.2]; The Geneva Conventions Act, 1960 [0.177]
**Judgments found (top 3):** SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.972]; SHATRUGHAN CHAUHAN & ANR. v. UNION OF INDIA & ORS. | 2014 INSC 46 | para 103 [0.971]; UNION OF INDIA v. V. SRIHARAN @ MURUGAN & ORS. | 2015 INSC 886 | para 18 [0.938]
**Points rejected by CiteProof:** The Supreme Court has considered a case where the mercy petition was received and took two years and three months to be disposed of, and found that the delay w…; The Supreme Court has ruled that an argument regarding a delay of more than 10 years in the pendency of a mercy petition cannot be sustained unless the petitio…
**Counterpoint objections:** The Supreme Court has considered a case where the mercy petition was received and took two years and three months to be disposed of, and found that the delay w…; The Supreme Court has ruled that an argument regarding a delay of more than 10 years in the pendency of a mercy petition cannot be sustained unless the petitio…
**Notes:** repairs 2 · risk high

### H10 · law_found Y · law_cited Y · case_found n · case_cited n · key n · points 5 · off-topic 0 · 45 s

**Question:** Is a law that makes the death penalty compulsory for an offence valid?

**Answer:**

> SHORT ANSWER
> A law that makes the death penalty compulsory is invalid because it takes away the court's discretion. Such a law may not be used at all.
>
> DETAILS
> 1. Death Penalty in India: The Indian Constitution does not stop the death penalty. The law may allow it as a punishment. It is up to the court to decide if it is used.
> 2. A law that restricts the court's discretion in imposing the death penalty is inconsistent with the Constitution.
> 3. Death Penalty Guidelines: The Supreme Court of India says the death penalty is allowed, but only if the guidelines from the Bachan Singh case are followed. These guidelines help decide when the death penalty is necessary. The court must follow these rules when giving a death sentence.
> 4. Death Penalty and Constitution: A law that requires a death penalty without letting judges decide is against the Constitution. This law breaks the basic rule that courts can check if laws are fair. Such a law may not be used at all.
>
> IMPORTANT
> - I may not have matched your situation exactly, so check this carefully.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** THE FOURTH SCHEDULE [0.251]; The Extradition Act, 1962, section 34C [0.205]; The Geneva Conventions Act, 1960 [0.163]
**Judgments found (top 3):** BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.876]; BACHAN SINGH ETC. ETC. v. STATE OF PUNJAB ETC. ETC. | 1980 INSC 120 | para None [0.857]; STATE OF PUNJAB v. DALBIR SINGH | 2012 INSC 66 | para 8 [0.972]
**Points rejected by CiteProof:** As of 30th May 1979, several countries have abolished the death penalty for all offences, according to the Addendum to the Report of the Amnesty International …
**Counterpoint objections:** As of 30th May 1979, several countries have abolished the death penalty for all offences, according to the Addendum to the Report of the Amnesty International …
**Notes:** repairs 2 · risk high

### H11 · law_found n · law_cited n · case_found Y · case_cited Y · key Y · points 4 · off-topic 1 · 51 s

**Question:** Who decides child custody after divorce and what matters most?

**Answer:**

> SHORT ANSWER
> The district court decides child custody based on the child's welfare and best interests. The child's welfare is the most important factor.
>
> DETAILS
> 1. The welfare and best interests of the child are the paramount consideration for the district court when making an order for custody.
> 2. Courts are not bound by the mere legal right of the parent or guardian when deciding child custody cases.
> 3. The welfare of the child is the most important factor in custody decisions.
>
> IMPORTANT
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Prohibition of Child Marriage Act, 2006, section 5 [0.736]; The Protection of Children from Sexual Offences Rules, 2012 [0.319]; The Special Marriage Act, 1954, section 38 [0.231]
**Judgments found (top 3):** TEJASWINI GAUD AND ORS. v. SHEKHAR JAGDISH PRASAD TEWARI AND OTHERS | 2019 INSC 630 | para 26 [0.95]; YASHITA SAHU v. STATE OF RAJASTHAN & ORS. | 2020 INSC 58 | para 5 [0.947]; KIRAN RAJU PENUMACHA v. TEJUSWINI CHOWDHURY | 2025 INSC 358 | para 15 [0.94]
**Off-topic Acts cited:** ["The Prohibition of Child Marriage Act, 2006, section 5"]
**Points rejected by CiteProof:** Child custody decisions are based on the sole and predominant criterion of what would best serve the interest and welfare of the child, not on the legal rights…
**Counterpoint objections:** The district court is responsible for making an appropriate order for the custody of children born of child marriages. (it is for a different kind of person or…
**Laws set aside (date rule):** The Divorce Act, 1869, s. 43: applies only to Christians (your question does not say this applies to you); The Divorce Act, 1869, s. 41: applies only to Christians (your question does not say this applies to you); The Parsi Marriage and Divorce Act, 1936, s. 49: applies only to Parsis (your question does not say this applies to you)
**Notes:** repairs 2 · risk high

### H12 · law_found Y · law_cited Y · case_found Y · case_cited n · key Y · points 3 · off-topic 0 · 46 s

**Question:** mujhe police ne bina warrant pakda, kya ye sahi hai?

**Answer:**

> SHORT ANSWER
> You may be arrested without a warrant if you commit a cognizable offence in the officer's presence or if the officer is satisfied that the arrest is necessary to prevent further offences.
>
> DETAILS
> 1. Arrest Without Warrant: A police officer may arrest a person without a warrant if they commit a cognizable offence in their presence.
> 2. A police officer may arrest a person without a warrant if they are satisfied that the arrest is necessary to prevent further offences.
>
> IMPORTANT
> - There are conditions and exceptions. A lawyer can tell you whether any applies to you.
> - The law may have changed since, so confirm it before you act.
> - This is general information, not legal advice.

**Laws found (top 3):** The Bharatiya Nagarik Suraksha Sanhita, 2023, section 35 [1.023]; The Bharatiya Nagarik Suraksha Sanhita, 2023, section 55 [0.971]; The Indian Forest Act, 1927, section 64 [0.957]
**Judgments found (top 3):** TOFAN SINGH v. STATE OF TAMIL NADU | 2020 INSC 620 | para 14 [0.91]; KASIREDDY UPENDER REDDY v. STATE OF ANDHRA PRADESH AND ORS. | 2025 INSC 768 | para 11 [0.986]; SATENDER KUMAR ANTIL v. CENTRAL BUREAU OF INVESTIGATION | 2026 INSC 115 | para 17 [0.972]
**Points rejected by CiteProof:** Under the Cantonments Act, 2006, a police officer in a cantonment may arrest a person without a warrant if they are committing a breach of the Act specified in…; The Supreme Court judgment states that the BNSS, 2023, Section 35 corresponds to the CrPC, 1973, Section 41, which lists cases where a police officer may arres…
**Counterpoint objections:** Under the BNSS, 2023, an arrest without a warrant is not allowed for an offence punishable with less than three years of imprisonment if the person is infirm o…
**Laws set aside (date rule):** The Madras District Police Act, 1859, s. 22: applies only in or about: Andhra Pradesh, Karnataka, Kerala, Tamil Nadu (y…; The Delhi Police Act, 1978, s. 78: applies only in or about: Delhi (you have not said you are there)
**Notes:** repairs 2 · risk high

