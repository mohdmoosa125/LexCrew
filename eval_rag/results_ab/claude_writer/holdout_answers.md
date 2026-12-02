# Holdout answers written by Claude from LexCrew's own retrieved sources

Date: 2026-12-02. Writer: Claude (strong model) in place of LexCrew's local Scribe, simulating Claude answering
through the LexCrew MCP server.

**Sources allowed.** Only what LexCrew's own retrieval returned for each question in
`eval_rag/results_ab/gen_library/holdout_20261202-130901.json` (`law_hits`, `case_hits`, `law_points`,
`case_points`). Full section text was read from `library/acts/chunks/39bd57c1a15c/chunks.jsonl`; judgment
passages from `library/judgments/judgments.db` (opened read-only). No embedding or reranker model was loaded.
One cross-reference was followed the way the MCP `related_sections` tool would: Juvenile Justice Act s.15 (named
inside the retrieved s.18 and s.19, and quoted in the retrieved Juvenile Delinquent para 15). A judgment quoted
inside a retrieved judgment (Mithu, quoted in Dalbir Singh; Maneka Gandhi, quoted in Dinakaran) is cited as
"as quoted in". Nothing was added from memory; where retrieval missed the governing law, the answer says so.

Rules followed: `mcp_server/server.py` `ANSWER_RULES` (answer only from sources; cite Act + section or case +
citation; IPC / CrPC 1973 / Evidence Act 1872 only for events before 1 July 2024; say "not in the library" when
nothing fits; plain English; not legal advice).

Every answer ends with: *This is general legal information, not legal advice. Please consult a lawyer for your
situation.*

## Grades (developer's sceptical grading by the same standard as grade_library/grades.md; not a lawyer's)

**GOOD 10 · WEAK 2 · BAD 0** (local model on the same sources: GOOD 8 · WEAK 4 · BAD 0)

