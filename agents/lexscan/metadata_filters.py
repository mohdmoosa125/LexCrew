"""The owner's metadata filtering and scoring for the Acts search (2026-12-02).

Taken from the owner's own design (git legal data/Legal-Rag-ver_4/backend/app/rag/query_filters.py,
hybrid_retriever.py) so LexCrew searches the owner's store (data/build_full) the way it was built to be searched:

- a State named in the question  -> that State's documents + Central; no State named -> all jurisdictions
  (CENTRAL_DEFAULT=1 limits an unnamed-State question to Central: an option, off by default, not the owner's rule)
- type words in the question     -> that document type (rules, notification, circular, ordinance, regulation,
  constitution / "article N"); statute types are lenient with each other, judgments never mix in here
- repealed / spent laws          -> left out unless the question speaks of repeal, history or old law, or LexCrew's
  date rule applies (an event before 1 July 2024 brings the old IPC / CrPC / Evidence Act back)
- a chunk with no value for a field passes that check
- filters that leave nothing     -> retried with only the State and repeal filters
- score: + 0.15 x the share of the question's words found in the section heading and Act title

The store's own chunk records carry jurisdiction / status / document_type, but legal_rag's Chunk model drops
fields it does not know, so they are read once from the chunk file into a side table (chunk_id -> 3 values).
Jurisdiction corrections (jurisdiction_corrections.json, doc_id -> State/UT, reviewed 2026-12-02) replace the
store's 'Central' label in that side table for documents that govern one State/UT; the store is never changed.
Nothing here runs unless LEXCREW_STORE_META names a chunk file; the library search is unchanged without it.
place_rules() (no chunk file) decides whether a question names a State/UT: it routes questions to the owner's store
when LEXCREW_STATE_STORE is set (researchers.StateStore).
"""
import json
import os
import re
from pathlib import Path

STATUTE_TYPES = {"act", "amendment_act", "repeal_act", "ordinance", "regulation", "rule", "statute", "constitution",
                 "schedule", "appendix", "order", "notification", "circular", "form", "document"}
NOT_IN_FORCE = {"repealed", "spent"}
TYPE_WORDS = [
    (r"\brules?\b", {"rule"}),
    (r"\bnotifications?\b|\bgazette\b|\bs\.?o\.? ?\d", {"notification"}),
    (r"\bcirculars?\b", {"circular"}),
    (r"\bordinances?\b", {"ordinance"}),
    (r"\bregulations?\b", {"regulation"}),
    (r"\bconstitution\b|\barticle \d", {"constitution"}),
]
OLD_LAW_WORDS = re.compile(r"\b(repeal\w*|history|historical|old law|earlier law|previous law|was the law|"
                           r"before (the )?(new|bns|bnss|july 2024)|ipc|crpc|cr\.p\.c|penal code|evidence act)\b", re.I)
# common short names -> the canonical jurisdiction names the store uses
STATE_ALIASES = {
    r"\bu\.?p\.?\b|uttar pradesh|lucknow": "Uttar Pradesh", r"\bm\.?p\.?\b|madhya pradesh|bhopal": "Madhya Pradesh",
    r"\bt\.?n\.?\b|tamil nadu|chennai|madras": "Tamil Nadu", r"\ba\.?p\.?\b|andhra pradesh": "Andhra Pradesh",
    r"\bw\.?b\.?\b|west bengal|kolkata|calcutta": "West Bengal", r"maharashtra|mumbai|bombay|pune": "Maharashtra",
    r"karnataka|bengaluru|bangalore": "Karnataka", r"\bdelhi\b": "Delhi", r"j ?& ?k|jammu|kashmir": "Jammu and Kashmir",
    r"telangana|hyderabad": "Telangana", r"gujarat|ahmedabad": "Gujarat", r"kerala": "Kerala", r"punjab": "Punjab",
    r"haryana|gurugram|gurgaon": "Haryana", r"rajasthan|jaipur": "Rajasthan", r"bihar|patna": "Bihar",
    r"odisha|orissa": "Odisha", r"assam|guwahati": "Assam", r"goa\b": "Goa", r"jharkhand": "Jharkhand",
    r"chhattisgarh": "Chhattisgarh", r"uttarakhand|dehradun": "Uttarakhand", r"himachal": "Himachal Pradesh",
}
WORD = re.compile(r"[a-z0-9]{3,}")
STOP = set("the and for with that this what can how does from have has will would should under about any".split())


