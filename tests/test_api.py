import plistlib
import subprocess
from pathlib import Path
from typing import Any

import pytest

from launchd_tui.api import CommandResult, Job, JobStatus, PListAPI, parse_launchctl_list

LIST_OUTPUT = """PID\tStatus\tLabel
-\t0\tcom.example.idle
1234\t0\tcom.example.running
-\t78\tcom.example.failed
"""


Reply = tuple[int, str, str]
Response = Reply | list[Reply] | BaseException


class FakeRunner:
    def __init__(self, responses: dict[str, Response] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.responses = responses or {}

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        response = self.responses.get(" ".join(args[:2]), (0, "", ""))
        if isinstance(response, BaseException):
            raise response
        if isinstance(response, list):
            response = response.pop(0) if len(response) > 1 else response[0]
        code, out, err = response
        return subprocess.CompletedProcess(args, code, out, err)

    def commands(self) -> list[str]:
        return [" ".join(c[:2]) for c in self.calls]


def write_plist(path: Path, data: Any) -> None:
    with path.open("wb") as f:
        plistlib.dump(data, f)


def test_discover_handles_valid_mismatched_and_invalid(tmp_path: Path) -> None:
    write_plist(tmp_path / "com.example.b.plist", {"Label": "com.example.b"})
    write_plist(tmp_path / "renamed.plist", {"Label": "com.example.a"})
    write_plist(tmp_path / "nolabel.plist", {"Program": "/bin/true"})
    (tmp_path / "broken.plist").write_text("not a plist")
    (tmp_path / "notes.txt").write_text("ignored")
    (tmp_path / "dir.plist").mkdir()

    jobs, invalid = PListAPI(tmp_path).discover()

    assert jobs == [
        Job("com.example.a", tmp_path / "renamed.plist"),
        Job("com.example.b", tmp_path / "com.example.b.plist"),
    ]
    assert sorted(i.path.name for i in invalid) == ["broken.plist", "nolabel.plist"]


def test_discover_missing_dir(tmp_path: Path) -> None:
    assert PListAPI(tmp_path / "missing").discover() == ([], [])


def test_parse_launchctl_list() -> None:
    assert parse_launchctl_list(LIST_OUTPUT) == {
        "com.example.idle": JobStatus(True, None, 0),
        "com.example.running": JobStatus(True, 1234, 0),
        "com.example.failed": JobStatus(True, None, 78),
    }


def test_run_success_and_failure() -> None:
    runner = FakeRunner({"launchctl kickstart": (113, "", "Could not find service\n")})
    api = PListAPI(Path("/x"), runner=runner)
    job = Job("com.example.a", Path("/x/a.plist"))

    result = api.kickstart(job)

    assert result == CommandResult(False, 113, "", "Could not find service\n")
    assert result.message == "Could not find service"
    assert runner.calls[0] == ["launchctl", "kickstart", "-k", f"{api.domain}/com.example.a"]


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (subprocess.TimeoutExpired("launchctl", 10), "timed out"),
        (FileNotFoundError("launchctl"), "failed to run"),
    ],
)
def test_run_exceptions(exc: BaseException, expected: str) -> None:
    api = PListAPI(Path("/x"), runner=FakeRunner({"launchctl bootout": exc}))
    result = api.bootout(Job("a", Path("/x/a.plist")))
    assert not result.ok
    assert expected in result.message


def test_bootstrap_uses_actual_path_and_lints_first() -> None:
    runner = FakeRunner()
    api = PListAPI(Path("/x"), runner=runner)
    api.bootstrap(Job("com.example.a", Path("/x/renamed.plist")))
    assert runner.calls == [
        ["plutil", "-lint", "/x/renamed.plist"],
        ["launchctl", "list"],
        ["launchctl", "bootstrap", api.domain, "/x/renamed.plist"],
    ]


def test_bootstrap_stops_on_lint_failure() -> None:
    runner = FakeRunner({"plutil -lint": (1, "", "bad plist")})
    result = PListAPI(Path("/x"), runner=runner).bootstrap(Job("a", Path("/x/a.plist")))
    assert not result.ok
    assert runner.commands() == ["plutil -lint"]


def test_bootstrap_already_loaded_job_explains() -> None:
    runner = FakeRunner({"launchctl list": (0, LIST_OUTPUT, "")})
    api = PListAPI(Path("/x"), runner=runner)
    result = api.bootstrap(Job("com.example.idle", Path("/x/i.plist")))
    assert not result.ok
    assert "already loaded" in result.message
    assert "launchctl bootstrap" not in runner.commands()


def test_reload_loaded_job_boots_out_then_bootstraps() -> None:
    runner = FakeRunner({"launchctl list": [(0, LIST_OUTPUT, ""), (0, "PID\tStatus\tLabel\n", "")]})
    api = PListAPI(Path("/x"), runner=runner)
    result = api.reload(Job("com.example.running", Path("/x/r.plist")))
    assert result.ok
    assert runner.commands() == [
        "plutil -lint",
        "launchctl list",
        "launchctl bootout",
        "plutil -lint",
        "launchctl list",
        "launchctl bootstrap",
    ]


def test_reload_unloaded_job_skips_bootout() -> None:
    runner = FakeRunner({"launchctl list": (0, LIST_OUTPUT, "")})
    api = PListAPI(Path("/x"), runner=runner)
    assert api.reload(Job("com.example.other", Path("/x/o.plist"))).ok
    assert "launchctl bootout" not in runner.commands()


def test_reload_aborts_when_bootout_fails() -> None:
    runner = FakeRunner(
        {
            "launchctl list": (0, LIST_OUTPUT, ""),
            "launchctl bootout": (5, "", "Input/output error"),
        }
    )
    api = PListAPI(Path("/x"), runner=runner)
    result = api.reload(Job("com.example.running", Path("/x/r.plist")))
    assert not result.ok
    assert "launchctl bootstrap" not in runner.commands()


def test_statuses_empty_on_failure() -> None:
    api = PListAPI(Path("/x"), runner=FakeRunner({"launchctl list": (1, "", "boom")}))
    assert api.statuses() == {}