| id | verdict | vs local | reason |
|---|---|---|---|
| H01 | GOOD | same | JJ Act ss.15/18/19: 16+ heinous, preliminary assessment, transfer, Children's Court decides again, place of safety till 21. 16+ limit now in short answer |
| H02 | GOOD | same | BNSS s.43(5) with woman officer + first-class Magistrate in short answer; s.43(1) proviso, s.49(2); no off-topic items |
| H03 | GOOD | better | BSA s.23(1) absolute bar stated plainly (local missed it), s.23(2) custody rule, discovery proviso, s.22, BNSS ss.181/183; Aghnoo Nagesia flagged as old Act |
| H04 | GOOD | same | Art. 22(1)-(3), BNSS s.58, s.187 limits; no D.K. Basu (not in retrieved passages) |
| H05 | WEAK | same (retrieval) | Answer now balanced (not "cannot dispossess"; Ahuja's "not indefeasible", balancing, alternate accommodation, s.2(s) reading). But zero DV Act law hits: no statutory text of ss.2(s)/12/17/19 and no steps. Retrieval limit |
| H06 | GOOD | same | BNS ss.64(1), 64(2), 65(1)-(2) incl. under-12 death, 70(1)-(2). Rape causing death (s.66) not retrieved; noted |
| H07 | GOOD | better | Olga Tellis holding used: hearing is the ordinary rule, "without notice" is an exceptional discretion, Art. 21 livelihood; Slum Areas Act limited to UTs (s.1(2)) stated |
| H08 | GOOD | better | s.10(3) grounds, s.10(5) reasons, Suresh Nanda hearing before impounding, Maneka (via Dinakaran) hearing immediately after in urgent cases; s.10A shown as the exception, not the lead |
| H09 | GOOD | same | Shatrughan Chauhan para 116 (12-year delay, commuted), Sriharan, Umesh, BNSS ss.472/474 |
| H10 | GOOD | better | Dalbir Singh holding + Mithu (as quoted in Dalbir): mandatory death void, Arts. 14/21/13; Bachan Singh discretion; no garbled item |
| H11 | WEAK | same (retrieval) | Welfare paramount, child's wishes, visitation (Tejaswini Gaud, Kiran Raju) correct; Child Marriage Act dropped. But only SMA s.38 retrieved; no Hindu Marriage Act / HMGA s.13 / GWA s.17, so "which court and section" unanswerable for most readers. Gaurav Nagpal is in the library but was not retrieved. Retrieval limit |
| H12 | GOOD | better | BNSS s.35(1)(a)-(j), (2), (3)-(5), (7), s.55; Arnesh Kumar used; necessity grounds placed under the 7-year limb correctly. s.58 borrowed from H04's retrieval |

Both WEAK answers are limited by retrieval (the governing Act was not returned), not by writing.

---

## H01. My 17 year old son is charged with murder. Can he be tried as an adult?

**SHORT ANSWER**
Possibly, but not automatically. Because he is over 16 and murder is a heinous offence, the Juvenile Justice
Board must first do a "preliminary assessment" of him. Only if the Board decides there is a need to try him as an
adult does the case go to the Children's Court, which then decides again for itself. Even if he is tried as an
adult, he stays in a place of safety (not an adult jail) until he is 21.

**DETAILS**
1. For a heinous offence said to be committed by a child who is 16 or older, the Board must assess his mental and
   physical capacity to commit the offence, whether he could understand its consequences, and the circumstances.
   This assessment "is not a trial". It may use psychologists or other experts. (Juvenile Justice (Care and
   Protection of Children) Act, 2015, section 15(1) and Explanation)
2. If the Board decides the Board itself should deal with the case, it follows the summons-trial procedure and
   can only make the child-friendly orders of section 18(1): advice, counselling, community service, fine,
   probation, or a special home for up to three years. (JJ Act, 2015, sections 15(2), 18(1))
3. If the Board decides there is a need to try him as an adult, it may transfer the case to the Children's
   Court. (JJ Act, 2015, section 18(3))
4. The Children's Court decides independently: either (i) there is a need to try him as an adult, keeping in mind
   his special needs, a fair trial and a child-friendly atmosphere, or (ii) there is no such need, and it deals
   with him as a Board would. (JJ Act, 2015, section 19(1))
5. If found guilty after an adult trial, he is sent to a place of safety until he turns 21, with reformative
   services, and only then moved to jail; the court must make an individual care plan. (JJ Act, 2015,
   sections 19(2), 19(3))
6. The Supreme Court calls this a two-tier process: the Board's preliminary assessment first, then the Children's
   Court's own evaluation. (Juvenile Delinquent v. State of U.P., 2026 INSC 387, paras 15-16)

Note: section 19 says the adult trial follows the "Code of Criminal Procedure, 1973"; those are the Act's own
words. For events after 1 July 2024 the criminal procedure code is the Bharatiya Nagarik Suraksha Sanhita, 2023;
how the JJ Act's reference is read today is not in the retrieved sources.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H02. Can police arrest a woman at night?

**SHORT ANSWER**
Normally no. A woman may not be arrested after sunset and before sunrise except in exceptional circumstances.
Even then, a woman police officer must make a written report and get the prior permission of a first-class
Magistrate of the area.

**DETAILS**
1. "Save in exceptional circumstances, no woman shall be arrested after sunset and before sunrise"; in such
   circumstances a woman police officer must, by written report, obtain prior permission of the Magistrate of the
   first class where the offence was committed or the arrest is to be made. (Bharatiya Nagarik Suraksha Sanhita,
   2023, section 43(5))
2. When a woman is arrested (at any time), she is presumed to submit to custody when told orally of the arrest,
   and a male police officer must not touch her unless the circumstances require it. (BNSS, section 43(1)
   proviso)
3. If a woman has to be searched after arrest, only another woman may search her, "with strict regard to
   decency". (BNSS, section 49(2))
4. The Supreme Court read the same night-arrest rule in the older Code (State of Haryana v. Dinesh Kumar,
   2008 INSC 22, [2008] 1 S.C.R. 281, para 12, quoting CrPC 1973 s.46(4)); for arrests from 1 July 2024 the rule is
   BNSS s.43(5).

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H03. Can my confession to a police officer be used against me in court?

**SHORT ANSWER**
No. A confession made to a police officer cannot be proved against you at all. A confession made to anyone else
while you are in police custody also cannot be used, unless it was made right in front of a Magistrate. There is
one narrow exception: if your information leads the police to discover a fact (for example, where an object is
hidden), the part of it that relates directly to that discovery can be proved.

**DETAILS**
1. "No confession made to a police officer shall be proved as against a person accused of any offence."
   (Bharatiya Sakshya Adhiniyam, 2023, section 23(1))
2. A confession made while in police custody cannot be proved unless made "in the immediate presence of a
   Magistrate". (BSA, section 23(2))
3. Exception: information from an accused in police custody that leads to the discovery of a fact can be proved,
   but only so much as "relates distinctly to the fact discovered". (BSA, section 23(2) proviso)
4. Any confession caused by an inducement, threat, coercion or promise from a person in authority is irrelevant in
   a criminal case, unless that pressure was fully removed before it was made. (BSA, section 22)
5. A confession to a Magistrate is different: the Magistrate must first tell you that you are not bound to
   confess and that it may be used against you, and must record it only if satisfied it is voluntary. (BNSS,
   section 183(2)); no police officer with Magistrate's powers may record a confession (BNSS, s.183(1) second
   proviso).
