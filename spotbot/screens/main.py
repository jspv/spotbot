import asyncio
from itertools import cycle

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from ..bank import NotReady
from ..Widgets.servo_table import ServoRow, ServoTable
from .confirm import ConfirmScreen
from .menu import MenuItem, MenuScreen

START_GAP = 0.5  # seconds between servos, so they don't all draw power at once

MENUS = {
    "main": ("Main Menu", [
        MenuItem("C", "Calibrate", "calibrate"),
        MenuItem("I", "Change increment µs", "menu us"),
        MenuItem("N", "Change increment ∠", "menu angle"),
        MenuItem("M", "Switch Mode µs/∠", "mode"),
        MenuItem("L", "Load Config", None),
        MenuItem("S", "Save Config", "save"),
        MenuItem("D", "Set Speed", None),
        MenuItem("A", "Set Acceleration", None),
        MenuItem("E", "Sequence Menu", None),
        MenuItem("Q", "<-- Back", "close"),
    ]),
    "us": ("Servo Increment (µs)", [
        *(MenuItem(key, f"{us} µs", f"us {us}") for key, us in
          zip("125xblcd", (1, 2, 5, 10, 20, 50, 100, 200))),
        MenuItem("Q", "<-- Back", "menu main"),
    ]),
    "angle": ("Servo Increment (∠)", [
        *(MenuItem(key, f"{deg:g}°", f"angle {deg}") for key, deg in
          zip("0125xbcd", (0.5, 1, 2, 5, 10, 20, 45, 90))),
        MenuItem("Q", "<-- Back", "menu main"),
    ]),
}


