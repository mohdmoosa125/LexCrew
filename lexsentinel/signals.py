"""An optional way for the chatbot to tell LexSentinel "I was asked for a law I do not hold".

Not connected yet: nothing in the chatbot calls this. It is the agreed interface for later
(Phase 7), built so that connecting it can never hurt the chatbot:

  * `record()` never raises and never waits long. If LexSentinel is broken, it returns False;
  * only the name of the law is kept ("Section 302, Indian Penal Code"). Never the question,
    never who asked. Text that does not look like a legal reference is refused.

    from lexsentinel import signals
    signals.record("Section 302 (Indian Penal Code)")
"""
import hashlib
import re
import sqlite3

from . import config, store

LEGAL = re.compile(r"\b(Act|Code|Sanhita|Adhiniyam|Ordinance|Rules|Regulations|Section|Sections|Article|Constitution|"
                   r"S\.?C\.?C|S\.?C\.?R|AIR|INSC)\b|\sv\.?\s", re.IGNORECASE)
PREFIX = re.compile(r"^\s*NOT IN THE LAW LIBRARY:\s*", re.IGNORECASE)      # the note researchers.py writes


def record(reference, kind="law_not_held", source="chatbot", paths=None):
    """Remember that a named law was asked for and not found. True if saved. Never raises."""
    try:
        text = " ".join(PREFIX.sub("", str(reference)).split())
        if not text or len(text) > 160 or not LEGAL.search(text):
            return False
        paths = paths or config.Paths()
        if not paths.db.is_file():                           # LexSentinel was never run: nothing to tell
            return False
        key = hashlib.sha1(f"{kind}|{text.casefold()}".encode("utf-8")).hexdigest()[:16]
        db = sqlite3.connect(paths.db, timeout=2)
        store.lock(db)            # even here, only lexsentinel_* tables can be written
        try:
            with db:
                db.execute("INSERT INTO lexsentinel_signals(signal_key, kind, reference, source, first_seen, last_seen) "
                           "VALUES(?,?,?,?,datetime('now','localtime'),datetime('now','localtime')) "
                           "ON CONFLICT(signal_key) DO UPDATE SET last_seen=excluded.last_seen, times=times+1",
                           (key, kind, text, source))
        finally:
            db.close()
        return True
    except Exception:                                        # the chatbot must never fail because of LexSentinel
        return False


def pending(db, top=20):
    return [dict(r) for r in db.execute("SELECT reference, kind, times, last_seen FROM lexsentinel_signals ORDER BY times DESC LIMIT ?", (top,))]
