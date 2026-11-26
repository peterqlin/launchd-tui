from textual import on
from textual.app import App, ComposeResult
from textual.containers import HorizontalGroup, VerticalScroll, Vertical, Horizontal
from textual.widgets import Button, Label, Footer, Header

from launchd_tui.api import PListAPI

from typing import override

class LaunchdJobRow(HorizontalGroup):
    """a row containing info about a launchd job"""

    def __init__(self, label: str, api: PListAPI):
        super().__init__()
        self.label = label
        self.api = api

    @on(Button.Pressed, "#reload")
    def handle_reload(self, event: Button.Pressed) -> None:
        self.api.bootout(self.label)
        if self.api.bootstrap(self.label):
            event.button.variant = "success"
        else:
            event.button.variant = "error"

    @on(Button.Pressed, "#bootstrap")
    def handle_bootstrap(self, event: Button.Pressed) -> None:
        if self.api.bootstrap(self.label):
            event.button.variant = "success"
        else:
            event.button.variant = "error"

    @on(Button.Pressed, "#bootout")
    def handle_bootout(self, event: Button.Pressed) -> None:
        if self.api.bootout(self.label):
            event.button.variant = "success"
        else:
            event.button.variant = "error"

    @on(Button.Pressed, "#kickstart")
    def handle_kickstart(self, event: Button.Pressed) -> None:
        if self.api.kickstart(self.label):
            event.button.variant = "success"
        else:
            event.button.variant = "error"

    @override
    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self.label)
            with Horizontal():
                yield Button("reload", id="reload")
                yield Button("bootstrap", id="bootstrap")
                yield Button("bootout", id="bootout")
                yield Button("kickstart", id="kickstart")

class LaunchdTUI(App[None]):
    """textual app for managing launchd jobs"""

    CSS_PATH = "launchdtui.tcss"

    def __init__(self):
        super().__init__()
        self.api = PListAPI()

    @override
    def compose(self) -> ComposeResult:
        yield Header()
        yield Footer()
        yield VerticalScroll(*[LaunchdJobRow(label, self.api) for label in self.api.labels])
