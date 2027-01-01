from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Static

LAYOUT = ("ABCDEF", "GHIJKL")  # left and right sides of the robot


def _line(key: str, name: str, us: str, angle: str) -> Text:
    return Text(f"{key:^3} {name:<20} {us:>7} {angle:>5}", no_wrap=True)


class ServoRow(Static):
    class Picked(Message):
        def __init__(self, letter: str) -> None:
            super().__init__()
            self.letter = letter

    def __init__(self, servo) -> None:
        super().__init__(id=f"servo-{servo.lettermap}")
        self.servo = servo
        self.show_position(0)

    def show_position(self, us: float) -> None:
        angle = self.servo.us_to_deg(us) if us else None
        self.update(
            _line(
                f"({self.servo.lettermap})",
                self.servo.description,
                f"{us:g}" if us else "off",
                "-" if angle is None else f"{angle:.1f}",
            )
        )

    def on_click(self) -> None:
        self.post_message(self.Picked(self.servo.lettermap))


class ServoTable(Horizontal):
    """All servos, three per leg, with a gap between front and rear."""

    def __init__(self, servos: dict) -> None:
        super().__init__()
        self.servos = servos

    def compose(self) -> ComposeResult:
        for letters in LAYOUT:
            with Vertical():
                yield Static(_line("", "", "µs", "∠"), classes="heading")
                for i, letter in enumerate(letters):
                    if letter in self.servos:
                        row = ServoRow(self.servos[letter])
                        row.set_class(i == 3, "rear")
                        yield row

    def show_position(self, letter: str, us: float) -> None:
        self.query_one(f"#servo-{letter}", ServoRow).show_position(us)

    def show_selection(self, letters: list[str]) -> None:
        for row in self.query(ServoRow):
            row.set_class(row.servo.lettermap in letters, "selected")
