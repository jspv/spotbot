from textual.app import App, ComposeResult
from textual.widgets import Static
from rich.table import Table
from rich.text import Text
from textual import events
from textual.reactive import Reactive


class Grid(Static):

    COMPONENT_CLASSES = {"grid--highlight-key"}

    DEFAULT_CSS = """
    Grid>.grid--highlight-key {
        color: red;
    }
    """

    highlight_key: Reactive[str | None] = Reactive(None)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._table_text = None

    async def watch_highlight_key(self, value) -> None:
        """If highlight key changes we need to regenerate the text."""
        self._table_text = None

    async def on_mouse_move(self, event: events.MouseMove) -> None:
        """Store any key we are moving over."""
        self.highlight_key = event.style.meta.get("key")

    def make_table(self):
        highlight_key_style = self.get_component_rich_style("grid--highlight-key")
        base_style = self.rich_style

        table = Table(show_lines=False)
        table.add_column("Col1", width=6, justify="center")
        table.add_column("Col2", width=20, justify="center")
        for key in range(5):
            hovered = self.highlight_key == key
            key_text = Text.assemble(
                (
                    f"[{key}]",
                    highlight_key_style if hovered else base_style,
                ),
                meta={"@click": f"some_action('{key}')", "key": key},
            )
            table.add_row(key_text, f"This is row {key}")

        return table

    def render(self):
        if self._table_text is None:
            self._table_text = self.make_table()
        return self._table_text

    def post_render(self, renderable):
        return renderable


class GridExample(App):
    def compose(self) -> ComposeResult:
        yield Grid()


if __name__ == "__main__":
    app = GridExample()
    app.run()