CORRECTIONS_FILE = Path(__file__).with_name("jurisdiction_corrections.json")


def load_corrections(path=CORRECTIONS_FILE):
    """doc_id -> the State/UT the document governs (reviewed side table; the store's own label is not changed).

    The store labels some documents 'Central' (Parliament made them, e.g. the Delhi Police Act, the Madras District
    Police Act) although they govern one State/UT only. Missing or unreadable file -> no corrections."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in (data.get("corrections") or {}).items() if isinstance(v, str) and v}


def load(chunk_file, corrections=None):
    """chunk_id -> (applies_to, status, document_type), read once by streaming the store's chunk file.

    applies_to is the store's jurisdiction unless the document (doc_id) has a reviewed correction; a correction
    applies to every chunk of that document."""
    corrections = corrections or {}
    table, states = {}, set(corrections.values())
    with open(chunk_file, encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            j = corrections.get(c.get("doc_id")) or c.get("jurisdiction")
            table[c["chunk_id"]] = (j, (c.get("status") or "").casefold() or None, (c.get("document_type") or "").casefold() or None)
            if j and j != "Central":
                states.add(j)
    return table, states


class MetadataFilter:
    def __init__(self, chunk_file=None, corrections_file=CORRECTIONS_FILE):
        chunk_file = chunk_file or os.environ.get("LEXCREW_STORE_META")
        self.corrections = load_corrections(corrections_file) if corrections_file else {}
        self.table, self.states = load(Path(chunk_file), self.corrections) if chunk_file else ({}, set())
        self.central_default = os.environ.get("CENTRAL_DEFAULT") == "1"

    def active(self):
        return bool(self.table)

    def rules(self, question, old_codes_apply=False):
        low = question.casefold()
        named = {self._canonical(s) for s in self.states if s.casefold() in low}
        named |= {v for pattern, v in STATE_ALIASES.items() if re.search(pattern, low)}
        named = {n for n in named if n}
        types = set().union(*[t for pattern, t in TYPE_WORDS if re.search(pattern, low)]) if any(
            re.search(p, low) for p, _ in TYPE_WORDS) else set()
        old_ok = old_codes_apply or bool(OLD_LAW_WORDS.search(low))
        return {"states": named, "types": types, "old_ok": old_ok}

    def _canonical(self, s):
        return next((x for x in self.states if x.casefold() == s.casefold()), s)

    def keep(self, chunk_id, rules, use_types=True):
        jurisdiction, status, doc_type = self.table.get(chunk_id, (None, None, None))
        if doc_type == "judgment":                        # judgments are searched separately by CaseTrace
            return False
        if jurisdiction and jurisdiction != "Central":
            if rules["states"]:
                if jurisdiction not in rules["states"]:
                    return False
            elif self.central_default:
                return False
        if status in NOT_IN_FORCE and not rules["old_ok"]:
            return False
        # type words narrow to those types; Acts stay in (statute types are lenient with each other)
        if use_types and rules["types"] and doc_type and doc_type not in rules["types"] | {"act", "amendment_act"}:
            return False
        return True

    def filter_ids(self, ids, question, old_codes_apply=False):
        """The ids that pass; if none pass, the State and repeal filters only (the owner's retry)."""
        rules = self.rules(question, old_codes_apply)
        kept = [i for i in ids if self.keep(i, rules)]
        if not kept and rules["types"]:
            kept = [i for i in ids if self.keep(i, rules, use_types=False)]
        return kept, rules


# The State/UT names the owner's store (data/build_full, chunk set 215006d42b58) uses, counted 2026-12-02. "Goa" is
# matched by its alias (\bgoa\b) only: as a plain substring it would match "goal".
STORE_PLACES = (
    "Maharashtra", "Punjab", "West Bengal", "Uttar Pradesh", "Karnataka", "Rajasthan", "Tamil Nadu", "Haryana",
    "Delhi", "Kerala", "Himachal Pradesh", "Jharkhand", "Assam", "Gujarat",
    "Dadra and Nagar Haveli and Daman and Diu", "Tripura", "Telangana", "Chhattisgarh", "Madhya Pradesh", "Odisha",
    "Bihar", "Andhra Pradesh", "Jammu and Kashmir", "Arunachal Pradesh", "Puducherry", "Uttarakhand",
    "Andaman and Nicobar Islands", "Nagaland", "Meghalaya", "Sikkim", "Mizoram", "Ladakh", "Manipur", "Lakshadweep",
)
PLACE_ALIASES = {
    r"pondicherry": "Puducherry", r"\bdaman\b|\bdiu\b|dadra|silvassa": "Dadra and Nagar Haveli and Daman and Diu",
    r"andaman|nicobar|port blair": "Andaman and Nicobar Islands", r"\bgoa\b": "Goa", r"\bleh\b": "Ladakh",
}
# STATE_ALIASES' short forms ("up", "mp", "ap" ...) also match everyday words ("set up a company"); for routing they
# count only in capitals or with dots (UP, U.P., M.P., J&K), read from the question as written
SHORT_FORMS = {
    r"\bU\.?P\b\.?": "Uttar Pradesh", r"\bM\.?P\b\.?": "Madhya Pradesh", r"\bT\.?N\b\.?": "Tamil Nadu",
    r"\bA\.?P\b\.?": "Andhra Pradesh", r"\bW\.?B\b\.?": "West Bengal", r"\bJ ?& ?K\b": "Jammu and Kashmir",
}
_SHORT_ALIAS = re.compile(r"^\\b[a-z]\\\.\?[a-z]\\\.\?\\b")


def place_rules(question, old_codes_apply=False):
    """The State/UT, type and repeal rules of a question WITHOUT any chunk file (used to decide, before anything is
    loaded, whether the owner's store is searched at all). Types and repeal as MetadataFilter.rules(); places: every
    State/UT name of the store, the long aliases, and short forms only in capitals. CENTRAL_DEFAULT semantics:
    rules["states"] empty means no State/UT named."""
    f = MetadataFilter.__new__(MetadataFilter)
    f.corrections, f.table, f.states, f.central_default = {}, {}, set(), True
    rules = f.rules(question, old_codes_apply)              # types and repeal; the places are found below
    low = question.casefold()
    named = {s for s in STORE_PLACES if s.casefold() in low}
    for pattern, place in STATE_ALIASES.items():
        long_forms = "|".join(p for p in pattern.split("|") if not _SHORT_ALIAS.match(p) and not p.startswith("j ?&"))
        if long_forms and re.search(long_forms, low):
            named.add(place)
    named |= {v for pattern, v in PLACE_ALIASES.items() if re.search(pattern, low)}
    named |= {v for pattern, v in SHORT_FORMS.items() if re.search(pattern, question)}
    rules["states"] = named
    return rules


def heading_overlap(question, heading, act_title):
    """Share of the question's content words found in the section heading and Act title (owner's +0.15 boost)."""
    asked = {w for w in WORD.findall(question.casefold()) if w not in STOP}
    if not asked:
        return 0.0
    have = {w[:6] for w in WORD.findall(f"{heading or ''} {act_title or ''}".casefold())}
    return len({w for w in asked if w[:6] in have}) / len(asked)
