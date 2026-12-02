"""The one Windows scheduled task that wakes LexSentinel up.

The task runs `python -m lexsentinel tick` once a day; `tick` decides by itself what is due, so the schedule
holds no rules of its own. Everything goes through schtasks.exe (part of Windows): no administrator rights,
the task belongs to the person who installs it and runs only while that person is logged on.

Every function returns a plain dict. `ok` False comes with `why` in plain English; nothing here raises.
A `runner` (default subprocess.run) is passed in so the tests never touch the real Task Scheduler.
"""
import re
import subprocess
from pathlib import Path

from . import config

TIMEOUT_SECONDS = 30
LOG_NAME, WRAPPER_NAME = "lexsentinel_schedule.log", "lexsentinel_schedule.cmd"
_GOOD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,99}")      # no quotes, slashes, %, &, |, <, > ...
_GOOD_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_UNSAFE_IN_CMD = set('"%&|<>^!\r\n')
_NOT_THERE = ("cannot find", "does not exist")
RESULTS = {0: "finished without an error", 1: "ended with an error", 267009: "running now", 267011: "has not run yet",
           267014: "was stopped by a person", -2147020576: "did not start: the person was not logged on"}


def python_exe():
    return Path(config.LAW_PROJECT) / ".venv" / "Scripts" / "python.exe"


def log_file(paths=None):
    return Path((paths or config.Paths()).db).with_name(LOG_NAME)


def wrapper_file(paths=None):
    return log_file(paths).with_name(WRAPPER_NAME)


def wrapper_text(paths=None):
    """The small .cmd file the task runs: go to the project folder, run tick, add its output to the log."""
    return ("@echo off\r\n"
            "rem Written by lexsentinel/schedule.py. Run once a day by the Windows scheduled task.\r\n"
            f'cd /d "{_win(config.ROOT)}"\r\n'
            "set PYTHONUTF8=1\r\n"
            f'"{_win(python_exe())}" -B -m lexsentinel tick >> "{_win(log_file(paths))}" 2>&1\r\n')


def command(policy=None, paths=None):
    """The task's action, exactly as given to schtasks /TR: the wrapper file, in quotes because of the spaces."""
    return f'"{_win(wrapper_file(paths))}"'


def install(policy=None, runner=subprocess.run, paths=None):
    """Create the task, or replace it if it is already there."""
    settings = _settings(policy)
    if not settings["ok"]:
        return settings
    unsafe = [str(p) for p in (config.ROOT, python_exe(), log_file(paths)) if _UNSAFE_IN_CMD & set(str(p))]
    if unsafe:
        return _no(f"The folder name {unsafe[0]} holds a character that is not safe in a Windows command file. Nothing was installed.")
    wrapper = wrapper_file(paths)
    if len(command(policy, paths)) > 261:
        return _no("The path to the project is too long for a Windows scheduled task (261 characters at most). Nothing was installed.")
    try:
        wrapper.write_text(wrapper_text(paths), encoding="ascii", newline="")
    except (OSError, UnicodeError) as error:
        return _no(f"The small command file {wrapper} could not be written ({error}). Nothing was installed.")
    args = ["schtasks", "/Create", "/TN", settings["task_name"], "/TR", command(policy, paths), "/SC", "DAILY",
            "/ST", settings["time"], "/RL", "LIMITED", "/IT", "/F"]
    done = _call(runner, args)
    if not done["ok"]:
        return done
    return {"ok": True, "task_name": settings["task_name"], "time": settings["time"], "every": "day", "runs": command(policy, paths),
            "wrapper": str(wrapper), "log": str(log_file(paths)), "said": done["said"]}


def remove(policy=None, runner=subprocess.run, paths=None):
    """Delete the task (and the small command file). Not being installed is not an error."""
    settings = _settings(policy)
    if not settings["ok"]:
        return settings
    done = _call(runner, ["schtasks", "/Delete", "/TN", settings["task_name"], "/F"])
    if not done["ok"] and not done.get("missing"):
        return done
    try:
        wrapper_file(paths).unlink(missing_ok=True)
    except OSError:
        pass                                             # a leftover command file does nothing by itself
    return {"ok": True, "task_name": settings["task_name"], "removed": done["ok"],
            "said": done.get("said") or "The task was not installed, so there was nothing to remove."}


def show(policy=None, runner=subprocess.run):
    """Is the task installed and switched on, when does it run next, and how did the last run end?"""
    settings = _settings(policy)
    if not settings["ok"]:
        return settings
    done = _call(runner, ["schtasks", "/Query", "/TN", settings["task_name"], "/FO", "LIST", "/V"])
    if done.get("missing"):
        return {"ok": True, "installed": False, "task_name": settings["task_name"],
                "said": "The scheduled task is not installed (python -m lexsentinel schedule install)."}
    if not done["ok"]:
        return done
    facts = parse_query(done["said"])
    if not facts:
        return _no("Windows answered, but not in the form expected, so the task's state could not be read.")
    return {"ok": True, "installed": True, "task_name": settings["task_name"], **describe(facts)}


