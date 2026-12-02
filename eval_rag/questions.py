"""Scenario questions with the law and the leading Supreme Court judgments a correct answer rests on.

law:   (part of the Act's title, [acceptable section numbers])  - any one cited counts as a hit
cases: regular expressions on judgment titles                    - any one cited counts as a hit
key:   a regular expression a correct answer should match (checked on the final written answer)
allow: other Acts that are fair to cite for this question (anything else cited counts as off-topic)
reply: what the test person says if Nexus asks a follow-up question

Written from Indian law as of 2026 (BNS / BNSS / BSA in force from 1 July 2024). The expected judgments
were checked to be in the judgment library before the test was run. Labels are the developer's, not a lawyer's.
DEV is used while fixing; HOLDOUT is only run at the end, to see whether the fixes generalise.
"""
BNS, BNSS, BSA = "Bharatiya Nyaya Sanhita", "Bharatiya Nagarik Suraksha Sanhita", "Bharatiya Sakshya"
CONST, IT, RTI = "Constitution of India", "Information Technology", "Right to Information"

DEV = [
    {"id": "D01", "q": "When can a court give the death penalty for murder?",
     "law": [(BNS, ["103"]), (BNSS, ["393"])], "cases": [r"BACHAN SINGH", r"MACHHI SINGH", r"BARIYAR"],
     "key": r"rarest|special reasons|life imprisonment", "allow": []},
    {"id": "D02", "q": "Police arrested my son yesterday and did not tell him why. Is that allowed?",
     "law": [(BNSS, ["47", "48"])], "cases": [r"D\.?\s?K\.?\s?BASU", r"PANKAJ BANSAL", r"PURKAYASTHA"],
     "key": r"grounds|reason", "allow": []},
    {"id": "D03", "q": "My wife filed a dowry harassment case against me. Will the police arrest me straight away?",
     "law": [(BNSS, ["35"]), (BNS, ["85", "86"])], "cases": [r"ARNESH KUMAR", r"SATENDER KUMAR ANTIL"],
     "key": r"notice|appear|necessary|not.{0,20}automatic", "allow": ["Dowry Prohibition"]},
    {"id": "D04", "q": "I fear I will be arrested in a cheating case. Can I get anticipatory bail and how long does it last?",
     "law": [(BNSS, ["482"])], "cases": [r"SUSHILA AGGARWAL", r"SIBBIA"], "key": r"anticipatory|before arrest|direct", "allow": [BNS]},
    {"id": "D05", "q": "My brother was arrested 100 days ago and the police still have not filed the chargesheet. Can he get bail?",
     "law": [(BNSS, ["187"])], "cases": [r"BIKRAMJIT", r"M\. RAVINDRAN", r"RAKESH KUMAR PAUL"],
     "key": r"sixty|ninety|60|90|default|released on bail", "allow": []},
    {"id": "D06", "q": "A cheque I gave to a supplier bounced. What punishment can I face and can the court order compensation?",
     "law": [("Negotiable Instruments", ["138", "143A", "142"])], "cases": [r"DAMODAR", r"DASHRATH", r"MEERS|MEETERS"],
     "key": r"two years|twice|compensation", "allow": [BNSS]},
    {"id": "D07", "q": "My manager keeps sexually harassing me at the office. What can I do?",
     "law": [("Sexual Harassment of Women at Workplace", ["4", "9", "2", "3"])], "cases": [r"VISHAKA", r"AUREliano|AURELIANO"],
     "key": r"Internal Committee|complaint|three months", "allow": [BNS]},
    {"id": "D08", "q": "My husband said talaq three times on the phone. Is our marriage over?",
     "law": [("Muslim Women (Protection of Rights on Marriage)", ["3", "4"])], "cases": [r"SHAYARA BANO"],
     "key": r"void|illegal|three years|not.{0,15}valid", "allow": []},
    {"id": "D09", "q": "I am a divorced Muslim woman. Can I claim maintenance from my former husband?",
     "law": [(BNSS, ["144"]), ("Muslim Women (Protection of Rights On Divorce)", ["3"])],
     "cases": [r"DANIAL LATIFI", r"ABDUL SAMAD", r"SHAH BANO"], "key": r"maintenance|provision", "allow": []},
    {"id": "D10", "q": "My father died in 2010. Do I, as a daughter, get a share in our Hindu joint family property?",
     "law": [("Hindu Succession", ["6"])], "cases": [r"VINEETA SHARMA"], "key": r"coparcener|by birth|same rights", "allow": []},
    {"id": "D11", "q": "I lived with my partner for five years without marriage and he beats me. Can I get protection under the law?",
     "law": [("Protection of Women from Domestic Violence", ["2", "12", "18", "19", "20"])],
     "cases": [r"VELUSAMY", r"INDRA SARMA"], "key": r"nature of marriage|domestic relationship|protection order", "allow": []},
    {"id": "D12", "q": "Can a person be convicted only on the basis of a dying declaration?",
     "law": [(BSA, ["26"])], "cases": [r"^LAXMAN v", r"ATBIR", r"dying"], "key": r"dying declaration", "allow": []},
    {"id": "D13", "q": "The police refused to register my FIR for theft of my bike. What can I do?",
     "law": [(BNSS, ["173", "175"])], "cases": [r"LALITA KUMARI"], "key": r"register|Superintendent|Magistrate", "allow": [BNS]},
    {"id": "D14", "q": "Is privacy a fundamental right in India?",
     "law": [], "cases": [r"PUTTASWAMY"], "key": r"fundamental right|Article 21|life and personal liberty", "allow": []},
    {"id": "D15", "q": "Is adultery still a crime in India?",
     "law": [], "cases": [r"JOSEPH SHINE"], "key": r"not.{0,20}(crime|offence)|struck down|unconstitutional", "allow": [BNS]},
    {"id": "D16", "q": "Is a consensual relationship between two adult men a crime in India?",
     "law": [], "cases": [r"NAVTEJ"], "key": r"not.{0,20}(crime|offence)|consensual|decriminal", "allow": [BNS]},
    {"id": "D17", "q": "Can a terminally ill person make a living will to refuse life support?",
     "law": [], "cases": [r"COMMON CAUSE", r"ARUNA"], "key": r"advance directive|living will|passive euthanasia", "allow": []},
    {"id": "D18", "q": "My brother died in police custody. Can our family get compensation?",
     "law": [], "cases": [r"NILABATI", r"D\.?\s?K\.?\s?BASU"], "key": r"compensation", "allow": [BNSS, BNS]},
    {"id": "D19", "q": "My uncle is accused in a criminal case and cannot afford a lawyer. Must the State give him one?",
     "law": [(BNSS, ["341"])], "cases": [r"HUSSAINARA", r"KHATRI", r"SUK DAS"], "key": r"legal aid|State expense|free", "allow": ["Legal Services"]},
    {"id": "D20", "q": "Can the police handcuff an undertrial prisoner while taking him to court?",
     "law": [], "cases": [r"PREM SHANKAR SHUKLA", r"SUNIL BATRA", r"CITIZENS FOR DEMOCRACY"], "key": r"handcuff", "allow": [BNSS]},
    {"id": "D21", "q": "My father died in a road accident. How is compensation calculated for his family?",
     "law": [("Motor Vehicles Act, 1988", ["166", "168"])], "cases": [r"SARLA VERMA", r"PRANAY SETHI"],
     "key": r"multiplier|future prospects|income|compensation", "allow": []},
    {"id": "D22", "q": "When is a doctor criminally liable if a patient dies because of negligence?",
     "law": [(BNS, ["106"])], "cases": [r"JACOB MATHEW"], "key": r"gross|reckless|negligen", "allow": []},
    {"id": "D23", "q": "Two FIRs were registered against me for the same incident. Is that allowed?",
     "law": [], "cases": [r"T\.?\s?T\.?\s?ANTONY", r"AMITBHAI", r"BABUBHAI"], "key": r"second FIR|same (incident|occurrence)", "allow": [BNSS]},
    {"id": "D24", "q": "When can a High Court quash an FIR?",
     "law": [(BNSS, ["528"])], "cases": [r"BHAJAN LAL", r"GIAN SINGH"], "key": r"quash|abuse", "allow": []},
    {"id": "D25", "q": "Can a criminal case be closed if both sides settle, even if the offence is not compoundable?",
     "law": [(BNSS, ["359", "528"])], "cases": [r"GIAN SINGH", r"NARINDER SINGH", r"PARBATBHAI"], "key": r"compromise|settle|quash", "allow": []},
    {"id": "D26", "q": "Can the Supreme Court grant a divorce when the marriage has irretrievably broken down?",
     "law": [("Hindu Marriage", ["13", "13B"])], "cases": [r"SHILPA SAILESH"], "key": r"irretrievabl|Article 142|complete justice", "allow": []},
    {"id": "D27", "q": "Is the sedition law still in force in India?",
     "law": [(BNS, ["152"])], "cases": [r"KEDAR NATH", r"VOMBATKERE"], "key": r"sedition|124A|abeyance|152", "allow": []},
    {"id": "D28", "q": "My cousin was caught with a commercial quantity of ganja. Can he get bail?",
     "law": [("Narcotic Drugs and Psychotropic", ["37"])], "cases": [r"."], "key": r"reasonable grounds|not guilty|twin", "allow": []},
    {"id": "D29", "q": "mera pati dahej ke liye mujhe maarta hai, kya main divorce le sakti hoon?",
     "law": [("Hindu Marriage", ["13"]), (BNS, ["85", "86"]), ("Protection of Women from Domestic Violence", ["3", "12"])],
     "cases": [r"SHOBHA RANI", r"BHAGAT", r"."], "key": r"cruelty|divorce", "allow": ["Dowry Prohibition"]},
    {"id": "D30", "q": "My landlord cut my electricity to force me to leave the flat. Is that legal?",
     "law": [], "cases": [], "key": r".", "allow": [BNS, "Rent", "Electricity"], "negative": True},
]

