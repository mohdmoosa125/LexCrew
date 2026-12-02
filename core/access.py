"""Who may use the lawyer's desk and the Settings page: passwords, login sessions and an audit log.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" access.py set-password            (the lawyer's password)
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" access.py set-password admin      (a separate one for Settings)

Two roles. "lawyer" reads held questions, approves or rejects them and manages saved answers.
"admin" changes which model each agent uses. With only a lawyer password, that one login has both roles.
With no password set, every protected call is refused.

Only a salted, slow hash of each password is kept, in the .env file (LAWYER_PASSWORD_HASH and
ADMIN_PASSWORD_HASH). No password, setup code or session token is written to a log or sent back by a call.
Logins live in memory only, so restarting the app logs everyone out.

The audit log (audit/lawyer_actions.jsonl) says who did what and when. It never holds a question,
an answer, a note or a password.
"""
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

import llm

try:                                            # the command line below works without the web libraries
    from fastapi import HTTPException, Request
except ImportError:                             # pragma: no cover
    HTTPException = Request = None

ITERATIONS = 600_000                # PBKDF2-HMAC-SHA256 rounds for a new password
LEAST_ITERATIONS = 200_000          # a stored hash with fewer rounds is not accepted
MIN_LENGTH, MAX_LENGTH = 10, 200    # the upper limit stops someone making the server hash a huge text
KEYS = {"lawyer": "LAWYER_PASSWORD_HASH", "admin": "ADMIN_PASSWORD_HASH"}
ROLES = tuple(KEYS)

COOKIE = "lexcrew_session"
IDLE_LIMIT = 30 * 60                # seconds without use before a login ends
TOTAL_LIMIT = 8 * 60 * 60           # seconds after which a login ends whatever happens
MOST_SESSIONS = 20
# Wrong passwords (and wrong setup codes). Everyone on this computer shares one counter, so the
# numbers are chosen to make it slow, not instant, for anyone to lock the lawyer out:
FREE_FAILURES = 5                   # the first 5 wrong tries in the window need no wait (typing mistakes)
FIRST_PAUSE, LONGEST_PAUSE = 2, 60  # from the 6th: wait 2 s before the next try, doubling up to 60 s
LOCK_AFTER = 15                     # the 15th wrong try in the window locks every try ...
FAILURE_WINDOW = 15 * 60            # ... the window: wrong tries older than 15 minutes are forgotten
LOCK_TIME = 5 * 60                  # ... for 5 minutes. After that the right password works at once.
# Reaching the lock takes about 5 minutes of wrong tries (2+4+8+16+32+60+60+60+60 s of waiting),
# and between the waits the right password still gets in. At most 15 guesses per about 10 minutes.
LIST_AUDIT_EVERY = 60               # the desk asks for the list every 3 seconds; log that once a minute
CHANGING = ("POST", "PUT", "PATCH", "DELETE")

NOT_SET = ("No password has been set yet. Set one first: open the Lawyer page and use the setup code "
           "shown in the app's console window.")
NOT_LOGGED_IN = "Please log in on the Lawyer page first."

_lock = threading.Lock()            # guards the three things below
_one_try = threading.Lock()         # one password or setup-code check at a time, so tries cannot be raced
_sessions = {}                      # sha256 of the token -> {roles, csrf, created, last, stamp, listed}
_setup = {"code": None}             # the one-time setup code, kept in memory only


def _now():
    return time.time()


# ------------------------------------------------------------------ passwords

def hash_password(password):
    """A text safe to store: pbkdf2_sha256$<rounds>$<salt hex>$<hash hex>. The password cannot be got back from it."""
    if not isinstance(password, str) or len(password) < MIN_LENGTH:
        raise ValueError(f"the password must be at least {MIN_LENGTH} characters long")
    if len(password) > MAX_LENGTH:
        raise ValueError(f"the password must be at most {MAX_LENGTH} characters long")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify(password, stored):
    """True only if `password` is the one `stored` was made from. Anything malformed is simply False."""
    try:
        kind, rounds, salt, digest = (stored or "").split("$")
        rounds, salt, digest = int(rounds), bytes.fromhex(salt), bytes.fromhex(digest)
    except (ValueError, AttributeError):
        return False
    if kind != "pbkdf2_sha256" or not LEAST_ITERATIONS <= rounds <= 10_000_000 or not salt or not digest:
        return False
    if not isinstance(password, str) or not password or len(password) > MAX_LENGTH:
        return False
    found = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(found, digest)