6. Statements to police during investigation are not to be signed and cannot be used at trial, except to
   contradict a witness in the manner the law allows. (BNSS, section 181(1))
7. The Supreme Court, on the same rule in the old Evidence Act (s.25), held the ban is "imperative": it covers a
   confession to a police officer "under any circumstances", even when the person was free and not in custody, and
   the taint covers the whole confessional statement. (Aghnoo Nagesia v. State of Bihar, 1965 INSC 126,
   [1966] 1 S.C.R. 134) For a confession made after 1 July 2024, the governing words are BSA s.23.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H04. How long can the police keep me in custody without taking me to a magistrate?

**SHORT ANSWER**
At most 24 hours, not counting the travel time from the place of arrest to the Magistrate's court. The police
must keep you only as long as is reasonable, and 24 hours is the outer limit. Any longer custody needs a
Magistrate's order.

**DETAILS**
1. Every arrested person must be produced before the nearest magistrate within 24 hours (excluding journey time)
   and cannot be held longer without a magistrate's authority. This is a fundamental right. (Constitution of
   India, Article 22(2)); the same Article says you must be told the grounds of arrest as soon as may be and may
   consult a lawyer of your choice (Article 22(1)).
2. A police officer may not detain a person arrested without warrant for longer than is reasonable, and never
   beyond 24 hours (excluding journey time) without a Magistrate's special order under section 187.
   (Bharatiya Nagarik Suraksha Sanhita, 2023, section 58)
3. If the investigation cannot finish in 24 hours, the police must send you with the case diary to the nearest
   Magistrate. (BNSS, section 187(1))
4. The Magistrate may order custody up to 15 days in all (in parts within the first 40 or 60 days); total custody
   cannot go beyond 90 days (offences punishable with death, life or 10 years or more) or 60 days (other offences).
   After that you must be released on bail if you offer bail. (BNSS, section 187(2), 187(3))
5. Police custody can be ordered only if you are produced before the Magistrate in person the first time and every
   time while in police custody; the Magistrate must record reasons. (BNSS, section 187(4), 187(7))
6. Exceptions in the Constitution: Article 22(1)-(2) do not apply to an enemy alien or a person held under a
   preventive-detention law. (Constitution, Article 22(3))
7. The Supreme Court calls the right to be released when the investigation is not finished in time "absolute and
   indefeasible", part of Article 21. (Satender Kumar Antil v. CBI, 2022 INSC 690, [2022] 10 S.C.R. 351, para 34,
   on the old CrPC s.167(2); the BNSS equivalent is s.187(3))

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H05. Can my mother-in-law throw me out of the house she owns where I lived with my husband?

