from textual.app import ComposeResult, RenderResult
from textual.widgets import Static
from textual.binding import Bindings
from textual.message import Message, MessageTarget
from textual.reactive import Reactive
from textual import log
from textual import events
from rich.table import Table
from rich.layout import Layout
from rich.text import Text
from rich.align import Align
from rich.panel import Panel
from textual.reactive import Reactive
import rich.repr


class Config(Static):
    _show_config = Reactive(False)

    COMPONENT_CLASSES = {
        # "body--highlight-key",
        # "body--row",
        # "body--header",
    }

    # bindings are also managed directly and not through the BINDINGS variable
    # only leaving this here since its where people will look for BINDINGS
    BINDINGS = [
        (
            "equals_sign",
            "confirm_y_n('[b]Set servos to home position[/b] Y/N', "
            "'set_servos_home','close_dialog', '[Home]')",
            "Home Servos",
        ),
        ("m", "toggle_multi_select", "Multi-Select"),
    ]

    # This is the main screen, enable focus
    can_focus = True

    # If disabled, mouse will not be processed.
    disabled: Reactive(bool) = Reactive(False)

    class StatusUpdate(Message):
        """Message to inform status widget an update is pending"""

        def __init__(self, sender: MessageTarget) -> None:
            super().__init__(sender)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def __rich_repr__(self) -> rich.repr.Result:
        yield from super().__rich_repr__()

    def show_config(self) -> None:
        """Make the Config widget visible"""
        self._show_config = True

    def hide_status(self) -> None:
        """Hide the Config widget"""
        self._show_config = False

    ###########
    # Actions #
    ###########

    def watch_show_config(self, show_config: bool) -> None:
        self.app.set_class(show_config, "-show-config")
