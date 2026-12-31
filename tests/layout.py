from textual.app import App, ComposeResult
from textual.widgets import Static, Button, Footer
from textual.containers import Container, Horizontal


class jButton(Button):
    BINDINGS = [("f", "delete", "remove this button")]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


class diag(Static):
    def compose(self) -> ComposeResult:
        yield Container(
            Static("This is a box", id="message"),
            Horizontal(
                Button("but1islong", id="but1"),
                Button(
                    "but2",
                ),
                id="butts",
            ),
            id="dialog",
        )


class LayoutExample(App):
    CSS_PATH = "layout.css"

    BINDINGS = [("q", "quit", "Exit")]

    # def compose(self) -> ComposeResult:
    #     yield Static("One", id="one", classes="box")
    #     yield Static("Two", id="two", classes="box")
    #     yield Static("Three", classes="box")
    #     yield jButton(id="but")
    #     yield Horizontal(Static("Four", classes="b2"), Static("Five", classes="b2"))
    #     yield Button(id="but2")
    #     yield Static("Six", id="six", classes="box")
    #     yield Footer()

    def compose(self) -> ComposeResult:
        # def compose(self) -> ComposeResult:
        yield Static("One", id="one", classes="box")
        yield Static("Two", id="two", classes="box")
        yield Static("Three", classes="box")
        yield jButton(id="but")
        yield Horizontal(Static("Four", classes="b2"), Static("Five", classes="b2"))
        yield Button(id="but2")
        yield Static("Six", id="six", classes="box")
        yield Footer()
        yield diag()


    def action_delete(self):
        but = self.query_one("#but")
        # but.can_focus = False
        but.visible = False
        # self.app.set_focus(None)
        self.bind("q", "quit", description="Quit - Rebound")


if __name__ == "__main__":
    app = LayoutExample()
    app.run()