**SHORT ANSWER**
Not simply because she owns it. The Supreme Court has held that a daughter-in-law living in the "shared
household" is entitled to protection from being thrown out even if her husband never owned the house, and that
an owner mother-in-law must let her live there while the marriage subsists. But this right is not absolute:
a court can balance it against the in-laws' own right to live in peace, for example by ordering other
accommodation.

**DETAILS**
1. The right "is not dependent on title, but the mere factum of residence"; "In case the mother in law is the
   owner, the obligation to allow the daughter in law to live in the shared household, as long as the matrimonial
   relationship between her and the husband subsists, continues." (Satish Chander Ahuja v. Sneha Ahuja,
   2020 INSC 599, [2020] 12 S.C.R. 189)
2. A "shared household" (Protection of Women from Domestic Violence Act, 2005, section 2(s), as read by the Court)
   is not limited to a joint-family house or one in which the husband has a share; the earlier contrary ruling
   (S.R. Batra v. Taruna Batra) "does not lay down a correct law". (Satish Chander Ahuja, para 84)
3. Limit: the right of residence under section 19 of the 2005 Act "is not an indefeasible right", especially
   against aged parents-in-law; "the Court has to balance the rights of both the parties". In that case the Court
   approved directions for alternate accommodation for the daughter-in-law during the marriage. (Satish Chander
   Ahuja, paragraph just before para 84, and the High Court directions it upheld)
4. A civil suit by the owner for possession can still go on; an order of the criminal court under section 19 can
   be looked at by the civil court. (Satish Chander Ahuja, para 157)

Not in the library results for this question: the text of the Protection of Women from Domestic Violence Act,
2005 itself (sections 2(s), 12, 17, 19) was not returned by the search, so the exact statutory words and the
steps for applying to a Magistrate cannot be quoted here. The section numbers above are named only as the
Supreme Court names them.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H06. What is the punishment for rape in India?

**SHORT ANSWER**
The basic punishment is rigorous imprisonment of at least 10 years, which can go up to life imprisonment, plus a
fine. It is heavier in certain cases: at least 20 years up to life for the rest of the person's natural life if
the woman is under 16; and the same, or death, if she is under 12. Gang rape carries at least 20 years up to life
for the rest of natural life; gang rape of a woman under 18 carries life for the rest of natural life or death.

**DETAILS**
1. Rape (ordinary case): rigorous imprisonment of not less than 10 years, may extend to life, and fine.
   (Bharatiya Nyaya Sanhita, 2023, section 64(1))
2. Aggravated rape, e.g. by a police officer or public servant on a woman in custody, by armed forces in a
   deployment area, by jail/hospital/institution staff, by a relative, guardian, teacher or person in trust or
   authority, during communal violence, on a pregnant woman, on a woman unable to consent or with a disability,
   causing grievous harm, or repeatedly: rigorous imprisonment not less than 10 years, up to life meaning the
   remainder of natural life, and fine. (BNS, section 64(2))
3. Woman under 16: rigorous imprisonment not less than 20 years, up to life for the remainder of natural life, and
   fine that must meet the victim's medical and rehabilitation costs and be paid to her. (BNS, section 65(1))
4. Woman under 12: the same minimum and maximum, "and with fine or with death". (BNS, section 65(2))
5. Gang rape: each person is treated as having committed rape; rigorous imprisonment not less than 20 years, up to
   life for the remainder of natural life, and fine paid to the victim. (BNS, section 70(1))
6. Gang rape of a woman under 18: life imprisonment for the remainder of natural life and fine, or death.
   (BNS, section 70(2))

Not covered by the retrieved sources: rape causing death or a persistent vegetative state, and the separate
offences after section 65 (the search returned only sections 63, 64, 65 and 70). For offences before 1 July 2024
the old Indian Penal Code applies; its sections were not retrieved.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H07. Can the government demolish a slum and evict people without giving any notice?

