"""Answers a lawyer has approved, shown again when the same question is asked.

"Same" is strict on purpose: the same words (ignoring punctuation, capitals, "a/an/the/please"),
the same state, and the same side of 1 July 2024. A question put differently is treated as new,
because a near match can be a different legal question ("theft" and "robbery").
"""
import hashlib
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

from jallad_brain import NEW_CODES_FROM, looks_unfinished

FOLDER = Path(os.environ.get("NYAYA_STATE_DIR") or Path(__file__).parent) / "saved_answers"
IGNORED = {"a", "an", "the", "please", "pls", "plz", "kindly", "sir", "madam"}


def normalise(text):
    words = re.findall(r"[\w'ऀ-ॿ]+", (text or "").casefold())
    return " ".join(w for w in words if w not in IGNORED)


def signature(case):
    """What has to agree before an old answer may be shown for a new question."""
    original = case.get("facts", [""])[0]
    texts = [case.get("understood", "")]
    if not case.get("follow_up") and not looks_unfinished(original):    # "and the punishment?" means nothing alone
        texts.append(original)
    when = case.get("date")
    return {"keys": sorted({normalise(t) for t in texts if normalise(t)}),
            "place": case.get("place", ""),
            "period": "old codes" if when and date.fromisoformat(when) < NEW_CODES_FROM else "new codes"}


def entries():
    found = [json.loads(p.read_text(encoding="utf-8")) for p in FOLDER.glob("*.json")] if FOLDER.is_dir() else []
    return sorted(found, key=lambda e: e["approved"], reverse=True)


def find(case):
    wanted = signature(case)
    for entry in entries():                                             # newest approval wins
        match = entry["match"]
        if (entry.get("written") or {}).get("version") != 2:            # written in the old shape
            continue
        if (match["place"], match["period"]) == (wanted["place"], wanted["period"]) \
                and set(match["keys"]) & set(wanted["keys"]):
            return entry
    return None


def save(ticket):
    """Keep what the person was shown. Returns False for tickets too old to be matched."""
    if not ticket.get("case"):
        return False
    match = signature(ticket["case"])
    entry_id = hashlib.sha1(json.dumps(match, sort_keys=True).encode()).hexdigest()[:10]
    entry = {"id": entry_id, "match": match, "question": ticket["question"],
             "approved": ticket.get("decided") or datetime.now().isoformat(timespec="seconds"),
             **{key: ticket.get(key) for key in ("written", "view", "warnings", "answer", "note", "helplines")}}
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{entry_id}.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def remove(entry_id):
    path = FOLDER / f"{entry_id}.json"
    if not entry_id.isalnum() or not path.is_file():
        return False
    path.unlink()
    return True