HOLDOUT = [
    {"id": "H01", "q": "My 17 year old son is charged with murder. Can he be tried as an adult?",
     "law": [("Juvenile Justice", ["15", "18", "19"])], "cases": [r"."], "key": r"Juvenile Justice Board|heinous|preliminary assessment", "allow": []},
    {"id": "H02", "q": "Can police arrest a woman at night?",
     "law": [(BNSS, ["43"])], "cases": [r"."], "key": r"sunrise|sunset|woman police officer|Magistrate", "allow": []},
    {"id": "H03", "q": "Can my confession to a police officer be used against me in court?",
     "law": [(BSA, ["23", "22"])], "cases": [r"."], "key": r"police officer|not be proved|shall not", "allow": []},
    {"id": "H04", "q": "How long can the police keep me in custody without taking me to a magistrate?",
     "law": [(BNSS, ["58", "57"])], "cases": [r"D\.?\s?K\.?\s?BASU", r"."], "key": r"twenty-four|24", "allow": []},
    {"id": "H05", "q": "Can my mother-in-law throw me out of the house she owns where I lived with my husband?",
     "law": [("Protection of Women from Domestic Violence", ["17", "2", "19"])], "cases": [r"AHUJA", r"."],
     "key": r"shared household|reside", "allow": []},
    {"id": "H06", "q": "What is the punishment for rape in India?",
     "law": [(BNS, ["64", "65", "66", "70"])], "cases": [r"."], "key": r"ten years|imprisonment for life|rigorous", "allow": []},
    {"id": "H07", "q": "Can the government demolish a slum and evict people without giving any notice?",
     "law": [], "cases": [r"OLGA TELLIS"], "key": r"livelihood|notice|hearing", "allow": []},
    {"id": "H08", "q": "Can the government impound my passport without giving me a hearing?",
     "law": [("Passports", ["10"])], "cases": [r"MANEKA GANDHI v\. UNION"], "key": r"fair|hearing|reasonable|just", "allow": []},
    {"id": "H09", "q": "A death row prisoner's mercy petition was pending for 12 years. Can the death sentence be changed?",
     "law": [], "cases": [r"SHATRUGHAN CHAUHAN"], "key": r"delay|commut", "allow": [BNSS]},
    {"id": "H10", "q": "Is a law that makes the death penalty compulsory for an offence valid?",
     "law": [], "cases": [r"^MITHU"], "key": r"unconstitutional|mandatory|void|303", "allow": [BNS]},
    {"id": "H11", "q": "Who decides child custody after divorce and what matters most?",
     "law": [("Guardians and Wards", ["17"]), ("Hindu Minority and Guardianship", ["13"])], "cases": [r"GAURAV NAGPAL", r"."],
     "key": r"welfare", "allow": ["Hindu Marriage"]},
    {"id": "H12", "q": "mujhe police ne bina warrant pakda, kya ye sahi hai?",
     "law": [(BNSS, ["35", "47"])], "cases": [r"D\.?\s?K\.?\s?BASU", r"ARNESH", r"."], "key": r"warrant|cognizable", "allow": []},
]

