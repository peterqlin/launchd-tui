from collections.abc import Callable
from typing import override

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Label, Static

from launchd_tui.api import NOT_LOADED, CommandResult, Job, JobStatus, PListAPI

STATUS_REFRESH_SECONDS = 5.0


class ConfirmScreen(ModalScreen[bool]):
    """Yes/no confirmation dialog."""

    BINDINGS = [
        Binding("y", "answer(True)", "Yes"),
        Binding("n,escape", "answer(False)", "No"),
    ]

    def __init__(self, prompt: str) -> None:
        super().__init__()
        self.prompt = prompt

    @override
    def compose(self) -> ComposeResult:
        with Grid(id="dialog"):
            yield Label(self.prompt, id="question")
            yield Button("Yes (y)", variant="error", id="yes")
            yield Button("No (n)", variant="primary", id="no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_answer(self, answer: bool) -> None:
        self.dismiss(answer)


class JobTable(DataTable[str]):
    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
    ]


def describe_status(status: JobStatus) -> tuple[str, str, str]:
    if not status.loaded:
        state = "not loaded"
    elif status.pid is not None:
        state = "running"
    else:
        state = "loaded"
    pid = str(status.pid) if status.pid is not None else "-"
    last_exit = str(status.last_exit) if status.last_exit is not None else "-"
    return state, pid, last_exit


class LaunchdTUI(App[None]):
    """Textual app for managing launchd jobs."""

    CSS_PATH = "launchdtui.tcss"
    TITLE = "launchd-tui"

    BINDINGS = [
        Binding("e", "kickstart", "Kickstart"),
        Binding("r", "reload", "Reload"),
        Binding("b", "bootstrap", "Bootstrap"),
        Binding("o", "bootout", "Bootout"),
        Binding("ctrl+r,f5", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, api: PListAPI | None = None) -> None:
        super().__init__()
        self.api = api or PListAPI()
        self.jobs: dict[str, Job] = {}
        self.statuses: dict[str, JobStatus] = {}

    @override
    def compose(self) -> ComposeResult:
        yield Header()
        yield JobTable(id="jobs", cursor_type="row", zebra_stripes=True)
        yield Static("", id="empty")
        yield Footer()

    @property
    def table(self) -> JobTable:
        return self.query_one("#jobs", JobTable)

    def on_mount(self) -> None:
        self.sub_title = str(self.api.plist_dir)
        table = self.table
        table.add_column("Label", key="label")
        table.add_column("Status", key="status")
        table.add_column("PID", key="pid")
        table.add_column("Last exit", key="last_exit")
        table.add_column("File", key="file")
        self.load_jobs()
        self.set_interval(STATUS_REFRESH_SECONDS, self.refresh_statuses)

    def load_jobs(self) -> None:
        jobs, invalid = self.api.discover()
        for bad in invalid:
            self.notify(f"{bad.path.name}: {bad.error}", title="Skipped plist", severity="warning")

        table = self.table
        selected = self.selected_job()
        table.clear()
        self.jobs = {}
        for job in jobs:
            key = str(job.path)
            self.jobs[key] = job
            state, pid, last_exit = describe_status(self.statuses.get(job.label, NOT_LOADED))
            file = (job.source or job.path).name
            table.add_row(job.label, state, pid, last_exit, file, key=key)
        if selected is not None and str(selected.path) in self.jobs:
            table.move_cursor(row=table.get_row_index(str(selected.path)))

        empty = self.query_one("#empty", Static)
        empty.update(f"No jobs found in {self.api.plist_dir}")
        empty.display = not jobs
        table.display = bool(jobs)
        self.refresh_statuses()

    @work(thread=True, exclusive=True, group="status")
    def refresh_statuses(self) -> None:
        statuses = self.api.statuses()
        self.call_from_thread(self.apply_statuses, statuses)

    def apply_statuses(self, statuses: dict[str, JobStatus]) -> None:
        self.statuses = statuses
        table = self.table
        for key, job in self.jobs.items():
            state, pid, last_exit = describe_status(statuses.get(job.label, NOT_LOADED))
            table.update_cell(key, "status", state)
            table.update_cell(key, "pid", pid)
            table.update_cell(key, "last_exit", last_exit)

    def selected_job(self) -> Job | None:
        table = self.table
        if table.row_count == 0:
            return None
        row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        return self.jobs.get(str(row_key.value))

    def _dispatch(self, name: str, fn: Callable[[Job], CommandResult], confirm: bool) -> None:
        job = self.selected_job()
        if job is None:
            self.notify("No job selected", severity="warning")
            return
        if not confirm:
            self.run_command(name, job, fn)
            return

        def on_answer(answer: bool | None) -> None:
            if answer:
                self.run_command(name, job, fn)

        self.push_screen(ConfirmScreen(f"{name.capitalize()} {job.label}?"), on_answer)

    @work(thread=True, group="command")
    def run_command(self, name: str, job: Job, fn: Callable[[Job], CommandResult]) -> None:
        result = fn(job)
        self.call_from_thread(self.report, name, job, result)

    def report(self, name: str, job: Job, result: CommandResult) -> None:
        if result.ok:
            self.notify(f"{name} succeeded", title=job.label)
        else:
            detail = result.message or f"exit code {result.returncode}"
            self.notify(f"{name} failed: {detail}", title=job.label, severity="error", timeout=10)
        self.refresh_statuses()

    def action_kickstart(self) -> None:
        self._dispatch("kickstart", self.api.kickstart, confirm=False)

    def action_bootstrap(self) -> None:
        self._dispatch("bootstrap", self.api.bootstrap, confirm=False)

    def action_reload(self) -> None:
        self._dispatch("reload", self.api.reload, confirm=True)

    def action_bootout(self) -> None:
        self._dispatch("bootout", self.api.bootout, confirm=True)

    def action_refresh(self) -> None:
        self.load_jobs()
