import os
import subprocess
import plistlib
from pathlib import Path

class PListAPI:
    """
    functional reqs:
    - [x] see all plist files
    - [x] save changes w/ bootout + bootstrap
    - [x] kickstart jobs
    - [ ] create plist files
    - [ ] edit plist files
    - [ ] delete plist files
    """

    def __init__(self) -> None:
        self.plist_dir = Path.home() / "Library/LaunchAgents/"
        self.files = [item for item in self.plist_dir.iterdir() if item.is_file() and item.suffix.lower() == ".plist"]
        self.labels = [self._get_label(f) for f in self.files]

    def _get_label(self, plist_path: Path) -> str:
        """returns the label of a job in a plist file"""
        with plist_path.open("rb") as f:
            data = plistlib.load(f)
        return data["Label"]

    def _lint(self, label: str) -> bool:
        """returns whether a plist file is properly formatted"""

        plist_path = self.plist_dir / f"{label}.plist"
        result = subprocess.run(
            ["plutil", "-lint", plist_path],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("plist file linted successfully")
        else:
            print(f"failed with exit code {result.returncode}")
            print(result.stderr.strip())

        return result.returncode == 0

    def bootstrap(self, label: str) -> bool:
        """attempts to bootstrap a job, returns true if successful, false otherwise"""

        # assume plist file name matches label
        plist_path = self.plist_dir / f"{label}.plist"
        domain_target = f"gui/{os.getuid()}"
        result = subprocess.run(
            ["launchctl", "bootstrap", domain_target, str(plist_path)],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("service bootstrapped successfully")
        else:
            print(f"failed with exit code {result.returncode}")
            print(result.stderr.strip())
        return result.returncode == 0

    def bootout(self, label: str) -> bool:
        """attempts to bootout a job, returns true if successful, false otherwise"""

        domain_target = f"gui/{os.getuid()}/{label}"
        result = subprocess.run(
            ["launchctl", "bootout", domain_target],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("service booted out successfully")
        else:
            print(f"failed with exit code {result.returncode}")
            print(result.stderr.strip())
        return result.returncode == 0

    def kickstart(self, label: str) -> bool:
        """attempts to kickstart a job, returns true if successful, false otherwise"""

        domain_target = f"gui/{os.getuid()}/{label}"
        result = subprocess.run(
            ["launchctl", "kickstart", "-k", domain_target],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("service kickstarted successfully")
        else:
            print(f"failed with exit code {result.returncode}")
            print(result.stderr.strip())
        return result.returncode == 0
