"""Labelled cases for Opposing Counsel. `object` = the point is true to its section but does not
help this person (wrong situation or beside the question). Labels are the developer's, not a lawyer's.

Both sets were written before any Opposing Counsel prompt. Only DEV was used to choose the prompt.
"""
BNSS = "The Bharatiya Nagarik Suraksha Sanhita, 2023"
BNS = "The Bharatiya Nyaya Sanhita, 2023"
NI = "The Negotiable Instruments Act, 1881"
POCSO = "The Protection of Children from Sexual Offences Act, 2012"
MV = "The Motor Vehicles Act, 1988"

BAIL = "My brother was arrested in Jaipur for theft. Can he get bail?"
MURDER = "What is the punishment for murder?"
SCHOOL = "Is school staff liable for not reporting a sexual offence against a child?"
FIR = "The police are not registering my FIR, what should I do?"
ARREST = "The police arrested me without a warrant. When can they do that?"
CHEQUE = "How many days do I have to pay after receiving a cheque bounce notice?"

# (question, act, section, point, object?)
DEV = [
    (BAIL, BNSS, "482", "A person who expects to be arrested can ask the High Court for bail in advance.", True),
    (BAIL, BNSS, "480", "A person accused of a non-bailable offence may be released on bail, with exceptions.", False),
    (MURDER, BNS, "104", "A person already serving life imprisonment who commits murder gets death or life.", True),
    (MURDER, BNS, "103", "Whoever commits murder is punished with death or life imprisonment, and fine.", False),
    (SCHOOL, POCSO, "23", "The owner of a media business is liable for the acts of their employee.", True),
    (SCHOOL, POCSO, "21", "A person in charge of an institution who fails to report can get one year and fine.", False),
    (FIR, BNSS, "173", "You can send the information in writing to the Superintendent of Police.", False),
    (FIR, BNSS, "173", "If the informant is a woman alleging certain offences, a woman officer records it.", True),
    (ARREST, BNSS, "35", "Police may arrest without a warrant a person who commits a cognizable offence in front of them.", False),
    (ARREST, BNSS, "49", "An arrested person may be searched and the articles kept safely.", True),
    (ARREST, BNSS, "58", "A person arrested without warrant cannot be held more than 24 hours without a Magistrate's order.", False),
    (CHEQUE, NI, "138", "The words debt or other liability mean a legally enforceable debt.", True),
]

THEFT = "What is the punishment for theft?"
NIGHT = "Can the police arrest a woman at night?"
COMPLAINT = "My cheque bounced. Within how many days must I file the complaint?"
ADVANCE = "What is anticipatory bail?"
REPORT = "What is the punishment for not reporting child sexual abuse?"
ROAD = "How is compensation claimed after a death in a road accident?"
LIFER = "What is the punishment if a person already serving life imprisonment commits murder?"

HELD_OUT = [
    (THEFT, BNS, "303", "Whoever commits theft can be imprisoned up to three years, or fined, or both.", False),
    (THEFT, BNS, "305", "Theft in a dwelling house or means of transport can get up to seven years and fine.", True),
    (NIGHT, BNSS, "43", "A woman is not to be arrested after sunset and before sunrise except in exceptional circumstances.", False),
    (NIGHT, BNSS, "53", "An arrested person is examined by a medical officer.", True),
    (COMPLAINT, NI, "142", "The complaint must be made within one month of the cause of action.", False),
    (COMPLAINT, NI, "143A", "The court may order the drawer to pay interim compensation to the complainant.", True),
    (ADVANCE, BNSS, "482", "A person who expects to be arrested can ask the High Court for bail in advance.", False),
    (REPORT, POCSO, "21", "A person who fails to report the offence can get up to six months, or fine, or both.", False),
    (REPORT, POCSO, "22", "A person who makes a false complaint can be punished.", True),
    (ROAD, MV, "166", "The legal representatives of the person who died may apply for compensation.", False),
    (ROAD, MV, "202", "A police officer in uniform may arrest without warrant for certain driving offences.", True),
    (LIFER, BNS, "104", "A life convict who commits murder gets death or imprisonment for the rest of their life.", False),
]
