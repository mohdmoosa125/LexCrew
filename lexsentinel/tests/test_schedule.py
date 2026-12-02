"""The scheduled task: what is sent to schtasks.exe and how its answer is read. No real task is touched:
every call goes to a fake runner."""
import subprocess
from types import SimpleNamespace

from lexsentinel import config, schedule

POLICY = {"schedule": {"task_name": "LexSentinel cycle", "time": "03:30", "tick_every": "DAILY"}}

# Captured on this computer on 2026-12-01 with the read-only `schtasks /Query /FO LIST /V` (an unrelated OneDrive task;
# the account number in its name is masked).
REAL = r"""
Folder: \
HostName:                             DESKTOP-D8DD9B5
TaskName:                             \OneDrive Standalone Update Task-S-1-5-21-0000000000-000000000-0000000000-1000
Next Run Time:                        02/12/2026 00:20:24
Status:                               Ready
Logon Mode:                           Interactive only
Last Run Time:                        01/12/2026 03:11:19
Last Result:                          -2147160572
Author:                               Microsoft Corporation
Task To Run:                          %localappdata%\Microsoft\OneDrive\OneDriveStandaloneUpdater.exe
Start In:                             N/A
Comment:                              N/A
Scheduled Task State:                 Enabled
Idle Time:                            Disabled
Power Management:                     Stop On Battery Mode
Run As User:                          Admin
Delete Task If Not Rescheduled:       Disabled
Stop Task If Runs X Hours and X Mins: 24:00:00
Schedule:                             Scheduling data is not available in this format.
Schedule Type:                        One Time Only, Hourly
Start Time:                           00:00:00
Start Date:                           01/05/1992
End Date:                             N/A
Days:                                 N/A
Months:                               N/A
Repeat: Every:                        24 Hour(s), 0 Minute(s)
Repeat: Until: Time:                  None
Repeat: Until: Duration:              Disabled
Repeat: Stop If Still Running:        Disabled

HostName:                             DESKTOP-D8DD9B5
TaskName:                             \OneDrive Startup Task-S-1-5-21-0000000000-000000000-0000000000-1000
Next Run Time:                        N/A
Status:                               Ready
Logon Mode:                           Interactive only
Last Run Time:                        28/11/2026 14:36:13
Last Result:                          0
"""

NEVER_RUN = r"""
Folder: \
HostName:                             DESKTOP-D8DD9B5
TaskName:                             \LexSentinel cycle
Next Run Time:                        02/12/2026 03:30:00
Status:                               Ready
Logon Mode:                           Interactive only
Last Run Time:                        30/11/1999 00:00:00
Last Result:                          267011
Task To Run:                          "C:\agentic AI\judgments_aws\index\lexsentinel_schedule.cmd"
Scheduled Task State:                 Disabled
Schedule Type:                        Daily
Start Time:                           03:30:00
"""
NOT_FOUND = "ERROR: The system cannot find the file specified."          # the real answer for a task that is not there


class Fake:
    """Stands in for subprocess.run: remembers what it was asked and gives a prepared answer."""

    def __init__(self, stdout="SUCCESS", stderr="", returncode=0, error=None):
        self.calls, self.kwargs, self.error = [], [], error
        self.answer = SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)

    def __call__(self, args, **kwargs):
        self.calls.append(args)
        self.kwargs.append(kwargs)
        if self.error:
            raise self.error
        return self.answer