def enable(policy=None, runner=subprocess.run):
    return _change(policy, runner, "/ENABLE")


def disable(policy=None, runner=subprocess.run):
    return _change(policy, runner, "/DISABLE")


def run_now(policy=None, runner=subprocess.run):
    """Ask Windows to start the task now (it still runs tick, which does only what is due)."""
    settings = _settings(policy)
    if not settings["ok"]:
        return settings
    done = _call(runner, ["schtasks", "/Run", "/TN", settings["task_name"]])
    if done.get("missing"):
        return _no("The scheduled task is not installed, so it cannot be started.")
    return {**done, "task_name": settings["task_name"]}


def parse_query(text):
    """`schtasks /Query /FO LIST /V` as a dict of its first block (a task with two triggers is listed twice)."""
    facts = {}
    for line in (text or "").splitlines():
        match = re.match(r"^(.*?):\s{2,}(.*)$", line) or re.match(r"^(.*?):\s(.*)$", line)
        if not match:
            continue
        key, value = match.group(1).strip(), match.group(2).strip()
        if key == "HostName" and "TaskName" in facts:
            break
        facts.setdefault(key, value)
    return facts if "TaskName" in facts else {}


def describe(facts):
    """The few facts a person needs, from the parsed answer."""
    absent = lambda value: None if (value or "N/A") == "N/A" else value            # noqa: E731
    last_run = absent(facts.get("Last Run Time"))
    try:
        code = int(facts.get("Last Result", ""))
    except ValueError:
        code = None
    if code == 267011 or (last_run and re.search(r"\b1999\b", last_run)):          # Windows prints 30/11/1999 for "never"
        last_run = None
    state = (facts.get("Scheduled Task State") or "").lower()
    meaning = RESULTS.get(code, "unknown" if code is None else f"ended with error code {code}")
    return {"enabled": state == "enabled" if state else None, "status": facts.get("Status"),
            "next_run": absent(facts.get("Next Run Time")), "last_run": last_run, "last_result": code,
            "last_result_meaning": meaning, "action": facts.get("Task To Run"), "logon_mode": facts.get("Logon Mode"),
            "start_time": absent(facts.get("Start Time")), "schedule_type": absent(facts.get("Schedule Type"))}


def _change(policy, runner, switch):
    settings = _settings(policy)
    if not settings["ok"]:
        return settings
    done = _call(runner, ["schtasks", "/Change", "/TN", settings["task_name"], switch])
    if done.get("missing"):
        return _no("The scheduled task is not installed, so it cannot be switched on or off.")
    return {**done, "task_name": settings["task_name"], **({"enabled": switch == "/ENABLE"} if done["ok"] else {})}


def _settings(policy):
    """The task's name and time from ops_policy.json, checked before anything reaches a command line."""
    try:
        wanted = (config.ops_policy() if policy is None else policy).get("schedule") or {}
    except (OSError, ValueError, AttributeError) as error:
        return _no(f"The schedule settings (lexsentinel/ops_policy.json) could not be read: {error}")
    name, at, every = wanted.get("task_name"), wanted.get("time"), wanted.get("tick_every", "DAILY")
    if not isinstance(name, str) or not _GOOD_NAME.fullmatch(name) or name != name.strip():
        return _no(f"The task name {name!r} is not allowed: use only letters, digits, spaces, dots, dashes and underscores "
                   "(at most 100, starting with a letter or digit).")
    if not isinstance(at, str) or not _GOOD_TIME.fullmatch(at):
        return _no(f"The time {at!r} is not a time of day like 03:30 (24-hour clock).")
    if str(every).upper() != "DAILY":
        return _no(f"Only a daily wake-up is supported (tick_every is {every!r}); tick decides what is due each day.")
    return {"ok": True, "task_name": name, "time": at}


def _call(runner, args):
    """Run schtasks once, with a time limit; every failure becomes a sentence."""
    try:
        done = runner(args, capture_output=True, text=True, errors="replace", timeout=TIMEOUT_SECONDS)
    except FileNotFoundError:
        return _no("schtasks.exe was not found: this works on Windows only.")
    except subprocess.TimeoutExpired:
        return _no(f"Windows Task Scheduler did not answer within {TIMEOUT_SECONDS} seconds.")
    except Exception as error:                                              # noqa: BLE001  (never a traceback from here)
        return _no(f"Windows Task Scheduler could not be asked: {error}")
    said, wrong = (getattr(done, "stdout", "") or "").strip(), (getattr(done, "stderr", "") or "").strip()
    if getattr(done, "returncode", 1) != 0:
        missing = any(words in (wrong + " " + said).lower() for words in _NOT_THERE)
        return {**_no(f"Windows Task Scheduler refused: {wrong or said or 'no reason given'}"), "missing": missing}
    return {"ok": True, "said": said}


def _no(why):
    return {"ok": False, "why": why}


def _win(path):
    return str(path).replace("/", "\\")