def _stored():
    env = llm.read_env()
    return {role: env.get(key, "") for role, key in KEYS.items()}


def login_off():
    """The owner's switch (2026-12-01): ACCESS_LOGIN=off in .env opens the lawyer's desk and Settings to anyone who
    can reach the app on this computer, with no password. Remove the line (or set it to on) to bring the login back."""
    return (llm.read_env().get("ACCESS_LOGIN") or "").strip().lower() == "off"


_OPEN = {"id": "no-login", "roles": list(ROLES), "csrf": "no-login", "created": 0.0, "last": 0.0, "stamp": None, "listed": 0.0}


def configured():
    """Has a lawyer password been set? Until then nothing protected can be used."""
    return login_off() or bool(_stored()["lawyer"])


def set_password(role, password):
    if role not in KEYS:
        raise ValueError("unknown role")
    llm.write_env({KEYS[role]: hash_password(password)})


def _roles_for(password):
    """Which roles this password opens. Every stored hash is checked every time."""
    stored = _stored()
    lawyer = verify(password, stored["lawyer"])
    admin = verify(password, stored["admin"]) if stored["admin"] else lawyer
    return [role for role, right in (("lawyer", lawyer), ("admin", admin)) if right]


# ------------------------------------------------------------------ too many wrong tries

class Throttle:
    """Wrong tries: a few are free, then a short wait that grows after each one, then a full lock
    (see the numbers above). One counter for everyone: every caller is on this computer (127.0.0.1),
    so there is nothing to tell people apart by. A right try clears the count."""

    def __init__(self):
        self.failures, self.locked_until, self.pause_until = [], 0.0, 0.0

    def locked(self):
        return _now() < self.locked_until

    def wait(self):
        """Whole seconds still to wait (the lock or the short pause), or 0."""
        left = max(self.locked_until, self.pause_until) - _now()
        return max(1, math.ceil(left)) if left > 0 else 0

    def failed(self):
        now = _now()
        self.failures = [t for t in self.failures if now - t < FAILURE_WINDOW] + [now]
        count = len(self.failures)
        if count >= LOCK_AFTER:
            self.locked_until, self.pause_until, self.failures = now + LOCK_TIME, 0.0, []
        elif count > FREE_FAILURES:
            self.pause_until = now + min(FIRST_PAUSE * 2 ** (count - FREE_FAILURES - 1), LONGEST_PAUSE)

    def worked(self):
        self.failures, self.pause_until = [], 0.0


login_tries, setup_tries = Throttle(), Throttle()


def _refuse_if_locked(tries, request):
    seconds = tries.wait()
    if not seconds:
        return
    if tries.locked():
        audit("denied", request, reason="too_many_tries")
        minutes = max(1, round(seconds / 60))
        message = f"Too many wrong tries. Please wait about {minutes} minute{'' if minutes == 1 else 's'} and try again."
    else:
        audit("denied", request, reason="wait_after_wrong_try")
        message = f"Too many wrong tries. Please wait {seconds} second{'' if seconds == 1 else 's'} and try again."
    raise HTTPException(429, message, headers={"Retry-After": str(seconds)})


# ------------------------------------------------------------------ the audit log

def audit_path():
    return Path(os.environ.get("NYAYA_STATE_DIR") or Path(__file__).resolve().parents[1] / "library") / "audit" / "lawyer_actions.jsonl"


def _short(text, limit=40):
    """Only short plain ids go in the log, so nobody's words can end up there."""
    text = str(text)
    return text if len(text) <= limit and text.replace("_", "").isalnum() else None


