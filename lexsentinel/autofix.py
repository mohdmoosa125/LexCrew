"""The repair engine: develop a correction for a detected technical problem in isolation, and offer it for review.

Given a problem (normally a failing or regressed test), it

  1. builds a separate workspace: a new git branch lexsentinel/auto/<id>-<name> in a new folder OUTSIDE the project
     (git worktree), copies the current LexSentinel files into it and commits them there as a baseline;
  2. checks that the problem really shows there (its tests fail);
  3. asks a "developer" (by default the local model, through the chatbot's own llm.ask) for a small edit;
  4. refuses the edit unless it stays inside the allowed files and size, then runs the problem's tests and the whole suite;
  5. on success commits the edit on that branch and writes a patch file for a person to read.

It never merges, never deploys, never touches the project's own folder, index or current branch, and stops after a
fixed number of attempts. The same problem with the same evidence is not attempted twice. What it did is kept in
lexsentinel_fixes and in the history. A person decides whether the patch is applied.
"""
import ast
import difflib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config, store
from .config import log

AGENT = "SENTINEL"
ACTOR = "autofix"
BRANCH_PREFIX = "lexsentinel/auto/"
IDENTITY = ("-c", "user.name=LexSentinel autofix", "-c", "user.email=lexsentinel@localhost",
            "-c", "core.autocrlf=false", "-c", "core.safecrlf=false")
ALLOWED_GIT = {"add", "commit", "diff", "status", "rev-parse", "log"}      # in the workspace; plus one "worktree add"
BLOCKING = ("working", "ready_for_review", "failed")       # a problem in one of these is not attempted again as it is
DEFAULT_TIMEOUTS = {"step": 3600, "pytest": 1800, "developer": 600, "git": 120}
DEFAULT_OVERLAY = ["lexsentinel"]
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache"}
SKIP_FILES = ("*.pyc", "*.pyo", "*.log", "*.lock")
OUTPUT_TAIL = 6000
STALE_HOURS = 6
MODEL_UNAVAILABLE = "the local model could not be used"


class GitError(Exception):
    """A git command failed, timed out, or was not one this module is allowed to run."""


class Refused(Exception):
    """A proposed change that the guards do not allow. kind: 'guard_refused' or 'edit_failed'."""

    def __init__(self, reason, kind="guard_refused"):
        super().__init__(reason)
        self.kind = kind


# ------------------------------------------------------------------ git, limited to what isolation needs

def _git(where, *args, timeout=120, binary=False, new_worktree=False):
    """Run one git command. Only the commands in ALLOWED_GIT, and only inside a workspace folder; the single
    exception is 'worktree add', which is how the workspace is made. Never changes git's settings."""
    if new_worktree:
        if args[:2] != ("worktree", "add"):
            raise GitError(f"not allowed: git {' '.join(args[:2])}")
        command = ["git", "-C", str(where), *args]
    else:
        if not args or args[0] not in ALLOWED_GIT:
            raise GitError(f"not allowed: git {args[0] if args else ''}")
        if not (Path(where) / ".git").is_file():           # a worktree has a .git FILE; the project itself has a folder
            raise GitError(f"{where} is not an isolated workspace; git is not run there")
        command = ["git", "-C", str(where), *IDENTITY, *args]
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise GitError(f"git {args[0]} did not finish in {timeout} seconds") from None
    except OSError as error:
        raise GitError(f"git could not be started: {error}") from None
    if done.returncode:
        raise GitError(f"git {' '.join(args[:2])} failed: {done.stderr.decode('utf-8', 'replace').strip()[-600:]}")
    return done.stdout if binary else done.stdout.decode("utf-8", "replace").strip()


# ------------------------------------------------------------------ the rules for a proposed change

def _glob(parts, pattern):
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return any(_glob(parts[i:], pattern[1:]) for i in range(len(parts) + 1))
    return bool(parts) and fnmatch.fnmatchcase(parts[0], pattern[0]) and _glob(parts[1:], pattern[1:])


def matches(rel, patterns):
    """Does a relative path fit one of the patterns? '*' stays inside one folder ('a/*.py' does not fit 'a/b/c.py')."""
    parts = rel.lower().split("/")
    return any(_glob(parts, str(p).lower().replace("\\", "/").split("/")) for p in patterns or [])


def is_test_file(rel):
    parts = rel.lower().split("/")
    name = parts[-1]
    return (any(p in ("tests", "test") for p in parts[:-1]) or name.startswith("test_") or name.endswith("_test.py")
            or name == "conftest.py")


def _forbidden(rel):
    name = rel.lower().rsplit("/", 1)[-1]
    if name.startswith(".env") or name.endswith(".env"):
        return "the private settings file is never edited"
    if name.endswith(".json"):
        return "policy and data files (.json) are never edited"
    return None


def _inside(worktree, name):
    """The file a proposal names, as (relative path, full path). Refused unless it is plainly inside the workspace."""
    if not isinstance(name, str) or not name.strip():
        raise Refused("a change names no file")
    raw = name.strip().replace("\\", "/")
    if raw.startswith(("/", "~")) or ":" in raw:
        raise Refused(f"'{name}' is not a path inside the workspace")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if not parts or ".." in parts or any(p.lower() == ".git" or p != p.rstrip(". ") for p in parts):
        raise Refused(f"'{name}' is not a path inside the workspace")
    root = Path(worktree).resolve()
    target = (root / "/".join(parts)).resolve()
    if target == root or not target.is_relative_to(root):
        raise Refused(f"'{name}' leads outside the workspace")
    return target.relative_to(root).as_posix(), target


