import os
import plistlib
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import yaml

DEFAULT_PLIST_DIR = Path.home() / "Library" / "LaunchAgents"
DEFAULT_YAML_DIR = Path.home() / ".config" / "launchd"
YAML_SUFFIXES = {".yaml", ".yml"}
COMMAND_TIMEOUT = 10

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class Job:
    label: str
    path: Path
    source: Path | None = None


@dataclass(frozen=True)
class JobStatus:
    loaded: bool
    pid: int | None = None
    last_exit: int | None = None


NOT_LOADED = JobStatus(loaded=False)


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def message(self) -> str:
        return (self.stderr or self.stdout).strip()


@dataclass(frozen=True)
class InvalidPlist:
    path: Path
    error: str


class PListAPI:
    """Wraps launchctl and plutil for jobs in the user's gui domain."""

    def __init__(
        self,
        plist_dir: Path | None = None,
        runner: Runner = subprocess.run,
        yaml_dir: Path | None = None,
    ) -> None:
        self.plist_dir = plist_dir or DEFAULT_PLIST_DIR
        self.yaml_dir = yaml_dir
        self.domain = f"gui/{os.getuid()}"
        self._runner = runner

    def discover(self) -> tuple[list[Job], list[InvalidPlist]]:
        jobs: list[Job] = []
        invalid: list[InvalidPlist] = []

        for path in _files(self.plist_dir):
            if path.suffix.lower() != ".plist":
                continue
            try:
                with path.open("rb") as f:
                    data: object = plistlib.load(f)
            except (plistlib.InvalidFileException, OSError, ValueError) as e:
                invalid.append(InvalidPlist(path, f"unreadable plist: {e}"))
                continue

            label = cast("dict[str, object]", data).get("Label") if isinstance(data, dict) else None
            if not isinstance(label, str) or not label:
                invalid.append(InvalidPlist(path, "missing or invalid Label"))
                continue
            jobs.append(Job(label, path))

        yaml_jobs, yaml_invalid = self._discover_yaml()
        invalid.extend(yaml_invalid)
        managed = {job.path for job in yaml_jobs}
        jobs = [job for job in jobs if job.path not in managed] + yaml_jobs

        jobs.sort(key=lambda j: j.label.lower())
        return jobs, invalid

    def _discover_yaml(self) -> tuple[list[Job], list[InvalidPlist]]:
        jobs: list[Job] = []
        invalid: list[InvalidPlist] = []
        if self.yaml_dir is None:
            return jobs, invalid

        for path in _files(self.yaml_dir):
            if path.suffix.lower() not in YAML_SUFFIXES:
                continue
            try:
                data = load_yaml_job(path)
            except (yaml.YAMLError, OSError, ValueError) as e:
                invalid.append(InvalidPlist(path, f"unusable YAML: {e}"))
                continue
            label = cast(str, data["Label"])
            jobs.append(Job(label, self.plist_dir / f"{path.stem}.plist", source=path))
        return jobs, invalid

    def sync(self, job: Job) -> CommandResult:
        """Regenerates the job's plist from its YAML source, if it has one."""
        if job.source is None:
            return CommandResult(True, 0)
        try:
            data = load_yaml_job(job.source)
            job.path.parent.mkdir(parents=True, exist_ok=True)
            with job.path.open("wb") as f:
                plistlib.dump(data, f)
        except (yaml.YAMLError, OSError, ValueError, TypeError) as e:
            return CommandResult(False, -1, stderr=f"cannot generate plist from {job.source}: {e}")
        return CommandResult(True, 0)

    def _run(self, args: Sequence[str]) -> CommandResult:
        try:
            proc = self._runner(list(args), capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
        except subprocess.TimeoutExpired:
            return CommandResult(False, -1, stderr=f"{args[0]} timed out after {COMMAND_TIMEOUT}s")
        except OSError as e:
            return CommandResult(False, -1, stderr=f"failed to run {args[0]}: {e}")
        return CommandResult(proc.returncode == 0, proc.returncode, proc.stdout, proc.stderr)

    def statuses(self) -> dict[str, JobStatus]:
        result = self._run(["launchctl", "list"])
        if not result.ok:
            return {}
        return parse_launchctl_list(result.stdout)

    def is_loaded(self, job: Job) -> bool:
        return self.statuses().get(job.label, NOT_LOADED).loaded

    def lint(self, job: Job) -> CommandResult:
        return self._run(["plutil", "-lint", str(job.path)])

    def bootstrap(self, job: Job) -> CommandResult:
        sync = self.sync(job)
        if not sync.ok:
            return sync
        lint = self.lint(job)
        if not lint.ok:
            return lint
        if self.is_loaded(job):
            return CommandResult(False, -1, stderr=f"{job.label} is already loaded; use reload")
        return self._run(["launchctl", "bootstrap", self.domain, str(job.path)])

    def bootout(self, job: Job) -> CommandResult:
        return self._run(["launchctl", "bootout", f"{self.domain}/{job.label}"])

    def kickstart(self, job: Job) -> CommandResult:
        return self._run(["launchctl", "kickstart", "-k", f"{self.domain}/{job.label}"])

    def reload(self, job: Job) -> CommandResult:
        sync = self.sync(job)
        if not sync.ok:
            return sync
        lint = self.lint(job)
        if not lint.ok:
            return lint
        if self.is_loaded(job):
            out = self.bootout(job)
            if not out.ok:
                return out
        return self.bootstrap(job)


def load_yaml_job(path: Path) -> dict[str, object]:
    """Loads a job definition from YAML, requiring a mapping with a non-empty Label."""
    with path.open() as f:
        data: object = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError("top level must be a mapping")
    job = cast("dict[str, object]", data)
    label = job.get("Label")
    if not isinstance(label, str) or not label:
        raise ValueError("missing or invalid Label")
    return job


def _files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return [p for p in sorted(directory.iterdir()) if p.is_file()]


def parse_launchctl_list(output: str) -> dict[str, JobStatus]:
    """Parses `launchctl list` output (columns: PID, Status, Label)."""
    statuses: dict[str, JobStatus] = {}
    for line in output.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) != 3:
            parts = line.split(None, 2)
        if len(parts) != 3:
            continue
        pid, status, label = (p.strip() for p in parts)
        statuses[label] = JobStatus(loaded=True, pid=_to_int(pid), last_exit=_to_int(status))
    return statuses


def _to_int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None