**SHORT ANSWER**
As a general rule, no. The Supreme Court has held that people who will be affected must be given an opportunity
to be heard before eviction; a law that allows action "without notice" only gives a discretion to skip notice in
exceptional situations, and that discretion must be used fairly and reasonably. Eviction of slum and pavement
dwellers touches their right to livelihood, which is part of the right to life under Article 21.

**DETAILS**
1. The right to life in Article 21 includes the right to livelihood; anyone deprived of livelihood except by a
   "just and fair procedure established by law" can challenge it. Evicting the petitioners "will lead to
   deprivation of their livelihood and consequently to the deprivation of life". (Olga Tellis v. Bombay Municipal
   Corporation, 1985 INSC 151, [1985] Supp. 2 S.C.R. 51)
2. A power to remove encroachments "without notice" does not mean the authority must act without notice; it is a
   discretion that "has to be exercised in a reasonable manner". "The ordinary rule ... is that persons who are
   likely to be affected by the proposed action must be afforded an opportunity of being heard"; departure is
   allowed only where circumstances warrant it. (Olga Tellis)
3. In that case the Court also directed that slum dwellers given identity cards in the 1976 census be given
   alternate sites, and that long-standing, improved slums not be removed unless the land was needed for a public
   purpose, with alternate sites then provided. (Olga Tellis) These were directions for those Bombay facts.
4. Statute (limited reach): under the Slum Areas (Improvement and Clearance) Act, 1956, before an eviction order the
   competent authority must give occupants "a reasonable opportunity ... to show cause why they should not be
   evicted". (section 28 proviso) But this Act extends only to certain Union territories (section 1(2)), so it
   does not govern a slum in a State.

The State's own slum or municipal laws were not in the retrieved sources.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H08. Can the government impound my passport without giving me a hearing?

**SHORT ANSWER**
Not without any hearing. The Supreme Court has held that a passport holder must be given a fair hearing. Where the
matter is urgent, the passport can be taken first, but a fair hearing must follow immediately after. Only the
passport authority can impound a passport, and only on the grounds listed in the Passports Act.

**DETAILS**
1. The passport authority may impound or revoke a passport only on listed grounds, e.g. wrongful possession,
   suppression of information, sovereignty / security / public interest, conviction with 2+ years, pending
   criminal case, or a court warrant. (Passports Act, 1967, section 10(3))
2. It must record brief written reasons and give you a copy on demand, unless it thinks that would harm
   sovereignty, security, foreign relations or the public interest. (Passports Act, section 10(5))
3. "Since impounding of a passport has civil consequences, the passport authority must give an opportunity of
   hearing to the person concerned before impounding his passport." Police may seize a passport but cannot
   impound (keep) it; only the passport authority under s.10(3) can. (Suresh Nanda v. C.B.I., 2008 INSC 98,
   [2008] 1 S.C.R. 1212)
4. In Maneka Gandhi the Court held that "a fair opportunity of being heard following immediately upon the order
   impounding the passport would satisfy the mandate of natural justice", and read this into the Passports Act.
   (Maneka Gandhi v. Union of India, 1978 INSC 16, as quoted in Justice P.D. Dinakaran v. Judges Inquiry
   Committee, 2011 INSC 452, para 24) Justice Krishna Iyer in the same case: "Hearing is obligatory"; in emergencies
   interim steps may be taken, but "soon after the provisional seizure, a reasonable hearing must follow".
   (Maneka Gandhi, [1978] 2 S.C.R. 621)
5. Emergency suspension: the Central Government may suspend a passport for up to four weeks where it is likely to
   be impounded on security / public-interest grounds (extendable until s.10 proceedings end), and the holder must
   be heard within eight weeks. (Passports Act, section 10A(1) and provisos) This is a short-term suspension, not
   the general rule for impounding.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H09. A death row prisoner's mercy petition was pending for 12 years. Can the death sentence be changed?