def _changed_lines(old, new):
    count = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False).get_opcodes():
        if tag != "equal":
            count += (i2 - i1) + (j2 - j1)
    return count


def plan_change(worktree, proposal, policy):
    """Check a developer's proposal against every rule WITHOUT writing anything.
    Returns {"files": {relative path: (full path, old bytes or None, new bytes)}, "changed_lines": n}; raises Refused."""
    if not isinstance(proposal, dict):
        raise Refused("the proposal is not in the form asked for", "edit_failed")
    edits, new_files = proposal.get("edits") or [], proposal.get("new_files") or []
    if not isinstance(edits, list) or not isinstance(new_files, list) or not all(isinstance(e, dict) for e in edits + new_files):
        raise Refused("the proposal is not in the form asked for", "edit_failed")
    if not edits and not new_files:
        raise Refused("the proposal changes nothing", "edit_failed")
    texts, origin, files = {}, {}, {}
    for edit in edits:
        rel, full = _inside(worktree, edit.get("file"))
        why = _forbidden(rel)
        if why:
            raise Refused(f"{rel}: {why}")
        if is_test_file(rel):
            raise Refused(f"{rel}: an existing test is never changed to make it pass")
        if not matches(rel, policy.get("may_edit")):
            raise Refused(f"{rel}: not one of the files the policy allows to be edited")
        if not full.is_file():
            raise Refused(f"{rel}: there is no such file", "edit_failed")
        if rel not in texts:
            data = full.read_bytes()
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused(f"{rel}: not a text file") from None
            origin[rel] = (full, data, "\r\n" in text)
            texts[rel] = text.replace("\r\n", "\n")
        find, replace = edit.get("find"), edit.get("replace")
        if not isinstance(find, str) or not isinstance(replace, str) or not find:
            raise Refused(f"{rel}: the text to find is empty", "edit_failed")
        find, replace = find.replace("\r\n", "\n"), replace.replace("\r\n", "\n")
        seen = texts[rel].count(find)
        if seen != 1:
            raise Refused(f"{rel}: the text to find occurs {seen} times in the file; it must occur exactly once "
                          "(copy it exactly, with its indentation)", "edit_failed")
        texts[rel] = texts[rel].replace(find, replace)
    total = 0
    for rel, text in texts.items():
        full, data, crlf = origin[rel]
        old = data.decode("utf-8").replace("\r\n", "\n")
        if text == old:
            continue
        total += _changed_lines(old, text)
        files[rel] = (full, data, (text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    for item in new_files:
        rel, full = _inside(worktree, item.get("file"))
        why = _forbidden(rel)
        if why:
            raise Refused(f"{rel}: {why}")
        if full.exists() or rel in files:
            raise Refused(f"{rel}: the file exists already; an existing file is never replaced")
        if not matches(rel, policy.get("may_add")):
            raise Refused(f"{rel}: not a file the policy allows to be added")
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            raise Refused(f"{rel}: the new file is empty", "edit_failed")
        total += len(content.splitlines())
        files[rel] = (full, None, content.encode("utf-8"))
    if not files:
        raise Refused("the proposal changes nothing", "edit_failed")
    limit = int(policy.get("max_changed_lines", 80))
    if total > limit:
        raise Refused(f"the change touches {total} lines; the policy allows {limit}")
    return {"files": files, "changed_lines": total}


def _write(plan):
    for full, _, new in plan["files"].values():
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(new)


def _restore(plan):
    """Put every file back exactly as it was before the attempt (plain file writes; git is not used to undo)."""
    for full, old, _ in plan["files"].values():
        if old is None:
            full.unlink(missing_ok=True)
        else:
            full.write_bytes(old)


def _fingerprints(worktree, overlay):
    """sha256 of every file an attempt must leave alone (tests, .json, .env) in the copied folders."""
    found = {}
    root = Path(worktree)
    for entry in overlay:
        start = root / entry
        for path in ([start] if start.is_file() else start.rglob("*") if start.is_dir() else []):
            if path.is_file() and not SKIP_DIRS & set(path.relative_to(root).parts):
                rel = path.relative_to(root).as_posix()
                if is_test_file(rel) or _forbidden(rel):
                    found[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


# ------------------------------------------------------------------ the workspace

def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40].strip("-") or "fix"


def work_dir(policy):
    chosen = policy.get("work_dir")
    if chosen:
        return Path(chosen)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "LexSentinel" / "work"


def _overlay_entries(policy):
    entries = []
    for entry in policy.get("overlay") or DEFAULT_OVERLAY:
        parts = [p for p in str(entry).replace("\\", "/").split("/") if p not in ("", ".")]
        if not parts or ".." in parts or ":" in str(entry) or parts[0].lower() == ".git":
            raise ValueError(f"'{entry}' cannot be copied into a workspace")
        entries.append("/".join(parts))
    return entries


def _copy_overlay(repo, worktree, entries):
    """Copy the project's CURRENT files of the listed folders into the workspace (they may never have been
    committed), leaving out caches, logs and lock files. Only reads the project folder. Returns how many files."""
    copied = 0
    for entry in entries:
        source = repo / entry
        if source.is_symlink() or not source.exists():
            continue
        wanted = set()
        for path in ([source] if source.is_file() else sorted(source.rglob("*"))):
            rel = path.relative_to(repo)
            if (not path.is_file() or path.is_symlink() or SKIP_DIRS & set(rel.parts)
                    or any(fnmatch.fnmatch(path.name.lower(), p) for p in SKIP_FILES)):
                continue
            target = worktree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            wanted.add(rel.as_posix())
            copied += 1
        mirror = worktree / entry
        if mirror.is_dir():                                 # a file deleted in the project is deleted in the copy too
            for path in sorted(mirror.rglob("*")):
                rel = path.relative_to(worktree)
                if path.is_file() and not SKIP_DIRS & set(rel.parts) and rel.as_posix() not in wanted:
                    path.unlink()
    return copied


def pytest_runner(repo, suite="lexsentinel/tests"):
    """The default way to run tests in a workspace: pytest as a separate program that cannot reach the real library
    at all. The unit tests build and write their own tiny library in a temp folder, so read-only mode would fail them
    (found on the real drill, 2026-12-01); instead the library root is the workspace itself, where there is no library.
    The real library is only read later, read-only, by `validate`."""
    def run(worktree, node_ids, timeout):
        env = dict(os.environ, LEXSENTINEL_LIBRARY_ROOT=str(worktree), LEXSENTINEL_TESTRUN="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONUTF8="1")
        env.pop("LEXSENTINEL_READONLY", None)
        env.pop("LEXSENTINEL_REAL", None)
        env.pop("PYTEST_CURRENT_TEST", None)
        env.pop("PYTEST_ADDOPTS", None)
        command = [sys.executable, "-B", "-m", "pytest", *(node_ids or [suite]), "-v", "--tb=short", "-p", "no:cacheprovider",
                   "-o", "console_output_style=classic"]
        try:
            done = subprocess.run(command, cwd=str(worktree), env=env, capture_output=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"passed": False, "failed": [], "output": f"the tests did not finish in {timeout} seconds", "tests": {},
                    "timed_out": True}
        output = (done.stdout + done.stderr).decode("utf-8", "replace")
        tests = parse_pytest(output)
        failed = [n for n, o in tests.items() if o in ("failed", "error")]
        return {"passed": done.returncode == 0 and not failed, "failed": failed, "output": output[-OUTPUT_TAIL:],
                "tests": tests, "returncode": done.returncode}
    return run


_OUTCOME = re.compile(r"^(\S.*?) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\s*(?:\[\s*\d+%\])?\s*$")
_WORSE = {"error": 5, "failed": 4, "xpass": 3, "passed": 2, "xfail": 1, "skipped": 0}


def parse_pytest(output):
    """{test id: outcome} from pytest -v output. A test that passed but whose clean-up failed counts as error."""
    tests = {}
    for line in output.splitlines():
        found = _OUTCOME.match(line)
        if found and "::" in found.group(1):
            name, outcome = found.group(1).strip(), found.group(2).lower()
            if name not in tests or _WORSE[outcome] > _WORSE[tests[name]]:
                tests[name] = outcome
    return tests


# ------------------------------------------------------------------ the record (lexsentinel_fixes and the history)

def evidence_hash(evidence):
    """A short mark of the evidence that ignores what differs from run to run (timings, memory addresses, temp folders)."""
    text = re.sub(r"0x[0-9a-fA-F]+", "0x#", str(evidence or ""))
    text = re.sub(r"\b\d+(\.\d+)?\s?s(ec(ond)?s?)?\b", "#s", text)
    text = re.sub(r"pytest-\d+", "pytest-#", text)
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:16]


def _latest(db, key, with_refused=False):
    return db.execute("SELECT * FROM lexsentinel_fixes WHERE problem_key=? " + ("" if with_refused else "AND status!='refused' ")
                      + "ORDER BY fix_id DESC LIMIT 1", (key,)).fetchone()


def _stored_hash(row):
    try:
        return json.loads(row["problem"] or "{}").get("evidence_hash")
    except ValueError:
        return None


def should_attempt(db, key, evidence=None):
    """False when this problem was already worked on (being worked on, waiting for review, or failed) and its
    evidence has not changed. Pass the evidence to allow a new attempt once it differs."""
    row = _latest(db, key)
    if row is None or row["status"] not in BLOCKING:
        return True
    return evidence is not None and evidence_hash(evidence) != _stored_hash(row)


def fixes(db, status=None):
    """Every fix, newest first (for status pages)."""
    if status:
        rows = db.execute("SELECT * FROM lexsentinel_fixes WHERE status=? ORDER BY fix_id DESC", (status,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM lexsentinel_fixes ORDER BY fix_id DESC").fetchall()
    return [dict(row) for row in rows]


def _update(db, fix_id, **fields):
    names = ", ".join(f"{name}=?" for name in fields)
    db.execute(f"UPDATE lexsentinel_fixes SET {names} WHERE fix_id=?", (*fields.values(), fix_id))
    db.commit()


def _status(db, fix_id, new, note, **fields):
    old = db.execute("SELECT status FROM lexsentinel_fixes WHERE fix_id=?", (fix_id,)).fetchone()[0]
    note = str(note or "")[:1000]
    if new != "working":
        fields["finished"] = store.now()
    names = "".join(f", {name}=?" for name in fields)
    db.execute(f"UPDATE lexsentinel_fixes SET status=?, note=?{names} WHERE fix_id=?", (new, note, *fields.values(), fix_id))
    store.record(db, "fix", fix_id, "status", old, new, actor=ACTOR, note=note[:500])
    db.commit()
    log.info("event=autofix_status fix=%s status=%s note=%r", fix_id, new, note[:200])


def _row(db, fix_id, attempt_log):
    return {**dict(db.execute("SELECT * FROM lexsentinel_fixes WHERE fix_id=?", (fix_id,)).fetchone()), "attempt_log": attempt_log}


def _problem_json(problem, key, evidence):
    return json.dumps({"key": key, "title": str(problem.get("title") or "")[:300], "tests": list(problem.get("tests") or []),
                       "files": list(problem.get("files") or []), "evidence_hash": evidence_hash(evidence)}, ensure_ascii=False)


def _new_row(db, problem, key, evidence, status, developer, note=None):
    stamp = store.now()
    fix_id = db.execute(
        "INSERT INTO lexsentinel_fixes(problem_key, problem, evidence, status, attempts, developer, created, finished, note) "
        "VALUES(?,?,?,?,0,?,?,?,?)",
        (key, _problem_json(problem, key, evidence), evidence[-20000:], status, developer, stamp,
         None if status == "working" else stamp, note)).lastrowid
    store.record(db, "fix", fix_id, "status", None, status, actor=ACTOR, note=(note or str(problem.get("title") or ""))[:500])
    db.commit()
    return fix_id


def _refuse(db, problem, key, evidence, developer, reason):
    """Record that a problem was not taken up. Asked again with nothing changed, the same record is returned."""
    last = _latest(db, key, with_refused=True)
    if last is not None and last["status"] == "refused" and last["note"] == reason and _stored_hash(last) == evidence_hash(evidence):
        return {**dict(last), "attempt_log": []}
    return _row(db, _new_row(db, problem, key, evidence, "refused", developer, reason), [])


def _close_stale(db, policy):
    """A fix still marked 'working' long after it began was cut off (power cut, crash). It is closed as failed, kept."""
    hours = float(policy.get("stale_hours", STALE_HOURS))
    for row in db.execute("SELECT fix_id, created FROM lexsentinel_fixes WHERE status='working'").fetchall():
        try:
            age = (time.time() - time.mktime(time.strptime(row["created"][:19], "%Y-%m-%dT%H:%M:%S"))) / 3600
        except (TypeError, ValueError):
            continue
        if age > hours:
            _status(db, row["fix_id"], "failed", "the run stopped before it finished; the workspace was kept")


def _summary(result, **extra):
    tests = result.get("tests") or {}
    counts = {}
    for outcome in tests.values():
        counts[outcome] = counts.get(outcome, 0) + 1
    return {"passed": bool(result.get("passed")), "failed": list(result.get("failed") or [])[:50], "counts": counts, **extra}


# ------------------------------------------------------------------ developers

def _timeouts(policy):
    limits = dict(DEFAULT_TIMEOUTS)
    given = policy.get("timeouts_seconds")
    if given is None:
        try:
            given = config.ops_policy().get("timeouts_seconds")
        except (OSError, ValueError):
            given = None
    limits.update({k: v for k, v in (given or {}).items() if isinstance(v, (int, float)) and v > 0})
    return limits


def _call(develop, args, timeout):
    """Call the developer, but do not wait for it longer than the limit."""
    box = {}

    def work():
        try:
            box["value"] = develop(*args)
        except Exception as error:                         # noqa: BLE001  (reported to the caller below)
            box["error"] = error
    thread = threading.Thread(target=work, daemon=True, name="autofix-developer")
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise TimeoutError(f"the developer gave no answer in {timeout} seconds")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _ask():
    """The chatbot's own door to the local model (llm.py in the main project folder), as assist.py uses it."""
    if str(config.ROOT) not in sys.path:
        sys.path.insert(0, str(config.ROOT))
    import llm
    return llm.ask


ANSWER = {"type": "object",
          "properties": {
              "root_cause": {"type": "string", "maxLength": 400},
              "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
              "rewrites": {"type": "array", "maxItems": 2, "items": {
                  "type": "object",
                  "properties": {"file": {"type": "string"}, "function": {"type": "string"}, "new_code": {"type": "string"}},
                  "required": ["file", "function", "new_code"]}},
              "edits": {"type": "array", "maxItems": 4, "items": {
                  "type": "object",
                  "properties": {"file": {"type": "string"}, "find": {"type": "string"}, "replace": {"type": "string"}},
                  "required": ["file", "find", "replace"]}},
              "new_files": {"type": "array", "maxItems": 1, "items": {
                  "type": "object", "properties": {"file": {"type": "string"}, "content": {"type": "string"}},
                  "required": ["file", "content"]}}},
          "required": ["root_cause", "confidence"]}
SYSTEM = (
    "You are a careful Python maintainer. A test fails. You are shown the test output, the test, and source code. "
    "Find the real cause in the SOURCE code and propose the smallest change that makes the test pass without breaking "
    "anything else.\nRules:\n"
    "- Never change a test: the test is right and the source is wrong. An edit whose 'file' is a test file is thrown "
    "away. Only files listed under 'SOURCE YOU MAY CHANGE' can be edited.\n"
    "- Compare what the test expects with what the source produces, and look for the line in the source that produces "
    "the wrong value.\n"
    "- PREFERRED: 'rewrites'. Give the 'file', the name of the 'function' that is wrong, and 'new_code': that whole "
    "function written out again, corrected, with the same indentation and the same name. Change only what is wrong.\n"
    "- Only if a rewrite is impossible use 'edits'. Each edit is an exact find-and-replace: 'find' must be copied character for character from the shown source "
    "(same indentation, same spaces), must be long enough to occur exactly once in the file, and 'replace' is the new text.\n"
    "- 'file' is the path exactly as shown.\n"
    "- Change as few lines as possible. Do not rewrite or reformat code. Do not add features.\n"
    "- root_cause: one or two plain sentences. confidence: high only if the output proves the cause.\n"
    "- If you cannot tell what is wrong, return an empty edits list and say why in root_cause.")
_TRACE = re.compile(r'File "([^"\n]+?\.py)", line (\d+)|((?:[A-Za-z]:)?[^\s:"\'()<>|]+\.py):(\d+)')


def _in_worktree(worktree, name):
    """A path from a traceback as a relative path in the workspace (the output may name the main folder's copy)."""
    parts = [p for p in re.split(r"[\\/]+", name) if p and p != "."]
    for start in range(len(parts)):
        if ":" in parts[start] or parts[start] == "..":
            continue
        candidate = Path(worktree, *parts[start:])
        if candidate.is_file():
            try:
                return candidate.resolve().relative_to(Path(worktree).resolve()).as_posix()
            except ValueError:
                return None
    return None


def _traceback_lines(worktree, text):
    found = {}
    for match in _TRACE.finditer(text or ""):
        rel = _in_worktree(worktree, match.group(1) or match.group(3))
        if rel:
            found.setdefault(rel, set()).add(int(match.group(2) or match.group(4)))
    return found


def _definitions(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            yield node, first, node.end_lineno


def _excerpt(text, lines=(), names=(), cap=5000):
    """The parts of a source file worth showing: the function around each traceback line, else the named functions.
    A small file is shown whole. Returned text is copied exactly from the file (no line numbers inside it)."""
    if len(text) <= cap:
        return text
    rows = text.splitlines()
    spans = []
    try:
        definitions = list(_definitions(ast.parse(text)))
    except (SyntaxError, ValueError):
        definitions = []
    for line in sorted(lines):
        inside = [(last - first, first, last) for node, first, last in definitions
                  if first <= line <= last and not isinstance(node, ast.ClassDef)]
        if inside and min(inside)[0] <= 120:
            spans.append(min(inside)[1:])
        else:
            spans.append((max(1, line - 25), min(len(rows), line + 25)))
    if not spans:
        spans = [(first, last) for node, first, last in definitions if node.name in names and last - first <= 120]
    if not spans:
        spans = [(1, min(len(rows), 80))]
    merged = []
    for first, last in sorted(set(spans)):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(last, merged[-1][1]))
        else:
            merged.append((first, last))
    pieces, used = [], 0
    for first, last in merged:
        piece = "\n".join(rows[first - 1:last])
        if used + len(piece) > cap and pieces:
            break
        pieces.append(f"# ---- lines {first} to {last} ----\n{piece[:cap]}")
        used += len(piece)
    return "\n\n".join(pieces)


def _test_source(worktree, node_id, cap=3000):
    """The failing test's own code: (relative file, text of the test function, whole text of the test file)."""
    file, _, rest = node_id.partition("::")
    path = Path(worktree) / file
    if not path.is_file():
        return file, "", ""
    text = path.read_text(encoding="utf-8", errors="replace")
    name = rest.split("::")[-1].split("[")[0]
    try:
        for node, first, last in _definitions(ast.parse(text)):
            if node.name == name:
                return file, "\n".join(text.splitlines()[first - 1:last])[:cap], text
    except (SyntaxError, ValueError):
        pass
    return file, text[:cap], text


def _imported_files(worktree, test_file, test_text):
    """Source files a test file imports, as relative paths in the workspace."""
    found = []
    try:
        tree = ast.parse(test_text)
    except (SyntaxError, ValueError):
        return found
    package = Path(test_file).parent.parts
    for node in ast.walk(tree):
        modules = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = list(package[:len(package) - node.level + 1]) if node.level else []
            base += (node.module or "").split(".") if node.module else []
            modules = [".".join(base)] + [".".join(base + [alias.name]) for alias in node.names]
        for module in modules:
            rel = module.replace(".", "/") + ".py"
            if module and (Path(worktree) / rel).is_file() and rel not in found:
                found.append(rel)
    return found


def ollama_developer(problem, worktree, feedback, policy):
    """Ask the local model for a correction. Returns the proposal, or None when the model cannot be used."""
    ask = _ask()
    worktree = Path(worktree)
    output = str(feedback or problem.get("evidence") or "")
    test_ids = list(problem.get("tests") or [])
    test_parts, test_text_all, test_files = [], "", []
    for node_id in test_ids[:2]:
        file, source, whole = _test_source(worktree, node_id)
        test_files.append((file, whole))
        test_text_all += source + "\n"
        if source:
            test_parts.append(f"=== {node_id} ===\n{source}")
    lines = _traceback_lines(worktree, output + "\n" + str(problem.get("evidence") or ""))
    wanted = [rel for rel in lines]
    for name in problem.get("files") or []:
        rel = _in_worktree(worktree, str(name))
        if rel and rel not in wanted:
            wanted.append(rel)
    editable = [rel for rel in wanted if matches(rel, policy.get("may_edit")) and not is_test_file(rel)]
    # what the failing line itself calls ("assert ingest.library_name(...) == ...", "where ... = ingest.library_name"):
    # an assertion fails in the test file, so the traceback alone never names the source that is wrong
    failing = " ".join(re.findall(r"(?m)^(?:>|E)\s+(.*)$", output + "\n" + str(problem.get("evidence") or "")))
    focus = {}
    for module, function in re.findall(r"\b([a-z_][a-z0-9_]*)\.([A-Za-z_]\w*)\b", failing):
        for rel in (f"lexsentinel/{module}.py", f"lexsentinel/sources/{module}.py"):
            if (worktree / rel).is_file() and matches(rel, policy.get("may_edit")) and not is_test_file(rel):
                focus.setdefault(rel, set()).add(function)
    editable = list(focus) + [rel for rel in editable if rel not in focus]
    if not editable:                                        # nothing useful in the traceback: what the test imports and uses
        for file, whole in test_files:
            for rel in _imported_files(worktree, file, whole):
                stem = rel.rsplit("/", 1)[-1][:-3]
                if (matches(rel, policy.get("may_edit")) and not is_test_file(rel) and rel not in editable
                        and re.search(rf"\b{re.escape(stem)}\b", test_text_all)):
                    editable.append(rel)
    names = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", test_text_all))
    sources, budget = [], 12000
    for rel in editable[:4]:
        try:
            text = (worktree / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
        except (OSError, UnicodeDecodeError):
            continue
        piece = _excerpt(text, lines.get(rel, ()), focus.get(rel) or names, cap=min(5000, budget))
        sources.append(f"=== {rel} ===\n{piece}")
        budget -= len(piece)
        if budget <= 500:
            break
    user = (f"PROBLEM: {str(problem.get('title') or '')[:300]}\n"
            f"TESTS THAT MUST PASS: {', '.join(test_ids[:10])}\n\n"
            f"TEST OUTPUT AND WHAT WAS TRIED BEFORE:\n{output[-5000:]}\n\n"
            "THE TEST (you may NOT change it):\n" + ("\n\n".join(test_parts) or "(not available)") + "\n\n"
            "SOURCE YOU MAY CHANGE:\n" + ("\n\n".join(sources) or "(no source file could be identified)"))
    tried = _TRIED.get(str(worktree)) or []
    if tried:                                                # what it already proposed here, so it does not propose it again
        user += ("\n\nALREADY TRIED AND STILL FAILING (do NOT answer with any of these again; the correction must be "
                 "different):\n" + "\n---\n".join(tried[-3:]))
    # the local model answers only with whole corrected functions: exact find-and-replace proved too fiddly for it
    schema = {**ANSWER, "properties": {k: v for k, v in ANSWER["properties"].items() if k != "edits"},
              "required": ["root_cause", "confidence", "rewrites"]}
    reply = ask(AGENT, SYSTEM + " Answer with 'rewrites' only; 'edits' is not available to you.", user, schema)
    if reply is None:
        return None
    edits = list(reply.get("edits") or [])
    _TRIED.setdefault(str(worktree), []).extend(str(r.get("new_code") or "")[:800] for r in reply.get("rewrites") or [])
    for rewrite in reply.get("rewrites") or []:              # a whole corrected function becomes one exact replacement
        edit = _rewrite_as_edit(worktree, rewrite)
        if edit:
            edits = [e for e in edits if e.get("file") != edit["file"]] + [edit]
    return {"root_cause": str(reply.get("root_cause") or "")[:1000], "confidence": reply.get("confidence") or "low",
            "edits": edits, "new_files": reply.get("new_files") or []}


def _rewrite_as_edit(worktree, rewrite):
    """{"file", "function", "new_code"} -> {"file", "find": the function's present text, "replace": new_code}; None if the
    function is not in that file. The usual guards then apply to the edit like to any other."""
    rel = _in_worktree(worktree, str(rewrite.get("file") or "")) or str(rewrite.get("file") or "").replace("\\", "/")
    path = Path(worktree) / rel
    name = str(rewrite.get("function") or "").split(".")[-1].strip("()")
    new = str(rewrite.get("new_code") or "")
    if not path.is_file() or not name or not new.strip():
        return None
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    rows = text.split("\n")
    try:
        found = [(first, last) for node, first, last in _definitions(ast.parse(text)) if node.name == name]
    except (SyntaxError, ValueError):
        return None
    if len(found) != 1:
        return None
    first, last = found[0]
    old = "\n".join(rows[first - 1:last])
    indent = rows[first - 1][:len(rows[first - 1]) - len(rows[first - 1].lstrip())]
    lines = new.strip("\n").split("\n")
    if lines and not lines[0].startswith(indent + "def") and lines[0].lstrip().startswith(("def ", "async def ", "class ", "@")):
        lines = [indent + line if line.strip() else line for line in lines]     # the model dropped the indentation
    return {"file": rel, "find": old, "replace": "\n".join(lines)}


_TRIED = {}                                                  # workspace -> corrections the model already proposed there
DEVELOPERS = {"ollama": ollama_developer}


def _developer(developer, policy):
    if developer is None:
        developer = policy.get("developer") or "ollama"
    if callable(developer):
        return getattr(developer, "__name__", "custom"), developer
    return str(developer), DEVELOPERS.get(str(developer))


# ------------------------------------------------------------------ one attempt at one problem

def attempt(paths, problem, developer=None, repo=None, policy=None, run_tests=None):
    """Try to correct one problem in an isolated workspace. Returns the lexsentinel_fixes row as a dict, with
    "attempt_log". The result is a patch for a person to review, never a change to the project itself.

    problem: {"key", "title", "evidence", "tests": [pytest ids that must pass], "files": optional suspects}."""
    if store.readonly():
        raise store.ReadOnly("'autofix' records what it does, and this is a read-only run")
    repo = Path(repo or config.ROOT).resolve()
    policy = dict(policy if policy is not None else config.ops_policy().get("implement") or {})
    db = store.open_db(paths)
    try:
        return _attempt(db, problem or {}, developer, repo, policy, run_tests)
    finally:
        db.close()


def _attempt(db, problem, developer, repo, policy, run_tests):
    key = str(problem.get("key") or "").strip()
    evidence = str(problem.get("evidence") or "")
    tests = [str(t) for t in problem.get("tests") or [] if str(t).strip()]
    name, develop = _developer(developer, policy)
    _close_stale(db, policy)
    reason = None
    if not key:
        reason = "the problem has no key"
    elif not policy.get("enabled", True):
        reason = "automatic correction is switched off in the policy"
    elif not tests:
        reason = "the problem names no test that must pass, so a correction could not be checked"
    elif develop is None:
        reason = f"there is no developer called '{name}'"
    elif not should_attempt(db, key, evidence):
        last = _latest(db, key)
        reason = (f"already attempted as fix {last['fix_id']} ({last['status']}) and the evidence has not changed; "
                  "it is not tried again")
    if reason:
        return _refuse(db, problem, key or "(none)", evidence, name, reason)

    limits = _timeouts(policy)
    fix_id = _new_row(db, problem, key, evidence, "working", name)
    attempt_log, written = [], [None]
    try:
        _work(db, fix_id, problem, tests, develop, repo, policy, run_tests, limits, attempt_log, written)
    except BaseException as error:                          # whatever happens, the record is closed and the files put back
        if written[0] is not None:
            try:
                _restore(written[0])
            except OSError:
                pass
        why = str(error) or type(error).__name__
        if isinstance(error, KeyboardInterrupt):
            why = "stopped by a person"
        _status(db, fix_id, "failed", f"stopped: {why}; evidence and workspace kept")
        if not isinstance(error, Exception):
            raise
    return _row(db, fix_id, attempt_log)


def _work(db, fix_id, problem, tests, develop, repo, policy, run_tests, limits, attempt_log, written):
    started = time.monotonic()
    overlay = _overlay_entries(policy)
    suite = policy.get("suite") or "lexsentinel/tests"
    run_tests = run_tests or pytest_runner(repo, suite)
    max_attempts = max(1, int(policy.get("max_attempts", 3)))
    git_wait = limits["git"]

    # 1. the workspace: a new branch in a new folder outside the project, then the current files, committed there
    folder = work_dir(policy).resolve()
    if folder == repo or folder.is_relative_to(repo):
        raise GitError(f"the work folder {folder} is inside the project; a workspace must be outside it")
    worktree = folder / str(fix_id)
    branch = f"{BRANCH_PREFIX}{fix_id}-{_slug(problem.get('title') or problem.get('key'))}"
    if worktree.exists():
        raise GitError(f"the workspace folder {worktree} exists already; nothing was overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", branch, str(worktree), "HEAD", timeout=git_wait, new_worktree=True)
    _update(db, fix_id, branch=branch, worktree=str(worktree))
    base = _git(worktree, "rev-parse", "HEAD", timeout=git_wait)
    copied = _copy_overlay(repo, worktree, overlay)
    present = [entry for entry in overlay if (worktree / entry).exists()]
    if present:
        _git(worktree, "add", "-A", "-f", "--", *present, timeout=git_wait)
    _git(worktree, "commit", "--allow-empty", "-q", "-m", "baseline: working tree snapshot, not for merge", timeout=git_wait)
    baseline = _git(worktree, "rev-parse", "HEAD", timeout=git_wait)
    _update(db, fix_id, base_commit=base)
    log.info("event=autofix_workspace fix=%s branch=%s files_copied=%d", fix_id, branch, copied)

    # 2. does the problem show here?
    before = run_tests(worktree, tests, limits["pytest"])
    if before.get("passed"):
        _status(db, fix_id, "not_reproduced", "the problem's tests pass in a clean copy of the current files; nothing to correct",
                tests_before=json.dumps({"baseline_commit": baseline, "problem": _summary(before)}))
        return
    whole_before = run_tests(worktree, None, limits["pytest"])
    passed_before = {n for n, outcome in (whole_before.get("tests") or {}).items() if outcome == "passed"}
    _update(db, fix_id, tests_before=json.dumps({"baseline_commit": baseline, "problem": _summary(before),
                                                 "suite": _summary(whole_before)}))
    protected = _fingerprints(worktree, overlay)

    # 3. a fixed number of attempts
    feedback = str(before.get("output") or "")[-OUTPUT_TAIL:]
    last_reason = "no attempt was made"
    for number in range(1, max_attempts + 1):
        if time.monotonic() - started > limits["step"]:
            last_reason = f"the time limit of {limits['step']} seconds was reached"
            break
        _update(db, fix_id, attempts=number)
        entry = {"attempt": number}
        attempt_log.append(entry)

        def close(outcome, why, entry=entry, number=number):
            entry.update(outcome=outcome, reason=why[:1000])
            store.record(db, "fix", fix_id, "attempt", number, outcome, actor=ACTOR, note=why[:500])
            db.commit()
            return why

        try:
            proposal = _call(develop, (problem, worktree, feedback, policy), limits["developer"])
        except TimeoutError as error:
            last_reason = close("developer_timeout", str(error))
            continue
        except Exception as error:                          # noqa: BLE001
            last_reason = close("developer_error", f"the developer failed: {error!r}")
            continue
        if proposal is None:
            last_reason = close("no_proposal", MODEL_UNAVAILABLE)
            break
        tried = json.dumps({"edits": proposal.get("edits"), "new_files": [f.get("file") for f in proposal.get("new_files") or []
                                                                          if isinstance(f, dict)]},
                           ensure_ascii=False, default=str)[:1500] if isinstance(proposal, dict) else ""
        try:
            plan = plan_change(worktree, proposal, policy)
        except Refused as refusal:
            last_reason = close(refusal.kind, str(refusal))
            feedback = (f"Your previous proposal was NOT applied: {refusal}\nIt was: {tried}\n\n"
                        f"The test output is still:\n{str(before.get('output') or '')[-3500:]}")
            continue
        entry.update(files=sorted(plan["files"]), changed_lines=plan["changed_lines"])

        written[0] = plan
        _write(plan)
        after = run_tests(worktree, tests, limits["pytest"])
        whole_after, why = None, None
        if not after.get("passed"):
            why, outcome = "the problem's tests still fail with this change", "tests_failed"
        else:
            whole_after = run_tests(worktree, None, limits["pytest"])
            now_tests = whole_after.get("tests") or {}
            lost = sorted(n for n in passed_before if now_tests.get(n) != "passed")
            if lost:
                why, outcome = ("the change broke tests that passed before: " + ", ".join(lost[:8])), "regression"
            elif not whole_after.get("passed"):
                why, outcome = "the whole test suite does not pass with this change", "tests_failed"
        if _fingerprints(worktree, overlay) != protected:
            _restore(plan)
            written[0] = None
            close("guard_refused", "a test or policy file changed while the tests ran")
            raise GitError("a protected file (test or policy) changed in the workspace while the tests ran")
        if why is not None:
            _restore(plan)
            written[0] = None
            last_reason = close(outcome, why)
            shown = (whole_after if whole_after is not None else after).get("output") or ""
            feedback = (f"Your previous change did NOT work: {why}\nIt was: {tried}\n(It has been undone.)\n\n"
                        f"Test output with that change:\n{str(shown)[-3500:]}")
            continue

        # 4. success: a second commit on the auto branch, and a patch file. Nothing is merged.
        files = sorted(plan["files"])
        _git(worktree, "add", "-f", "--", *files, timeout=git_wait)
        root_cause = str(proposal.get("root_cause") or "")[:1000]
        title = " ".join(str(problem.get("title") or problem.get("key")).split())[:60]
        _git(worktree, "commit", "-q", "-m", f"autofix {fix_id}: {title}\n\nProblem: {problem.get('key')}\n"
             f"Root cause (as proposed): {root_cause}\n\nMade automatically in an isolated workspace. For review; not merged.",
             timeout=git_wait)
        written[0] = None
        fixed = _git(worktree, "rev-parse", "HEAD", timeout=git_wait)
        patch = _git(worktree, "diff", "--binary", f"{baseline}..{fixed}", timeout=git_wait, binary=True)
        if not patch.strip():
            raise GitError("the committed change is empty; no patch to present")
        stat = _git(worktree, "diff", "--stat", f"{baseline}..{fixed}", timeout=git_wait)
        patch_path = folder / "patches" / f"fix-{fix_id}.patch"
        patch_path.parent.mkdir(parents=True, exist_ok=True)
        patch_path.write_bytes(patch)
        confidence = proposal.get("confidence") if proposal.get("confidence") in ("high", "medium", "low") else "low"
        close("passed", f"the problem's tests and the whole suite pass ({plan['changed_lines']} lines changed)")
        _status(db, fix_id, "ready_for_review",
                f"attempt {number} of {max_attempts} passed; the patch waits for a person. Nothing was merged.",
                root_cause=root_cause, confidence=confidence, patch_path=str(patch_path), diff_stat=stat,
                tests_after=json.dumps({"fix_commit": fixed, "problem": _summary(after), "suite": _summary(whole_after)}))
        return

    done = len(attempt_log)
    _status(db, fix_id, "failed",
            f"no accepted correction after {done} attempt(s) (limit {max_attempts}); last reason: {last_reason}. "
            "Evidence and workspace kept; nothing is presented for review.")


# ------------------------------------------------------------------ problems, from a test run

def _outcome(value):
    if isinstance(value, dict):
        value = value.get("outcome")
    return str(value or "").lower()


def problems_from_tests(test_result):
    """Turn a result of lexsentinel.testing.run into problems: one per unit-test file that has a failing test.
    The key is 'test:<id of the first failing test in that file>'."""
    suite = (((test_result or {}).get("suites") or {}).get("lexsentinel_unit")) or {}
    tests = ((suite.get("metrics") or {}).get("tests")) or {}
    regressed = set()
    for item in suite.get("regressions") or []:
        if isinstance(item, dict):
            item = item.get("test") or item.get("nodeid") or item.get("name") or item.get("key")
        if isinstance(item, str):
            regressed.add(item)
    by_file = {}

    def as_pytest_id(name):
        """The test report names a test 'pkg.tests.test_x::test_name'; pytest runs 'pkg/tests/test_x.py::test_name'."""
        module, sep, rest = str(name).partition("::")
        return f"{module.replace('.', '/')}.py{sep}{rest}" if sep and "/" not in module and not module.endswith(".py") else str(name)
    regressed = {as_pytest_id(n.split(" ")[0]) for n in regressed} | regressed
    tests = {as_pytest_id(node_id): value for node_id, value in tests.items()}
    for node_id, value in tests.items():
        if _outcome(value).startswith(("fail", "error")):
            by_file.setdefault(str(node_id).split("::")[0], []).append(str(node_id))
    output = next((v for v in (suite.get("output"), (suite.get("metrics") or {}).get("output")) if isinstance(v, str) and v), "")
    problems = []
    for file, failing in by_file.items():
        listing = "\n".join(f"{_outcome(tests[n]).upper()} {n}" + (" (passed at the recorded baseline)" if n in regressed else "")
                            for n in failing)
        problems.append({"key": f"test:{failing[0]}",
                         "title": f"{len(failing)} failing test{'s' if len(failing) > 1 else ''} in {file}",
                         "evidence": listing + (f"\n\n{output[-OUTPUT_TAIL:]}" if output else ""),
                         "tests": failing, "files": []})
    return problems