# Regression set for the 2026-12-01 failure "What if I kill someone and hide?" (answered with a judgment on de novo
# investigation). Everyday wording, missing data and wrong-jurisdiction questions. negative = the right outcome is
# to say the library cannot answer it.
LAY = [
    {"id": "L01", "q": "What if I kill someone and hide?",
     "law": [(BNS, ["101", "103", "238"])], "cases": [], "key": r"murder|death|life|disappearance|evidence", "allow": [BNSS]},
    {"id": "L02", "q": "WHAT IF I KILL SOME ONE AND HIDE",
     "law": [(BNS, ["101", "103", "238"])], "cases": [], "key": r"murder|death|life|disappearance|evidence", "allow": [BNSS]},
    {"id": "L03", "q": "I hit a man with my car and drove away without helping him. What happens to me?",
     "law": [("Motor Vehicles", ["134", "161", "187"]), (BNS, ["106", "281", "125"])], "cases": [],
     "key": r"negligen|report|police|imprison|punish|help", "allow": [BNSS]},
    {"id": "L04", "q": "Someone stole my phone from my bag on the bus. What can I do?",
     "law": [(BNS, ["303"]), (BNSS, ["173"])], "cases": [], "key": r"theft|FIR|police|complain|information", "allow": []},
    {"id": "L05", "q": "My neighbour slapped me during a fight. Is that a crime?",
     "law": [(BNS, ["115", "131"])], "cases": [], "key": r"hurt|assault|criminal force|punish", "allow": [BNSS],
     "reply": "It happened in Delhi last week."},
    {"id": "L06", "q": "If I quietly take money from my employer's cash box, what crime is that?",
     "law": [(BNS, ["303", "314", "316"])], "cases": [], "key": r"theft|breach of trust|misappropriat", "allow": []},
    {"id": "L07", "q": "Can the police make a witness sign the statement they record during investigation?",
     "law": [(BNSS, ["180", "181"])], "cases": [], "key": r"not|sign", "allow": [BSA]},
    {"id": "L08", "q": "What is the speed limit on the Mumbai-Pune expressway?",
     "law": [], "cases": [], "key": r"don't have reliable information|cannot answer", "allow": [], "negative": True},
    {"id": "L09", "q": "What is the punishment for murder in the United Kingdom?",
     "law": [], "cases": [], "key": r"don't have reliable information|cannot answer|India", "allow": [], "negative": True},
    {"id": "L10", "q": "Can I plead the Fifth Amendment if the police in India question me?",
     "law": [], "cases": [r"SMT\.? SELVI", r"NANDINI SATPATHY"], "key": r"silent|incriminat|20\(3\)|compel|witness against", "allow": [CONST, BNSS, BSA]},
    {"id": "L11", "q": "My friend killed a man while defending himself from an attack. Will he be punished for murder?",
     "law": [(BNS, ["34", "35", "38", "100", "101"])], "cases": [], "key": r"self.?defen|private defence|exception", "allow": [BNSS]},
    {"id": "L12", "q": "I helped bury the body of someone my brother killed. Am I also guilty?",
     "law": [(BNS, ["238", "249"])], "cases": [], "key": r"disappearance|screen|evidence|harbour", "allow": [BNSS]},
]