def audit(action, who=None, item=None, reason=None):
    """Add one line. `who` is a session (from require), a request, or None. Never pass text a person typed."""
    session = None
    if isinstance(who, dict):
        session = who.get("id")
    elif who is not None:
        token = who.cookies.get(COOKIE)
        session = _key(token)[:12] if token else None
    line = {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "action": action, "session": session}
    if item is not None:
        line["id"] = _short(item)
    if reason:
        line["reason"] = reason
    try:
        path = audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")
    except OSError as error:                    # a full disk must not stop the lawyer working
        logging.warning("could not write the audit log (%s): %s", action, type(error).__name__)


# ------------------------------------------------------------------ logins (sessions)

def _key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _alive(session, now):
    return (now - session["last"] <= IDLE_LIMIT and now - session["created"] <= TOTAL_LIMIT
            and session["stamp"] == _stored())  # changing a password ends the logins made with the old one


def _open_session(roles):
    token, now = secrets.token_urlsafe(32), _now()      # 32 random bytes
    session = {"id": _key(token)[:12], "roles": list(roles), "csrf": secrets.token_urlsafe(32),
               "created": now, "last": now, "stamp": _stored(), "listed": 0.0}
    with _lock:
        for key in [k for k, s in _sessions.items() if not _alive(s, now)]:
            del _sessions[key]
        while len(_sessions) >= MOST_SESSIONS:
            del _sessions[min(_sessions, key=lambda k: _sessions[k]["created"])]
        _sessions[_key(token)] = session
    return token, session


def current(request, touch=False):
    """The login this request belongs to, or None. `touch` counts the request as use (for the idle limit)."""
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 200:
        return None
    key, now = _key(token), _now()
    with _lock:
        session = _sessions.get(key)
        if session is None:
            return None
        if not _alive(session, now):
            del _sessions[key]
            return None
        if touch:
            session["last"] = now
        return session


def _set_cookie(response, token):
    # No Secure flag: the app is served over plain http on 127.0.0.1 only, and a browser would
    # refuse to send a Secure cookie there. HttpOnly keeps page scripts from reading it;
    # SameSite=Strict stops other websites' pages from sending it. No Max-Age: it ends with the browser.
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/", secure=False)


def status(request):
    session = _OPEN if login_off() else current(request)
    return {"configured": configured(), "logged_in": bool(session), "roles": session["roles"] if session else [],
            "csrf": session["csrf"] if session else None, "separate_admin": bool(_stored()["admin"])}


def login(request, response, password):
    if not configured():
        audit("denied", request, reason="no_password_set")
        raise HTTPException(403, NOT_SET)
    with _one_try:
        _refuse_if_locked(login_tries, request)
        roles = _roles_for(password)
        if not roles:
            login_tries.failed()
            audit("login_failed", request)
            raise HTTPException(401, "That password is not right.")
        login_tries.worked()
    _drop(request)                                      # a new login never reuses an old token
    token, session = _open_session(roles)
    _set_cookie(response, token)
    audit("login_ok", session)
    return {"ok": True, "roles": session["roles"], "csrf": session["csrf"]}


def _drop(request):
    token = request.cookies.get(COOKIE)
    if token:
        with _lock:
            _sessions.pop(_key(token), None)


def logout(request, response):
    session = current(request)
    if session:
        _check_csrf(request, session)
    _drop(request)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    if session:
        audit("logout", session)
    return {"ok": True}


# ------------------------------------------------------------------ first-time setup