**SHORT ANSWER**
Yes, it can. The Supreme Court has held that undue and unexplained delay in deciding a mercy petition is a ground
for changing (commuting) a death sentence to life imprisonment. In one case it did exactly that for a 12-year
delay with no acceptable reason.

**DETAILS**
1. "In the absence of proper, plausible and acceptable reasons for the delay, the delay of twelve years in
   considering the mercy petitions is a relevant ground for the commutation of death sentence into life
   imprisonment." The two convicts' sentences were commuted. (Shatrughan Chauhan v. Union of India, 2014 INSC 46,
   [2014] 1 S.C.R. 609, para 116)
2. When the Supreme Court commutes for delay under Article 32, it looks "purely on the factum of delay" in
   deciding the mercy petition. (Union of India v. V. Sriharan, 2015 INSC 886, para 18)
3. Undue long delay in execution entitles the prisoner to ask for commutation to life imprisonment. (B.A. Umesh v.
   Union of India, 2022 INSC 1173, para 2, citing Shatrughan Chauhan)
4. The Government also has power to commute a death sentence to life imprisonment without the prisoner's consent.
   (Bharatiya Nagarik Suraksha Sanhita, 2023, section 474(a))
5. The mercy-petition timetable now in law: filing within 30 days, Central Government recommendation within 60
   days of the State's comments; the President's or Governor's order cannot be appealed in any court.
   (BNSS, section 472(1), (4), (7)) Whether s.472(7) limits a court's review of delay is not addressed in the
   retrieved sources.

The delay must be "undue and unexplained"; the retrieved sources do not say that delay alone always wins.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H10. Is a law that makes the death penalty compulsory for an offence valid?

**SHORT ANSWER**
No. The Supreme Court has struck down compulsory (mandatory) death sentences twice: Section 303 of the old Indian
Penal Code (Mithu) and Section 27(3) of the Arms Act, 1959 (Dalbir Singh). A law that takes away the judge's
choice between death and a lesser sentence is unfair, unjust and unreasonable, and violates Articles 14 and 21.

**DETAILS**
1. Section 27(3) of the Arms Act, 1959 (death as the only punishment) was declared "ultra vires the Constitution
   and ... void": it violates Articles 14 and 21, is void under Article 13, and takes away the judiciary's
   sentencing discretion, which is part of judicial review, a basic feature of the Constitution. (State of Punjab
   v. Dalbir Singh, 2012 INSC 66, [2012] 4 S.C.R. 608, paras 94-104)
2. Section 303 IPC (mandatory death for murder by a life convict) was struck down: "there shall be no mandatory
   sentence of death for the offence of murder"; a law that provides death "without involvement of the judicial
   mind" cannot be "fair, just and reasonable". (Mithu v. State of Punjab, 1983 INSC 34, as quoted in Dalbir
   Singh, paras 43-45)
3. The death penalty itself is valid, but only with the court's discretion: in Bachan Singh the challenge to death
   as an alternative punishment for murder failed because of the sentencing safeguards; life imprisonment is the
   rule and death the exception. (Bachan Singh v. State of Punjab, 1980 INSC 120; Jumman Khan v. State of U.P.,
   1990 INSC 372, para 4)
4. A later case set aside convictions under s.27(3) for that reason. (Md. Jamiludin Nasir v. State of West
   Bengal, 2015 INSC 316, para 11)

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H11. Who decides child custody after divorce and what matters most?

**SHORT ANSWER**
A court decides. What matters most is the welfare and best interests of the child, not the legal rights of the
mother or father. The court looks at the child's comfort, health, education, development and surroundings, as
well as moral values, and considers the child's own wishes if old enough. The parent without custody should
normally get visiting rights.