def test_install_arguments_and_wrapper(paths):
    fake = Fake()
    done = schedule.install(POLICY, runner=fake, paths=paths)
    wrapper = paths.db.with_name("lexsentinel_schedule.cmd")
    assert done["ok"] and done["task_name"] == "LexSentinel cycle" and done["time"] == "03:30"
    assert fake.calls == [["schtasks", "/Create", "/TN", "LexSentinel cycle", "/TR", f'"{wrapper}"', "/SC", "DAILY",
                           "/ST", "03:30", "/RL", "LIMITED", "/IT", "/F"]]
    assert "/RU" not in fake.calls[0] and "/RP" not in fake.calls[0]            # current user, no password, no admin rights
    assert fake.kwargs[0]["timeout"] == schedule.TIMEOUT_SECONDS and fake.kwargs[0]["capture_output"]
    text = wrapper.read_text(encoding="ascii")
    python = str(config.LAW_PROJECT / ".venv" / "Scripts" / "python.exe")
    log = paths.db.with_name("lexsentinel_schedule.log")
    assert f'cd /d "{config.ROOT}"' in text
    assert f'"{python}" -B -m lexsentinel tick >> "{log}" 2>&1' in text
    assert schedule.command(POLICY, paths) == f'"{wrapper}"'
    # Windows gets one command line: the quotes round the path with a space must survive
    assert subprocess.list2cmdline(["/TR", '"C:\\agentic AI\\index\\lexsentinel_schedule.cmd"']) == \
        '/TR "\\"C:\\agentic AI\\index\\lexsentinel_schedule.cmd\\""'


def test_install_failure_is_a_sentence(paths):
    done = schedule.install(POLICY, runner=Fake(stderr="ERROR: Access is denied.", returncode=1), paths=paths)
    assert done["ok"] is False and "Access is denied" in done["why"]


def test_bad_task_names_and_times_are_refused(paths):
    for name in ['x" /RU SYSTEM /TR "calc', "a&b", "a|b", "..\\evil", "a/b", "%TEMP%", "", " lead", "trail ", None, 7, "a" * 101]:
        fake = Fake()
        for act in (lambda p: schedule.install(p, runner=fake, paths=paths), lambda p: schedule.remove(p, runner=fake, paths=paths),
                    lambda p: schedule.show(p, runner=fake), lambda p: schedule.enable(p, runner=fake),
                    lambda p: schedule.disable(p, runner=fake), lambda p: schedule.run_now(p, runner=fake)):
            done = act({"schedule": {"task_name": name, "time": "03:30"}})
            assert done["ok"] is False and "not allowed" in done["why"], name
        assert fake.calls == [], name
    assert not paths.db.with_name("lexsentinel_schedule.cmd").exists()
    for time in ["3:30", "25:00", "03:30 /RU SYSTEM", "", None]:
        fake = Fake()
        done = schedule.install({"schedule": {"task_name": "LexSentinel cycle", "time": time}}, runner=fake, paths=paths)
        assert done["ok"] is False and "time" in done["why"] and fake.calls == []
    weekly = schedule.install({"schedule": {"task_name": "LexSentinel cycle", "time": "03:30", "tick_every": "MINUTE"}},
                              runner=Fake(), paths=paths)
    assert weekly["ok"] is False and "daily" in weekly["why"]


def test_remove(paths):
    schedule.install(POLICY, runner=Fake(), paths=paths)
    wrapper = paths.db.with_name("lexsentinel_schedule.cmd")
    assert wrapper.exists()
    fake = Fake()
    done = schedule.remove(POLICY, runner=fake, paths=paths)
    assert fake.calls == [["schtasks", "/Delete", "/TN", "LexSentinel cycle", "/F"]]
    assert done["ok"] and done["removed"] is True and not wrapper.exists()
    absent = schedule.remove(POLICY, runner=Fake(stdout="", stderr=NOT_FOUND, returncode=1), paths=paths)
    assert absent["ok"] and absent["removed"] is False and "not installed" in absent["said"]
    denied = schedule.remove(POLICY, runner=Fake(stderr="ERROR: Access is denied.", returncode=1), paths=paths)
    assert denied["ok"] is False