class MainScreen(Screen):
    """Select servos and move them, one or several at a time."""

    BINDINGS = [
        Binding("full_stop", "menu", "Menu", key_display="."),
        Binding("backslash", "power", "Servo power", key_display="\\"),
        Binding("equals_sign", "home", "Home", key_display="="),
        Binding("up", "nudge(1)", "Up"),
        Binding("down", "nudge(-1)", "Down"),
        Binding("0", "servo_off", "Off"),
        Binding("m,M", "multi_select", "Multi", key_display="m"),
        Binding("q,Q", "quit", "Quit", key_display="q"),
        *(Binding(f"{letter.lower()},{letter}", f"select('{letter}')", show=False)
          for letter in "ABCDEFGHIJKL"),
    ]

    def __init__(self, app) -> None:
        super().__init__()
        self.bank, self.servo_configfile = app.bank, app.servo_configfile
        self.selection: list[str] = []
        self.multi_select = False
        self.mode = "us"
        self.increments = {"us": 10, "angle": 5.0}
        self._to_poll = cycle(self.bank.servos)

    def compose(self) -> ComposeResult:
        yield Header()
        yield ServoTable(self.bank.servos)
        yield Static(id="status")
        yield Footer()

    def on_mount(self) -> None:
        self._show_status()
        self.set_interval(0.1, self._poll_one)

    # Display

    def _show_status(self) -> None:
        unit = "µs" if self.mode == "us" else "∠"
        self.query_one("#status", Static).update(
            " | ".join((
                f"Servo Relay: {'ON' if self.bank.powered else 'Off'}",
                f"Mode: {unit}",
                f"Increment: {self.increments[self.mode]:g} {unit}",
                f"Multiselect: {'On' if self.multi_select else 'Off'}",
            ))
        )
        self.set_class(self.bank.powered, "powered")

    def _show(self, letters) -> None:
        table = self.query_one(ServoTable)
        for letter in letters:
            table.show_position(letter, self.bank.servos[letter].position_us)

    def _poll_one(self) -> None:
        """Keep one position at a time up to date, since servos move slowly."""
        if self.live:
            with self._cut_on_silence():
                self._show([next(self._to_poll)])

    def _cut_on_silence(self):
        return _CutOnSilence(self)

    @property
    def live(self) -> bool:
        """Is this screen in charge of powered servos? The calibration screen takes over from it."""
        return self.bank.powered and not self.app.calibrating

    def on_screen_resume(self) -> None:
        self._show_status()

    def cut_power(self) -> None:
        self.bank.power_off()
        table = self.query_one(ServoTable)
        for letter in self.bank.servos:
            table.show_position(letter, 0)
        self._show_status()

    # Actions

    def action_select(self, letter: str) -> None:
        if letter in self.selection:
            self.selection.remove(letter)
        elif self.multi_select:
            self.selection.append(letter)
        else:
            self.selection = [letter]
        self.query_one(ServoTable).show_selection(self.selection)

    def on_servo_row_picked(self, message: ServoRow.Picked) -> None:
        self.action_select(message.letter)

    def action_multi_select(self) -> None:
        self.multi_select = not self.multi_select
        self._show_status()

    def action_nudge(self, direction: int) -> None:
        with self._cut_on_silence():
            for letter in self.selection:
                us = self._step_us(letter)
                if us is None:
                    self.notify(f"{letter} has no measured angles yet. Use µs mode.")
                elif not self.bank.nudge(letter, direction * us):
                    self.notify(f"{letter} is off. Press = to start it.")
                elif self.bank.held_back:
                    self.notify(self.bank.held_back)
            self._show(self.selection)

    def _step_us(self, letter: str) -> float | None:
        step = self.increments[self.mode]
        if self.mode == "us":
            return step
        servo = self.bank.servos[letter]
        zero = servo.deg_to_us(0)
        return None if zero is None else servo.deg_to_us(step) - zero

    def action_servo_off(self) -> None:
        with self._cut_on_silence():
            for letter in self.selection:
                self.bank.stop(letter)
            self._show(self.selection)

    @work
    async def action_power(self) -> None:
        if self.bank.powered:
            self.cut_power()
        elif await self.app.push_screen_wait(ConfirmScreen("Turn servo power on?")):
            try:
                self.bank.power_on()
            except NotReady as error:
                self.notify(str(error), severity="error")
            self._show_status()

    @work
    async def action_home(self) -> None:
        letters = self.selection or list(self.bank.servos)
        names = ", ".join(letters) if self.selection else "ALL servos"
        question = f"Start {names} at Resting?\nFold the legs first: servos can jump as they start."
        if not await self.app.push_screen_wait(ConfirmScreen(question)):
            return
        with self._cut_on_silence():
            for i, letter in enumerate(list(letters)):
                if i:
                    await asyncio.sleep(START_GAP)
                try:
                    self.bank.start(letter)
                except NotReady as error:
                    self.notify(str(error), severity="error")
                    return
                self._show([letter])

    @work
    async def action_menu(self) -> None:
        choice = "menu main"
        while choice and choice.startswith("menu "):
            choice = await self.app.push_screen_wait(MenuScreen(*MENUS[choice[5:]]))
        if choice == "mode":
            self.mode = "angle" if self.mode == "us" else "us"
        elif choice == "save":
            try:
                self.servo_configfile.save()
                self.notify("Config saved")
            except OSError as error:
                self.notify(f"Not saved: {error}", severity="error")
        elif choice == "calibrate":
            self.app.calibrate()
        elif choice and choice != "close":
            mode, value = choice.split()
            self.mode, self.increments[mode] = mode, float(value)
        self._show_status()

    @work
    async def action_quit(self) -> None:
        if await self.app.push_screen_wait(ConfirmScreen("Quit?")):
            self.cut_power()
            self.app.exit()


class _CutOnSilence:
    """Cut servo power if the Maestro stops answering."""

    def __init__(self, screen: MainScreen) -> None:
        self.screen = screen

    def __enter__(self) -> None:
        pass

    def __exit__(self, kind, error, traceback) -> bool:
        if kind is None or not issubclass(kind, OSError):
            return False
        self.screen.cut_power()
        self.screen.notify(
            f"Maestro did not answer, so servo power is off: {error}", severity="error"
        )
        return True