def new_setup_code():
    """Make the one-time code webapp.main() prints in the console window. Kept in memory only."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # no 0/O or 1/I, easy to read and type
    code = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))     # 80 random bits
    with _lock:
        _setup["code"] = code
    return code


def _plain(code):
    return "".join(ch for ch in str(code).upper() if ch.isalnum())


def setup(request, code, password):
    """Set the first lawyer password with the code from the console window. Works once."""
    if configured():
        audit("denied", request, reason="already_set")
        raise HTTPException(409, "A password is already set. Log in with it. To change it, run: "
                                 "python core/access.py set-password")
    with _one_try:
        _refuse_if_locked(setup_tries, request)
        with _lock:
            wanted = _setup["code"]
        if not wanted:
            audit("denied", request, reason="no_setup_code")
            raise HTTPException(403, "There is no setup code right now. Close the app and start it again: "
                                     "a new code appears in its console window.")
        if not hmac.compare_digest(_plain(code).encode(), _plain(wanted).encode()):
            setup_tries.failed()
            audit("denied", request, reason="wrong_setup_code")
            raise HTTPException(403, "That setup code is not right. Copy it from the app's console window.")
        try:
            hashed = hash_password(password)
        except ValueError as error:
            raise HTTPException(400, str(error)[:1].upper() + str(error)[1:] + ".")
        try:
            llm.write_env({KEYS["lawyer"]: hashed})
        except OSError:
            logging.warning("could not save the password to the settings file")
            raise HTTPException(500, "The password could not be saved. Check that the .env file can be written.")
        with _lock:
            _setup["code"] = None                       # used: it never works again
        setup_tries.worked()
    audit("setup", request)
    return {"ok": True}


# ------------------------------------------------------------------ what the protected calls use

def _check_csrf(request, session):
    sent = request.headers.get("x-csrf-token") or ""
    if not hmac.compare_digest(sent.encode("utf-8", "replace"), session["csrf"].encode()):
        audit("denied", session, reason="bad_csrf")
        raise HTTPException(403, "This page is out of date. Reload it and try again.")


def require(role):
    """A FastAPI dependency: the caller must be logged in, have `role`, and (when changing something)
    send the login's x-csrf-token header. Gives the endpoint the session, for audit()."""
    if role not in ROLES:
        raise ValueError("unknown role")

    def dependency(request: Request):
        if login_off():                                  # the owner switched the login off: everything is still audited
            return _OPEN
        if not configured():
            audit("denied", request, reason="no_password_set")
            raise HTTPException(403, NOT_SET)
        # the desk's own 3-second check says "x-idle: 1" when nobody touched the page, so an
        # unattended page does not keep its login alive
        session = current(request, touch=request.headers.get("x-idle") != "1")
        if session is None:
            audit("denied", request, reason="not_logged_in")
            raise HTTPException(401, NOT_LOGGED_IN)
        if role not in session["roles"]:
            audit("denied", session, reason=f"needs_{role}")
            raise HTTPException(403, "This login may not do that. Log in with the settings (admin) password."
                                if role == "admin" else "This login may not do that. Log in with the lawyer's password.")
        if request.method in CHANGING:
            _check_csrf(request, session)
        return session

    return dependency


def audit_list(session):
    """Log "looked at the waiting list" at most once a minute per login (the desk asks every 3 seconds)."""
    now = _now()
    with _lock:
        due = now - session["listed"] >= LIST_AUDIT_EVERY
        if due:
            session["listed"] = now
    if due:
        audit("ticket_list", session)


# ------------------------------------------------------------------ command line

def main(arguments):
    import getpass
    if not arguments or arguments[0] != "set-password" or len(arguments) > 2 or arguments[1:] not in ([], *([r] for r in ROLES)):
        print("Use:  python core/access.py set-password [lawyer|admin]")
        return 2
    role = arguments[1] if len(arguments) == 2 else "lawyer"
    if role == "admin" and not configured():
        print("Set the lawyer password first:  python core/access.py set-password")
        return 1
    print(f"Setting the {role} password (at least {MIN_LENGTH} characters). Nothing shows while you type.")
    first = getpass.getpass("New password: ")
    if first != getpass.getpass("Type it again: "):
        print("The two did not match. Nothing was changed.")
        return 1
    try:
        set_password(role, first)
    except ValueError as error:
        print(f"Not saved: {error}.")
        return 1
    audit("setup", None, reason=f"command_line_{role}")
    print(f"Saved. The {role} password is set. Anyone logged in with the old one has been logged out.")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
