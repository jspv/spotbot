from dataclasses import dataclass

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import OptionList
from textual.widgets.option_list import Option


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    result: str | None  # None: not available


class MenuScreen(ModalScreen[str | None]):
    """A list of choices, picked by letter, arrows or mouse. Gives None if closed."""

    BINDINGS = [("escape,full_stop", "dismiss(None)", "Close")]

    def __init__(self, title: str, items: list[MenuItem]) -> None:
        super().__init__()
        self.title_text, self.items = title, items

    def compose(self) -> ComposeResult:
        menu = OptionList(
            *(Option(Text(f"({item.key}) {item.label}"), disabled=item.result is None)
              for item in self.items)
        )
        menu.border_title = self.title_text
        yield menu

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self.items[event.option_index].result)

    def on_key(self, event: events.Key) -> None:
        for item in self.items:
            if event.character and event.character.lower() == item.key.lower():
                event.stop()
                if item.result is not None:
                    self.dismiss(item.result)
                return
