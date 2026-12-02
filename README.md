# launchd-tui

A terminal UI for managing launchd user agents on macOS.

It lists every job plist in `~/Library/LaunchAgents`, shows whether each job is loaded or running (with its PID and last exit status), and lets you bootstrap, boot out, reload and kickstart jobs without remembering `launchctl` syntax.

## Requirements

- macOS (uses `launchctl` and `plutil`)
- Python 3.13+

## Install

```sh
uv tool install git+https://github.com/peterqlin/launchd-tui
# or, from a checkout
uv tool install .
```

## Usage

```sh
launchd-tui                 # manage ~/Library/LaunchAgents
launchd-tui --dir ~/agents  # use a different plist directory
launchd-tui --yaml-dir ~/jobs  # use a different YAML directory
launchd-tui --version
```

| Key              | Action                                                        |
| ---------------- | ------------------------------------------------------------- |
| `↑`/`↓`, `k`/`j` | Select a job                                                  |
| `e`              | Kickstart (restarts the job if it is already running)        |
| `r`              | Reload: lint, boot out if loaded, then bootstrap (asks first) |
| `b`              | Bootstrap (load) the job                                      |
| `o`              | Boot out (unload) the job (asks first)                        |
| `ctrl+r` / `F5`  | Rescan the plist directory                                    |
| `q`              | Quit                                                          |

Job status refreshes every 5 seconds. Command results and errors appear as notifications. Plists that can't be parsed or have no `Label` are skipped with a warning.

### YAML job definitions

You can write jobs as YAML in `~/.config/launchd/` and let launchd-tui generate the plists. `~/.config/launchd/<name>.yaml` (or `.yml`) produces `~/Library/LaunchAgents/<name>.plist`. The YAML uses the same keys as a plist:

```yaml
Label: local.backup
ProgramArguments:
  - /usr/local/bin/backup
  - --quiet
StartCalendarInterval:
  Hour: 3
  Minute: 0
StandardOutPath: /Users/me/logs/backup.out.log
```

Bootstrap and reload regenerate the plist from the YAML before running `launchctl`, so the YAML is the source of truth and any edits made directly to a generated plist are overwritten. YAML-only jobs show up in the list before their plist exists. Plists without a matching YAML file are managed as before.

### Scope

launchd-tui manages jobs in your own GUI domain (`gui/<uid>`) only. It doesn't touch system daemons in `/Library/LaunchDaemons` and never runs anything as root. Each job is identified by the `Label` inside its plist, so file names don't have to match labels.

## Development

```sh
uv sync
uv run launchd-tui          # run from source
uv run pytest               # tests
uv run ruff check . && uv run ruff format --check .
uv run basedpyright         # type check
uv run textual run --dev src/launchd_tui/app.py  # with the Textual devtools console
```

CI runs all of these on `macos-latest` for every push and pull request.
