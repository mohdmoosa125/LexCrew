"""One plain category for every question id in questions.py (DEV, HOLDOUT, AREAS, LAY), for the "by category"
table of the benchmark report. The AREAS ids follow the category comments in questions.py.

The grouping is the developer's, not a lawyer's. It changes no question and no scoring rule.
"""
CATEGORIES = ("criminal law", "arrest and bail", "family", "property and tenancy", "constitutional rights",
              "consumer and medical", "employment", "commercial and tax", "procedure and evidence", "other")

_GROUPS = {
    "criminal law": "D01 D15 D16 D27 H06 H09 H10 L01 L02 L03 L04 L05 L06 L11 L12 A17 A27 A28 A32",
    "arrest and bail": "D02 D03 D04 D05 D13 D20 D28 H02 H04 H12 A29 A30 A38",
    "family": "D08 D09 D10 D11 D26 D29 H05 H11 A14 A33 A34 A35 A36 A37",
    "property and tenancy": "D30 H07 A39 A40 A42",
    "constitutional rights": "D14 D17 D18 H08 A01 A02 A03 A04 A05 A06 A07 A08 A09 A10 A11 A12 A13 A15 A16 A18 "
                             "A19 A20 A31",
    "consumer and medical": "D22 A44 A45",
    "employment": "D07 A46 A47",
    "commercial and tax": "D06 A41 A43 A48 A50",
    "procedure and evidence": "D12 D19 D23 D24 D25 H03 L07 L10 A21 A22 A23 A24 A25 A26",
    "other": "D21 H01 L08 L09 A49",          # accident compensation, juvenile justice, out-of-library, environment
}
CATEGORY = {qid: name for name, ids in _GROUPS.items() for qid in ids.split()}

# Which sets may be used while fixing (tuning) and which are for evaluation only (held out).
TUNING_SETS, HELD_OUT_SETS = ("DEV", "LAY"), ("HOLDOUT", "AREAS")


def category_of(qid):
    return CATEGORY.get(qid, "other")


def set_of(qid):
    """The question set an id belongs to, from its first letter (D, H, A, L)."""
    return {"D": "DEV", "H": "HOLDOUT", "A": "AREAS", "L": "LAY"}.get((qid or "?")[0], "UNKNOWN")
