"""Which important Acts does the library hold, and are they complete? Read-only."""
import json, sys, re, collections
sys.stdout.reconfigure(encoding="utf-8")
R = r"c:/agentic AI/library/acts"
docs = [json.loads(l) for l in open(f"{R}/documents/documents.jsonl", encoding="utf-8")]
diag = {d["source_file"]: d for d in map(json.loads, open(f"{R}/provisions/structure_diagnostics.jsonl", encoding="utf-8"))}
WANT = {
    "Constitution of India": r"constitution of india", "Bharatiya Nyaya Sanhita": r"bharatiya nyaya sanhita",
    "Bharatiya Nagarik Suraksha Sanhita": r"nagarik suraksha", "Bharatiya Sakshya Adhiniyam": r"sakshya",
    "Indian Penal Code (old)": r"indian penal code", "CrPC 1973 (old)": r"code of criminal procedure",
    "Indian Evidence Act (old)": r"indian evidence act", "Code of Civil Procedure": r"code of civil procedure",
    "Indian Contract Act": r"indian contract act", "Transfer of Property Act": r"transfer of property",
    "Specific Relief Act": r"specific relief", "Limitation Act": r"limitation act, 1963", "Registration Act": r"registration act, 1908",
    "Indian Stamp Act": r"indian stamp act", "Negotiable Instruments Act": r"negotiable instruments",
    "Hindu Marriage Act": r"hindu marriage", "Hindu Succession Act": r"hindu succession", "Special Marriage Act": r"special marriage",
    "Hindu Minority and Guardianship": r"hindu minority", "Guardians and Wards Act": r"guardians and wards",
    "Muslim Women (Divorce) 1986": r"muslim women \(protection of rights on divorce", "Muslim Women (Marriage) 2019": r"muslim women \(protection of rights on marriage",
    "Domestic Violence Act": r"domestic violence", "Dowry Prohibition Act": r"dowry prohibition", "POCSO": r"children from sexual offences",
    "Juvenile Justice Act 2015": r"juvenile justice", "Sexual Harassment at Workplace": r"sexual harassment of women",
    "Maintenance of Parents and Senior Citizens": r"senior citizens", "NDPS Act": r"narcotic drugs", "UAPA": r"unlawful activities",
    "PMLA": r"money-laundering|money laundering", "Prevention of Corruption Act": r"prevention of corruption",
    "SC/ST (Prevention of Atrocities)": r"prevention of atrocities", "Arms Act": r"arms act, 1959",
    "Motor Vehicles Act": r"motor vehicles act, 1988", "Consumer Protection Act 2019": r"consumer protection act, 2019",
    "Information Technology Act": r"information technology act", "Right to Information Act": r"right to information",
    "Representation of the People Act 1951": r"representation of the people act, 1951", "Arbitration and Conciliation Act": r"arbitration and conciliation",
    "Insolvency and Bankruptcy Code": r"insolvency and bankruptcy code", "SARFAESI Act": r"securitisation",
    "Recovery of Debts (DRT) Act": r"recovery of debts", "Companies Act 2013": r"companies act, 2013", "Income-tax Act": r"income-tax act|income tax act",
    "GST Act": r"goods and services tax", "RERA": r"real estate \(regulation", "Industrial Disputes Act": r"industrial disputes",
    "Payment of Wages / Code on Wages": r"payment of wages|code on wages", "Legal Services Authorities Act": r"legal services authorities",
    "Right to Education Act": r"free and compulsory education", "Transgender Persons Act": r"transgender persons",
    "Mental Healthcare Act": r"mental healthcare", "Passports Act": r"passports act", "Environment (Protection) Act": r"environment \(protection\)",
    "Delhi Rent Control Act": r"delhi rent control", "Contempt of Courts Act": r"contempt of courts", "Advocates Act": r"advocates act",
    "Family Courts Act": r"family courts", "Protection of Human Rights Act": r"protection of human rights", "Digital Personal Data Protection Act": r"digital personal data",
    "Citizenship Act": r"citizenship act, 1955", "Prohibition of Child Marriage Act": r"prohibition of child marriage", "Indian Succession Act": r"indian succession act",
}
missing = []
print("%-44s %6s %9s  %s" % ("Act", "pages", "sections", "note"))
for name, rx in WANT.items():
    found = [d for d in docs if re.search(rx, d["act_title"], re.I)]
    if not found:
        missing.append(name)
        continue
    for d in found[:2]:
        g = diag.get(d["source_file"], {})
        nums = [int(m.group()) for n in g.get("section_numbers", []) if (m := re.match(r"\d+", str(n)))]
        gap = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
        note = ("PARTIAL: " + d["reason"][:70]) if d["status"] != "ok" else ""
        if len(gap) > 5:
            note += f" missing {len(gap)} numbers of 1..{max(nums)}, e.g. {gap[:8]}"
        print("%-44s %6s %9s  %s" % (d["act_title"][:44], d["page_count"], len(set(nums)), note))
print("\nNOT IN THE LIBRARY:", missing)
# the Motor Vehicles Act pages that could not be read: which sections fall there?
mv = [json.loads(l) for l in open(f"{R}/provisions/provisions.jsonl", encoding="utf-8")]
mv = [p for p in mv if p["source_file"].startswith("The_Motor_Vehicles_Act")]
last = [(p["section_no"], p["page_start"]) for p in mv if p["section_no"] and 110 <= (p["page_start"] or 0) <= 175]
by_page = collections.OrderedDict()
for s, pg in last:
    by_page.setdefault(pg, []).append(s)
print("\nMotor Vehicles Act, sections found on pages 110-175:", {pg: (v[0], v[-1]) for pg, v in by_page.items()})
