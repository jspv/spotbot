from textual.app import App, ComposeResult
from textual.widgets import Static
from .Widgets.dialog import Dialog


class PrideApp(App):
    """Displays a pride flag."""

    BINDINGS = [("q", "show_quit_dialog", "Quit")]

    COLORS = ["red", "orange", "yellow", "green", "blue", "purple"]

    # def __init__(self):
    #     super().__init__()

    def compose(self) -> ComposeResult:
        self._action_targets.add("dialog")

        for color in self.COLORS:
            stripe = Static()
            stripe.styles.height = "1fr"
            stripe.styles.background = color
            yield stripe
            yield Dialog("Quit Y/N", "quit", "close_dialog", id="modal_dialog")

    def action_show_quit_dialog(self) -> None:
        dialog = self.query_one("#modal_dialog", Dialog)
        dialog.show_dialog()


if __name__ == "__main__":
    PrideApp().run()
