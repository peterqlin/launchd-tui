import argparse
import sys
from pathlib import Path

from launchd_tui import __version__
from launchd_tui.api import DEFAULT_PLIST_DIR, DEFAULT_YAML_DIR, PListAPI
from launchd_tui.core import LaunchdTUI


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="launchd-tui", description="Terminal UI for managing launchd user agents."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_PLIST_DIR,
        help=f"directory containing job plists (default: {DEFAULT_PLIST_DIR})",
    )
    parser.add_argument(
        "--yaml-dir",
        type=Path,
        default=DEFAULT_YAML_DIR,
        help=f"directory of YAML job definitions (default: {DEFAULT_YAML_DIR})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if sys.platform != "darwin":
        sys.exit("launchd-tui requires macOS (launchctl is not available on this platform)")

    LaunchdTUI(PListAPI(args.dir.expanduser(), yaml_dir=args.yaml_dir.expanduser())).run()


if __name__ == "__main__":
    main()