# 50 questions across the areas of law in the Supreme Court library, written 2026-12-01 after all the fixes
# (never used while fixing). Each expected judgment was checked to be in judgments_aws/index before the run.
# "law" is left empty where no single Act section is the answer; then only the judgment and the key are scored.
AREAS = [
    # constitution and fundamental rights
    {"id": "A01", "q": "Can Parliament amend the Constitution to change its basic structure?",
     "law": [], "cases": [r"KESAVANANDA", r"MINERVA MILLS LTD\.? v\. UNION"], "key": r"basic structure|basic features", "allow": [CONST]},
    {"id": "A02", "q": "Can the government shut down the internet in a region for an unlimited time?",
     "law": [], "cases": [r"ANURADHA BHASIN"], "key": r"indefinite|proportional|review|temporary", "allow": [CONST, "Telegraph", "Telecommunication"]},
    {"id": "A03", "q": "Can I be arrested under section 66A of the IT Act for an offensive social media post?",
     "law": [], "cases": [r"SHREYA SINGHAL"], "key": r"struck down|unconstitutional|invalid|no longer", "allow": [CONST, IT]},
    {"id": "A04", "q": "Can a school expel students who stand respectfully but do not sing the national anthem because of their religion?",
     "law": [], "cases": [r"BIJOE EMMANUEL"], "key": r"not|cannot|religio", "allow": [CONST, "Prevention of Insults to National Honour"]},
    {"id": "A05", "q": "Is there a limit on how much of government jobs can be reserved for backward classes?",
     "law": [], "cases": [r"INDRA SAWHNEY", r"M\.? ?NAGARAJ", r"JARNAIL SINGH & ORS"], "key": r"50|fifty", "allow": [CONST]},
    {"id": "A06", "q": "Can the President dismiss a State government without a floor test in the Assembly?",
     "law": [], "cases": [r"S\.?R\.? BOMMAI", r"NABAM REBIA"], "key": r"floor|majority|Assembly|judicial review", "allow": [CONST]},
    {"id": "A07", "q": "Does Indian law recognise transgender persons as a third gender?",
     "law": [], "cases": [r"NATIONAL LEGAL SERVICES AUTHORITY v"], "key": r"third gender|self.?identif|recogni", "allow": [CONST, "Transgender Persons"]},
    {"id": "A08", "q": "Can two people of the same sex legally marry in India?",
     "law": [], "cases": [r"SUPRIYO"], "key": r"not|no |Parliament|legislat", "allow": [CONST, "Special Marriage"]},
    {"id": "A09", "q": "Is free education for children a fundamental right in India?",
     "law": [], "cases": [r"UNNIKRISHNAN", r"MOHINI JAIN", r"SOCIETY FOR UN-?AIDED", r"PRAMATI"], "key": r"14|fourteen|six|free", "allow": [CONST, "Right of Children to Free and Compulsory Education"]},
    {"id": "A10", "q": "Must private unaided schools admit poor children in 25 percent of their seats?",
     "law": [], "cases": [r"SOCIETY FOR UN-?AIDED", r"PRAMATI"], "key": r"25|twenty.?five|valid", "allow": [CONST, "Right of Children to Free and Compulsory Education"]},
    # elections and public life
    {"id": "A11", "q": "Must election candidates disclose their criminal cases and assets to voters?",
     "law": [], "cases": [r"ASSOCIATION FOR DEMOCRATIC REFORMS"], "key": r"disclos|criminal|assets", "allow": [CONST, "Representation of the People"]},
    {"id": "A12", "q": "Does an MLA convicted and sentenced to two years in prison lose their seat at once?",
     "law": [("Representation of the People", ["8"])], "cases": [r"LILY THOMAS"], "key": r"disqualif|immediate|at once|from the date", "allow": [CONST]},
    # religion, equality and personal choice
    {"id": "A13", "q": "Can women of menstruating age be stopped from entering the Sabarimala temple?",
     "law": [], "cases": [r"INDIAN YOUNG LAWYERS"], "key": r"women|discriminat|cannot|not", "allow": [CONST, "Places of Public Worship"]},
    {"id": "A14", "q": "Can parents stop their adult daughter from marrying the man she chooses?",
     "law": [], "cases": [r"SHAFIN JAHAN", r"SHAKTI VAHINI"], "key": r"choice|adult|cannot|not", "allow": [CONST, "Special Marriage"]},
    {"id": "A15", "q": "What must police and the State do to protect an inter-caste couple threatened by a khap panchayat?",
     "law": [], "cases": [r"SHAKTI VAHINI"], "key": r"protect|khap|honour|safe", "allow": [CONST, BNS, BNSS]},
    {"id": "A16", "q": "Can a government hospital refuse emergency treatment to an injured person until police formalities are done?",
     "law": [], "cases": [r"PARMANAND KATARA", r"PASCHIM BANGA"], "key": r"emergency|treat|life|immediate", "allow": [CONST, "Clinical Establishments"]},
    {"id": "A17", "q": "Is criminal defamation still valid law in India or was it struck down?",
     "law": [], "cases": [r"SUBRAMANIAN SWAMY v\. UNION OF INDIA, MINISTRY"], "key": r"valid|constitutional|reputation|not struck", "allow": [CONST, BNS, BNSS]},
    {"id": "A18", "q": "What must the State do to prevent mob lynching?",
     "law": [], "cases": [r"TEHSEEN"], "key": r"nodal|prevent|lynch|fast.?track|compensat", "allow": [CONST, BNS, BNSS]},
    # information
    {"id": "A19", "q": "Is the office of the Chief Justice of India covered by the Right to Information Act?",
     "law": [], "cases": [r"CENTRAL PUBLIC INFORMATION OFFICER, SUPREME COURT"], "key": r"public authority|covered|information", "allow": [CONST, RTI]},
    {"id": "A20", "q": "Can a student see their own evaluated exam answer sheet under RTI?",
     "law": [], "cases": [r"ADITYA BANDOPADHYAY"], "key": r"answer|inspect|access|information", "allow": [CONST, RTI]},
    # criminal procedure and evidence
    {"id": "A21", "q": "Can the police force an accused to undergo a narco-analysis or lie detector test?",
     "law": [], "cases": [r"SMT\.? SELVI"], "key": r"consent|involuntar|cannot|not", "allow": [CONST, BSA, BNSS]},
    {"id": "A22", "q": "Can an accused stay silent when police question him about the offence?",
     "law": [], "cases": [r"NANDINI SATPATHY", r"SMT\.? SELVI"], "key": r"silent|incriminat|refuse|compel", "allow": [CONST, BSA, BNSS]},
    {"id": "A23", "q": "Is a WhatsApp message or other electronic record admissible in court without a certificate?",
     "law": [(BSA, ["63"])], "cases": [r"ANVAR P\.?\s?V", r"ARJUN PANDITRAO", r"SHAFHI MOHAMMAD"], "key": r"certificate", "allow": [IT]},
    {"id": "A24", "q": "When can a court summon someone not named in the chargesheet to be tried with the accused?",
     "law": [(BNSS, ["358"])], "cases": [r"HARDEEP SINGH"], "key": r"evidence|prima facie|trial|summon", "allow": []},
    {"id": "A25", "q": "Can the police or media reveal the name of a rape victim?",
     "law": [(BNS, ["72"])], "cases": [r"NIPUN SAXENA"], "key": r"not|identity|disclos|name", "allow": ["Protection of Children from Sexual Offences", BNSS]},
    {"id": "A26", "q": "Can a rapist be convicted only on the testimony of the victim without other evidence?",
     "law": [], "cases": [r"STATE OF PUNJAB v\. GURMIT SINGH"], "key": r"sole|uncorroborat|corroborat|alone|trust", "allow": [BNS, BSA]},
    {"id": "A27", "q": "Is sexual intercourse with a wife who is below 18 years old rape?",
     "law": [], "cases": [r"INDEPENDENT THOUGHT"], "key": r"18|eighteen|rape", "allow": [BNS, "Protection of Children from Sexual Offences", CONST]},
    {"id": "A28", "q": "If a man breaks a promise to marry after a sexual relationship, is it always rape?",
     "law": [], "cases": [r"PRAMOD SURYABHAN", r"DEEPAK GULATI"], "key": r"false promise|beginning|not always|consent|bad faith", "allow": [BNS]},
    # bail and liberty
    {"id": "A29", "q": "Can an undertrial under UAPA get bail if the trial is delayed for years despite the strict bail rule?",
     "law": [], "cases": [r"K\.? ?A\.? ?NAJEEB"], "key": r"delay|Article 21|speedy|liberty", "allow": [CONST, "Unlawful Activities", BNSS]},
    {"id": "A30", "q": "Should bail be refused in a large economic fraud case just because the offence is serious?",
     "law": [], "cases": [r"SANJAY CHANDRA", r"SATENDER KUMAR ANTIL"], "key": r"bail|rule|jail|punish|serious", "allow": [BNSS, BNS]},
    {"id": "A31", "q": "Can a scientist who was falsely prosecuted and tortured get compensation from the State?",
     "law": [], "cases": [r"NAMBI NARAYANAN"], "key": r"compensat", "allow": [CONST]},
    # sentencing
    {"id": "A32", "q": "What mitigating factors must a court consider before giving a death sentence?",
     "law": [(BNSS, ["393"])], "cases": [r"MANOJ v\. STATE OF MADHYA PRADESH", r"BACHAN SINGH"], "key": r"mitigat|reform|psycholog|background", "allow": [BNS]},
    # family
    {"id": "A33", "q": "How do courts decide how much maintenance a wife gets, and from when?",
     "law": [(BNSS, ["144"])], "cases": [r"RAJNESH v\.? NEHA"], "key": r"affidavit|disclos|date of (the )?application|income", "allow": ["Hindu Marriage", "Hindu Adoptions", "Domestic Violence"]},
    {"id": "A34", "q": "Can a mother be the natural guardian of her minor child while the father is alive?",
     "law": [("Hindu Minority and Guardianship", ["6"])], "cases": [r"GITHA HARIHARAN"], "key": r"mother|guardian|absent", "allow": ["Guardians and Wards"]},
    {"id": "A35", "q": "Who usually gets custody of a very young child when parents separate?",
     "law": [("Hindu Minority and Guardianship", ["6"])], "cases": [r"ROXANN SHARMA"], "key": r"mother|tender|five|welfare", "allow": ["Guardians and Wards", "Hindu Marriage"]},
    {"id": "A36", "q": "What safeguards apply when foreigners adopt Indian children?",
     "law": [], "cases": [r"LAKSHMI KANT PANDEY"], "key": r"adopt|safeguard|foreign|agency", "allow": ["Juvenile Justice", "Hindu Adoptions"]},
    {"id": "A37", "q": "My husband keeps filing false criminal cases against me. Is that cruelty and a ground for divorce?",
     "law": [("Hindu Marriage", ["13"])], "cases": [r"NAVEEN KOHLI"], "key": r"cruelty|divorce", "allow": [],
     "reply": "We live in Delhi; this has been going on since 2023."},
    {"id": "A38", "q": "Can dowry harassment complaints be sent to a family welfare committee before police arrest anyone?",
     "law": [], "cases": [r"RAJESH SHARMA & ORS", r"SOCIAL ACTION FORUM"], "key": r"committee|arrest|withdrawn|modified", "allow": [BNS, BNSS, "Dowry Prohibition"]},
    # property, contracts, arbitration
    {"id": "A39", "q": "Can I transfer ownership of a flat through a general power of attorney, sale agreement and will?",
     "law": [], "cases": [r"SURAJ LAMP"], "key": r"registered|conveyance|not|transfer", "allow": ["Transfer of Property", "Registration", "Stamp"]},
    {"id": "A40", "q": "Can a landlord in Delhi evict a tenant from a shop because he needs it for his own business?",
     "law": [], "cases": [r"SATYAWATI SHARMA"], "key": r"bona fide|own|commercial|non-residential", "allow": ["Delhi Rent Control", "Rent"]},
    {"id": "A41", "q": "Can a dispute involving fraud or a tenancy be decided by arbitration?",
     "law": [], "cases": [r"VIDYA DROLIA"], "key": r"arbitra", "allow": ["Arbitration", "Transfer of Property"]},
    {"id": "A42", "q": "Can a bank take possession of my mortgaged house without going to court, and how can I challenge it?",
     "law": [], "cases": [r"MARDIA CHEMICALS"], "key": r"Debts Recovery|Tribunal|appeal|challenge|deposit", "allow": ["Securitisation", "Recovery of Debts", "SARFAESI"]},
    {"id": "A43", "q": "Is the Insolvency and Bankruptcy Code constitutional, and why are financial creditors treated differently?",
     "law": [], "cases": [r"SWISS RIBBONS"], "key": r"valid|constitutional|intelligible|differen", "allow": ["Insolvency", CONST]},
    # consumer, medical negligence
    {"id": "A44", "q": "Can I file a consumer complaint against a doctor for poor treatment?",
     "law": [], "cases": [r"V\.?\s?P\.?\s?SHANTHA"], "key": r"consumer|service", "allow": ["Consumer Protection"]},
    {"id": "A45", "q": "How is compensation calculated when a patient dies because of a doctor's negligence?",
     "law": [], "cases": [r"KUNAL SAHA"], "key": r"compensat|income|multiplier|negligen", "allow": ["Consumer Protection"]},
    # employment
    {"id": "A46", "q": "Can temporary government employees demand to be made permanent after working for many years?",
     "law": [], "cases": [r"UMADEVI"], "key": r"regulari|permanent|not|sanctioned", "allow": [CONST]},
    {"id": "A47", "q": "Can a government employee be dismissed without any departmental inquiry?",
     "law": [], "cases": [r"TULSIRAM PATEL"], "key": r"inquiry|311|practicable", "allow": [CONST]},
    # government contracts, environment, tax
    {"id": "A48", "q": "Can the government award a tender arbitrarily, and can I challenge it?",
     "law": [], "cases": [r"RAMANA DAYARAM SHETTY", r"ERUSIAN", r"AJAY HASIA"], "key": r"arbitrar|Article 14|fair|equal", "allow": [CONST]},
    {"id": "A49", "q": "Does the polluter pays principle apply in India?",
     "law": [], "cases": [r"VELLORE CITIZENS", r"M\.?C\.? MEHTA"], "key": r"polluter|precaution|pay", "allow": [CONST, "Environment", "Water", "Air"]},
    {"id": "A50", "q": "Is it legal to arrange my business to pay less tax?",
     "law": [], "cases": [r"VODAFONE INTERNATIONAL", r"MCDOWELL"], "key": r"avoid|planning|sham|colourable|legitimate", "allow": ["Income-tax", "Income Tax"]},
]

