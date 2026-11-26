from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("launchd-tui")
except PackageNotFoundError:
    __version__ = "0.0.0"