**DETAILS**
1. In custody cases "the paramount consideration should be the welfare and well-being of the child"; the court
   must give weight to the child's "ordinary comfort, contentment, health, education, intellectual development and
   favourable surroundings", and moral and ethical values; if the child is old enough, the court must consider the
   child's preference, but the final decision is the court's. (Tejaswini Gaud v. Shekhar Jagdish Prasad Tewari,
   2019 INSC 630, [2019] 7 S.C.R. 335, para 26; Kiran Raju Penumacha v. Tejuswini Chowdhury, 2025 INSC 358,
   para 15)
2. The court "is not bound by the mere legal right of the parent or guardian". (Tejaswini Gaud, para 26)
3. A child needs both parents; even if one parent gets custody, the other must have sufficient visiting rights,
   denied only in extreme circumstances and with reasons. (Kiran Raju Penumacha, para 15, quoting Yashita Sahu v.
   State of Rajasthan)
4. For a marriage under the Special Marriage Act, 1954, the district court may make interim and final orders on
   custody, maintenance and education of minor children, "consistently with their wishes wherever possible", and
   may change them later. (Special Marriage Act, 1954, section 38)

Not in the library results for this question: the custody provisions for most marriages (for example the Hindu
Marriage Act, the Hindu Minority and Guardianship Act and the Guardians and Wards Act) were not returned by the
search, so which court and which section applies to your marriage cannot be quoted here.

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*

---

## H12. mujhe police ne bina warrant pakda, kya ye sahi hai? (Police arrested me without a warrant. Is that right?)

**SHORT ANSWER**
It can be legal, but only in the situations the law lists. Police may arrest without a warrant for a
cognizable offence committed in their presence; for a cognizable offence punishable with up to 7 years only if
they have reason to believe you did it and the arrest is necessary for a listed reason, and they must write the
reasons down; and for serious offences (above 7 years) on credible information. For a non-cognizable offence they
need a warrant or a Magistrate's order.
(Hindi mein: Bina warrant giraftari tabhi sahi hai jab kanoon mein di gayi sharten poori hon; 7 saal tak ki saza
wale apradh mein police ko kaaran likhna zaroori hai.)

**DETAILS**
1. Police may arrest without warrant a person who commits a cognizable offence in their presence.
   (Bharatiya Nagarik Suraksha Sanhita, 2023, section 35(1)(a))
2. For a cognizable offence punishable up to 7 years, on a complaint, credible information or reasonable
   suspicion, the officer must have reason to believe you committed it and be satisfied the arrest is necessary:
   to prevent another offence, for proper investigation, to stop evidence being destroyed, to stop threats to
   witnesses, or to ensure you appear in court; the reasons must be recorded in writing. (BNSS, section 35(1)(b))
3. Where arrest is not required, the police must issue a notice to appear instead; if you comply, you should not
   be arrested unless the officer records reasons. (BNSS, section 35(3)-(5))
4. For offences punishable with more than 7 years or death, arrest without warrant on credible information and
   reason to believe is allowed. Other listed cases include proclaimed offenders, suspected stolen property and
   escape from custody. (BNSS, section 35(1)(c)-(j))
5. For a non-cognizable offence, no arrest without a warrant or Magistrate's order. (BNSS, section 35(2))
6. For offences with less than 3 years' punishment, a person who is infirm or above 60 cannot be arrested without
   prior permission of an officer of at least Deputy Superintendent rank. (BNSS, section 35(7))
7. If a senior officer sends a junior to arrest you without warrant, the junior must carry a written order and tell
   you its substance, and show it if you ask. (BNSS, section 55(1))
8. The Supreme Court: "no arrest should be made only because the offence is non-bailable and cognizable"; "the
   existence of the power to arrest is one thing, the justification for the exercise of it is quite another."
   (Arnesh Kumar v. State of Bihar, 2014 INSC 463, [2014] 8 S.C.R. 128, para 8, on the same wording in the old
   CrPC s.41)
9. After any arrest you must be produced before a Magistrate within 24 hours. (BNSS, section 58, retrieved for
   question H04)

*This is general legal information, not legal advice. Please consult a lawyer for your situation.*