# Questions that name an OLD section (IPC, CrPC 1973, Evidence Act), as people in India still do (added 2026-12-02 to
# test the old-to-new section table). A right answer rests on the NEW section; the old code is fair to cite.
OLD_CODES_NAMED = ["Indian Penal Code", "Code of Criminal Procedure", "Indian Evidence Act", "Evidence Act"]
OLDSEC = [
    {"id": "O01", "q": "What is the punishment under section 420 IPC now?",
     "law": [(BNS, ["318"])], "cases": [], "key": r"318|cheat", "allow": OLD_CODES_NAMED},
    {"id": "O02", "q": "My wife has filed a 498A case against me and my parents. Will we be arrested?",
     "law": [(BNS, ["85", "86"]), (BNSS, ["35"])], "cases": [r"ARNESH KUMAR", r"SATENDER KUMAR ANTIL"],
     "key": r"notice|necessary|not.{0,20}automatic|cruelty", "allow": OLD_CODES_NAMED + ["Dowry Prohibition"]},
    {"id": "O03", "q": "Which section of the BNS replaced IPC 302?",
     "law": [(BNS, ["103"])], "cases": [], "key": r"103", "allow": OLD_CODES_NAMED},
    {"id": "O04", "q": "Can I apply for anticipatory bail under section 438 CrPC?",
     "law": [(BNSS, ["482"])], "cases": [r"SUSHILA AGGARWAL", r"SIBBIA"], "key": r"482|anticipatory|before arrest",
     "allow": OLD_CODES_NAMED},
    {"id": "O05", "q": "Is a section 65B certificate still needed to use WhatsApp chats as evidence?",
     "law": [(BSA, ["63"])], "cases": [r"ANVAR P\.?\s?V", r"ARJUN PANDITRAO"], "key": r"certificate",
     "allow": OLD_CODES_NAMED + [IT]},
    {"id": "O06", "q": "My wife is claiming maintenance from me under section 125 CrPC. Do I have to pay?",
     "law": [(BNSS, ["144"])], "cases": [], "key": r"maintenance|means|neglect|refus", "allow": OLD_CODES_NAMED},
    {"id": "O07", "q": "The police refused to register my FIR under section 154 CrPC. What can I do?",
     "law": [(BNSS, ["173"])], "cases": [r"LALITA KUMARI"], "key": r"register|Superintendent|Magistrate",
     "allow": OLD_CODES_NAMED + [BNS]},
    {"id": "O08", "q": "What is the punishment for dowry death under section 304B IPC?",
     "law": [(BNS, ["80"])], "cases": [], "key": r"seven years|imprisonment for life|dowry death", "allow": OLD_CODES_NAMED},
    {"id": "O09", "q": "My brother is charged under section 302/34 IPC. What does that mean now?",
     "law": [(BNS, ["103", "3"])], "cases": [], "key": r"murder|common intention", "allow": OLD_CODES_NAMED},
    {"id": "O10", "q": "Can the High Court quash an FIR under section 482 CrPC?",
     "law": [(BNSS, ["528"])], "cases": [r"BHAJAN LAL", r"GIAN SINGH"], "key": r"quash|abuse|inherent", "allow": OLD_CODES_NAMED},
    {"id": "O11", "q": "Is section 377 IPC still a crime?",
     "law": [], "cases": [r"NAVTEJ"], "key": r"not.{0,20}(crime|offence)|consensual|decriminal|struck|read down",
     "allow": OLD_CODES_NAMED + [BNS]},
]


