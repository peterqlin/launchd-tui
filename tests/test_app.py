# pyright: reportUnknownMemberType=false

from pathlib import Path
from typing import override

from textual.widgets import DataTable

from launchd_tui.api import CommandResult, InvalidPlist, Job, JobStatus, PListAPI
from launchd_tui.core import ConfirmScreen, LaunchdTUI


class FakeAPI(PListAPI):
    def __init__(self, jobs: list[Job], invalid: list[InvalidPlist] | None = None) -> None:
        super().__init__(Path("/fake"))
        self._jobs = jobs
        self._invalid = invalid or []
        self.calls: list[tuple[str, str]] = []
        self.results: dict[str, CommandResult] = {}

    @override
    def discover(self) -> tuple[list[Job], list[InvalidPlist]]:
        return self._jobs, self._invalid

    @override
    def statuses(self) -> dict[str, JobStatus]:
        return {"com.example.a": JobStatus(True, 42, 0)}

    def _record(self, name: str, job: Job) -> CommandResult:
        self.calls.append((name, job.label))
        return self.results.get(name, CommandResult(True, 0))

    @override
    def kickstart(self, job: Job) -> CommandResult:
        return self._record("kickstart", job)

    @override
    def bootout(self, job: Job) -> CommandResult:
        return self._record("bootout", job)


JOBS = [Job("com.example.a", Path("/fake/a.plist")), Job("com.example.b", Path("/fake/b.plist"))]


async def test_table_populated_with_status() -> None:
    app = LaunchdTUI(FakeAPI(JOBS))
    async with app.run_test() as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        table = app.table
        assert table.row_count == 2
        assert table.get_row_at(0) == ["com.example.a", "running", "42", "0", "a.plist"]
        assert table.get_row_at(1)[1] == "not loaded"


async def test_kickstart_runs_on_selected_job() -> None:
    api = FakeAPI(JOBS)
    app = LaunchdTUI(api)
    async with app.run_test() as pilot:
        await pilot.press("down", "e")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert api.calls == [("kickstart", "com.example.b")]


async def test_vim_keys_and_arrows_move_cursor() -> None:
    app = LaunchdTUI(FakeAPI(JOBS))
    async with app.run_test() as pilot:
        await pilot.press("j")
        assert app.table.cursor_row == 1
        await pilot.press("k")
        assert app.table.cursor_row == 0
        await pilot.press("down")
        assert app.table.cursor_row == 1
        await pilot.press("up")
        assert app.table.cursor_row == 0


async def test_failure_shows_error_notification() -> None:
    api = FakeAPI(JOBS)
    api.results["kickstart"] = CommandResult(False, 113, stderr="Could not find service")
    app = LaunchdTUI(api)
    async with app.run_test() as pilot:
        await pilot.press("e")
        await app.workers.wait_for_complete()
        await pilot.pause()
        errors = [n for n in app._notifications if n.severity == "error"]
        assert errors and "Could not find service" in errors[0].message


async def test_bootout_requires_confirmation() -> None:
    api = FakeAPI(JOBS)
    app = LaunchdTUI(api)
    async with app.run_test() as pilot:
        await pilot.press("o")
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.press("n")
        await app.workers.wait_for_complete()
        assert api.calls == []

        await pilot.press("o", "y")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert api.calls == [("bootout", "com.example.a")]


async def test_invalid_plists_warn_and_empty_state() -> None:
    api = FakeAPI([], [InvalidPlist(Path("/fake/bad.plist"), "missing or invalid Label")])
    app = LaunchdTUI(api)
    async with app.run_test() as pilot:
        await pilot.pause()
        warnings = [n for n in app._notifications if n.severity == "warning"]
        assert warnings and "bad.plist" in warnings[0].message
        assert not app.query_one(DataTable).display
        assert app.query_one("#empty").display