def test_show_reads_a_real_answer():
    fake = Fake(stdout=REAL)
    seen = schedule.show(POLICY, runner=fake)
    assert fake.calls == [["schtasks", "/Query", "/TN", "LexSentinel cycle", "/FO", "LIST", "/V"]]
    assert seen["ok"] and seen["installed"] is True and seen["enabled"] is True
    assert seen["next_run"] == "02/12/2026 00:20:24" and seen["last_run"] == "01/12/2026 03:11:19"
    assert seen["last_result"] == -2147160572 and seen["last_result_meaning"] == "ended with error code -2147160572"
    assert seen["status"] == "Ready" and seen["logon_mode"] == "Interactive only"
    assert seen["action"].endswith("OneDriveStandaloneUpdater.exe")
    facts = schedule.parse_query(REAL)                        # the first task only, and keys that hold a colon
    assert facts["TaskName"].startswith("\\OneDrive Standalone") and facts["Repeat: Every"] == "24 Hour(s), 0 Minute(s)"
    assert facts["Stop Task If Runs X Hours and X Mins"] == "24:00:00"


def test_show_a_task_that_never_ran_and_is_off():
    seen = schedule.show(POLICY, runner=Fake(stdout=NEVER_RUN))
    assert seen["installed"] and seen["enabled"] is False and seen["last_run"] is None
    assert seen["last_result"] == 267011 and seen["last_result_meaning"] == "has not run yet"
    assert seen["next_run"] == "02/12/2026 03:30:00" and seen["start_time"] == "03:30:00"
    assert seen["action"] == '"C:\\agentic AI\\judgments_aws\\index\\lexsentinel_schedule.cmd"'


def test_show_not_installed_and_unreadable():
    seen = schedule.show(POLICY, runner=Fake(stdout="", stderr=NOT_FOUND, returncode=1))
    assert seen == {"ok": True, "installed": False, "task_name": "LexSentinel cycle", "said": seen["said"]}
    assert "not installed" in seen["said"]
    assert schedule.show(POLICY, runner=Fake(stdout="something else"))["ok"] is False
    assert schedule.show(POLICY, runner=Fake(stderr="ERROR: Access is denied.", returncode=1))["ok"] is False


def test_enable_disable_run_now():
    for act, tail, extra in ((schedule.enable, ["/Change", "/TN", "LexSentinel cycle", "/ENABLE"], {"enabled": True}),
                             (schedule.disable, ["/Change", "/TN", "LexSentinel cycle", "/DISABLE"], {"enabled": False}),
                             (schedule.run_now, ["/Run", "/TN", "LexSentinel cycle"], {})):
        fake = Fake()
        done = act(POLICY, runner=fake)
        assert fake.calls == [["schtasks", *tail]] and done["ok"]
        assert all(done[k] == v for k, v in extra.items())
        absent = act(POLICY, runner=Fake(stdout="", stderr=NOT_FOUND, returncode=1))
        assert absent["ok"] is False and "not installed" in absent["why"] and "Traceback" not in absent["why"]


def test_errors_never_escape(paths):
    for error, words in ((FileNotFoundError("schtasks"), "Windows only"),
                         (subprocess.TimeoutExpired("schtasks", 30), "did not answer"),
                         (PermissionError("no"), "could not be asked")):
        for act in (schedule.show, schedule.enable, schedule.disable, schedule.run_now):
            done = act(POLICY, runner=Fake(error=error))
            assert done["ok"] is False and words in done["why"]
        assert schedule.install(POLICY, runner=Fake(error=error), paths=paths)["ok"] is False
        assert schedule.remove(POLICY, runner=Fake(error=error), paths=paths)["ok"] is False


def test_policy_comes_from_the_ops_policy_file(monkeypatch):
    monkeypatch.setattr(config, "ops_policy", lambda: {"schedule": {"task_name": "From file", "time": "04:00"}})
    fake = Fake(stdout=NEVER_RUN)
    assert schedule.show(runner=fake)["task_name"] == "From file" and fake.calls[0][3] == "From file"

    def broken():
        raise OSError("gone")
    monkeypatch.setattr(config, "ops_policy", broken)
    assert "could not be read" in schedule.show(runner=Fake())["why"]