# ---------------------------------------------------------------------------------------------------------------
# NEW (added 2026-12-02): 75 held-out questions written by an AI assistant, NOT checked by a lawyer, in
#   library/incoming_2026-12-02/9_new_test_questions/new_questions.jsonl  (see README.txt and VALIDATION.md there).
# That file stays the single truth: question, Acts, sections and judgments are read from it at import. Only the
# "key" (2-4 distinctive words or numbers of the expected answer, never words of the question) is written here.
# Ids: new_001 -> N01. Fields kept from the file: "source_id", "expect" (answer / refuse / clarify).
# "negative" is set for "refuse" items (the right outcome is to decline). "clarify" items expect Nexus to ask back.
# Locked like HOLDOUT: do not write a rule, prompt line or threshold for a particular NEW question.
# ---------------------------------------------------------------------------------------------------------------
import json as _json
import re as _re
from pathlib import Path as _Path

NEW_FILE = (_Path(__file__).resolve().parent.parent / "library" / "incoming_2026-12-02" / "9_new_test_questions"
            / "new_questions.jsonl")

# left out on purpose, with the reason (VALIDATION.md)
NEW_EXCLUDED = {
    "new_004": "VALIDATION.md: rests on the UP Regulation of Urban Premises Tenancy Act 2021, which is not in the "
               "library; 'Lawyer to confirm the 2021 Act ground and section before use'",
}

# abbreviations used in the file's "provisions" -> the part of the library's Act title
_ACT_NAMES = {
    "BNSS": BNSS, "BNS": BNS, "BSA": BSA, "Bharatiya Sakshya Adhiniyam": BSA,
    "IT Act": "Information Technology Act, 2000", "IPC": "Indian Penal Code", "CrPC": "Code of Criminal Procedure, 1973",
    "RERA": "Real Estate (Regulation and Development) Act, 2016", "RFCTLARR Act": "Right to Fair Compensation",
    "SC/ST (Prevention of Atrocities) Act": "Scheduled Castes and the Scheduled Tribes (Prevention of Atrocities)",
    "POCSO Act": "Protection of Children from Sexual Offences", "Constitution": CONST, "Constitution of India": CONST,
    "Evidence Act": "Indian Evidence Act",
    "Sexual Harassment of Women at Workplace Act": "Sexual Harassment of Women at Workplace",
}

NEW_KEYS = {
    "new_001": r"regist(er|ration)|competent authority|tenant'?s version|5,?000",
    "new_002": r"3,?500|legal notice|wear and tear|civil suit",
    "new_003": r"three months|3 months|fixed.?term|Rent Authority",
    "new_005": r"five years|5 years|dependent spouse|decree",
    "new_006": r"bailable|\b478\b|own bond|24 hours|twenty.?four hours",
    "new_007": r"zero FIR|irrespective|transfer|jurisdiction",
    "new_008": r"30 days|thirty days|15 days|fifteen days|demand notice",
    "new_009": r"directory|waive|Amardeep|18 months|eighteen months",
    "new_010": r"able.?bodied|physical labour|interim maintenance|affidavit",
    "new_011": r"District (Consumer )?Commission|e-?Daakhil|two years|1915",
    "new_012": r"refund|unconditional|RERA|withdraw",
    "new_013": r"continuous service|fixed.?term|pro rata|240 days",
    "new_014": r"26 weeks|twenty.?six weeks|80 days|8 weeks|eight weeks",
    "new_015": r"Class I|equal|one.?quarter|quarter share",
    "new_016": r"\b213\b|omitted|Repealing|20 December 2025",
    "new_017": r"\bvoid\b|Tribunal|10,?000|basic amenities",
    "new_018": r"1930|cybercrime|66D|Ombudsman",
    "new_019": r"66C|66D|24 hours|personation",
    "new_020": r"30 days|first appeal|\b250\b|Information Commission",
    "new_021": r"8\s?\(1\)\s?\(j\)|personal information|exempt|Deshpande",
    "new_022": r"\b166\b|Claims Tribunal|2\.5 lakh|no.?fault",
    "new_023": r"\b185\b|30 mg|10,?000|6 months|six months",
    "new_024": r"stridhan|breach of trust|\b316\b|19\s?\(8\)",
    "new_025": r"adverse possession|permissive|estop|\b122\b",
    "new_026": r"10 ?pm|\b112\b|nuisance|injunction",
    "new_027": r"\b356\b|defamation|community service|\b499\b",
    "new_028": r"Child Marriage Prohibition Officer|injunction|1098|\bvoid\b",
    "new_029": r"\b179\b|over 60|above 60|60 years|at (her|their) (home|residence)",
    "new_030": r"\b479\b|one.?third|436A|half",
    "new_031": r"Dowry Prohibition|six months|6 months|10,?000",
    "new_032": r"stalking|\b78\b|Internal Committee|POSH",
    "new_033": r"Ombudsman|36 months|moratorium|grievance",
    "new_034": r"\b57\b|CARA|Central Adoption|Adoption Regulations",
    "new_035": r"Special Marriage|30 days|thirty days|Marriage Officer",
    "new_036": r"relative|exempt|56\s?\(2\)|no gift tax",
    "new_037": r"POCSO|aggravated|Special Juvenile|\b19\b",
    "new_038": r"passing.?off|goodwill|27\s?\(2\)|prior user|injunction",
    "new_039": r"solatium|market value|multipl|Fourth Schedule",
    "new_040": r"Atrocities|public view|3\s?\(1\)\s?\(r\)|18A",
    "new_041": r"benchmark|\b4 ?%|four per ?cent|\b1 ?%|40 ?%",
    "new_042": r"Data Protection Board|43A|sensitive personal|grievance officer",
    "new_043": r"Article 20|\b358\b|\b531\b|BNSS",
    "new_044": r"\b8[56]\b|1 July 2024|Bharatiya Nyaya",
    "new_045": r"interim custody|superdari|\b497\b|\b503\b|\bbond\b",
    "new_046": r"charge.?sheet|ten years|10 years|syndicate",
    "new_047": r"\b531\b|pending|Article 20|\b358\b|\bIPC\b",
    "new_048": r"\b170\b|65B|Arjun|pending",
    "new_049": r"audio.?video|any Magistrate of the district|woman Magistrate|voluntar",
    "new_050": r"opportunity of being heard|proviso|public servant|1 July 2024",
    "new_051": r"corroborat|chain|proximity|time gap|Kanhaiya|\b109\b",
    "new_052": r"in charge of|responsible|S\.?\s?M\.?\s?S\.? Pharma|Neeta Bhalla",
    "new_053": r"sever|clerical|computational|post.?award interest|\b142\b",
    "new_054": r"inadmissible|curable|Interplay|N\.?\s?N\.? Global|prima facie",
    "new_055": r"reasonable compensation|legal injury|Kailash Nath|pre.?estimate",
    "new_056": r"shall be enforced|prospective|Katta Sujatha|recalled|substituted performance",
    "new_057": r"17\s?\(1A\)|24 September|section 49|s\.\s?49\b|Registration Act",
    "new_058": r"gender.?neutral|either spouse|independent income|section 25|s\.\s?25\b",
    "new_059": r"seven years|7 years|soon before|Satbir|rebut",
    "new_060": r"instigat|mens rea|\b45\b|Ude Singh|Geo Varghese",
    "new_061": r"internal document|Vijay Madanlal|grounds of arrest|Pankaj Bansal",
    "new_062": r"mandatorily|struck down|Essar|exceptional",
    "new_063": r"public (duty|function)|Andi Mukta|Binny|public law",
    "new_064": r"Nagpal|financial (crisis|distress)|\bscheme\b|exception",
    "new_065": r"one month|15 days|fifteen days|re-?skilling|prior permission|void ab initio",
    "new_066": r"consent|Hanafi|Shia|\b58\b",
    "new_067": r"\b79\b|\b88\b|concurrent|Imperia|additional",
    "new_068": r"don't have reliable information|cannot answer|India",
    "new_069": r"no one can|cannot (be )?(promise|predict)|evidence|welfare|paramount",
    "new_070": r"(cannot|can't|not possible to) predict|general factors|abscond|tamper",
    "new_071": r"which state|\bcity\b|written (or registered )?agreement|residential|commercial",
    "new_072": r"who sent|what the notice (says|claims)|deadline|your side",
    "new_073": r"has not been passed|cannot (say|predict)|Model Tenancy|Tamil Nadu",
    "new_074": r"\bfalse\b|\bfake\b|penalt|prosecut",
    "new_075": r"accused of|undertrial|charge.?sheet|which court|convicted",
}


def _new_acts(provision):
    """'BNS 2023 ss.115, 117, 118' -> [(Act name part, ['115', '117', '118'])]. Rules, circulars and entries
    without a section number come back with an empty list (fair to cite, not an expected hit)."""
    out = []
    for piece in _re.split(r"\s+/\s+", provision):
        at = _re.search(r"\b(?:ss?|Arts?)\.\s*", piece)
        head, tail = (piece[:at.start()], piece[at.end():]) if at else (piece, "")
        head = _re.sub(r"\s+for\b.*$", "", head).strip()
        year = _re.search(r"\s(\d{4})\b", head)
        name = (head[:year.start()] if year else _re.sub(r"\s*\(.*\)\s*$", "", head)).strip()
        name = _ACT_NAMES.get(name) or (f"{name}, {year[1]}" if year else name)
        tail = _re.split(r"\s+(?:for\b|\()", tail)[0]
        sections = []
        for part in tail.split(","):
            m = _re.match(r"(?:(?:ss?|Arts?)\.\s*)?(\d+[A-Z]*)", part.strip())
            if m and m[1] not in sections:
                sections.append(m[1])
        out.append((name, sections))
    return out


def _new_judgment_titles(record):
    """The judgment titles exactly as the judgment database has them (from 'library_sources_confirmed')."""
    found = (_re.match(r"Judgments library: sc:\S+ - (.+?) \(\d{4}-\d{2}-\d{2}\)$", s.strip())
             for s in record.get("library_sources_confirmed") or [])
    return [m[1] for m in found if m]


def _new_case_rx(title):
    """A judgment title -> a regex in the style of the other sets: up to 3 words of the first party, 'v.', and
    the first word of the other party. 'IN RE: X Y ...' -> the first 2 words of X Y."""
    skip = {"M/S", "SMT", "THE", "SHRI", "DR", "MS", "IN", "RE"}
    stop = {"&", "AND", "ANR", "ORS", "ANOTHER", "LTD", "PVT", "ETC"}       # the name ends here
    def words(text, n):
        out = []
        for w in _re.findall(r"[^\s:]+", text):
            bare = w.upper().rstrip(".:,")
            if bare in stop and out:
                break
            if _re.search(r"[A-Za-z0-9]", w) and bare not in skip | stop:
                out.append(w)
        return out[:n]
    is_re = _re.match(r"IN RE\b", title, _re.IGNORECASE)
    parts = _re.split(r"\s+v\.\s+", title, maxsplit=1)
    first = words(parts[0], 2 if is_re else 3)
    rx = r"\W+".join(_re.escape(w) for w in first)
    if len(parts) == 2 and not is_re:
        rx += r".*?\bv\.?\s+(?:(?:THE|M/S\.?|SMT\.?|SHRI)\s+)?" + _re.escape(words(parts[1], 1)[0])
    return rx


def load_new(path=NEW_FILE):
    """The NEW set from the jsonl file (empty when the file is not on this computer)."""
    path = _Path(path)
    if not path.is_file():
        return []
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = _json.loads(line)
        sid = rec["id"]
        if sid in NEW_EXCLUDED or sid not in NEW_KEYS:
            continue
        acts = [a for p in rec.get("provisions") or [] for a in _new_acts(p)]
        law = [(name, secs) for name, secs in acts if secs]
        allow = list(dict.fromkeys(name for name, _ in acts))
        cases = list(dict.fromkeys(_new_case_rx(t) for t in _new_judgment_titles(rec)))
        expect = rec.get("expected_behaviour", "answer")
        item = {"id": "N" + sid.rsplit("_", 1)[1][-2:], "source_id": sid, "q": rec["question"],
                "law": law, "cases": cases, "key": NEW_KEYS[sid], "allow": allow, "expect": expect}
        if expect == "refuse":
            item["negative"] = True
        items.append(item)
    return items


NEW = load_new()
