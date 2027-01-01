import asyncio
import threading
import time
from datetime import date

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Header, Static

from ..calibration.joints import JOINTS, US_PER_DEGREE
from ..calibration.poses import MEASURED_POSES, POSES
from ..calibration.session import CalibrationSession, NotNow
from .confirm import ConfirmScreen
from .menu import MenuItem, MenuScreen

clock = time.monotonic
TICK = 0.05  # seconds between updates to the servos
STEPS = (5, 20, 1)  # us: about 0.7, 3 and 0.1 degrees

GRID = ("ABC", "GHI", "DEF", "JKL")  # knee, upper leg and shoulder of each leg
_NAMES = {"knee": "knee", "upper": "upper leg", "shoulder": "shoulder"}
_PHASES = {"off": "SERVOS OFF", "starting": "STARTING", "moving": "MOVING",
           "checking": "CHECKING LIMIT", "holding": "SERVOS ON", "cut": "POWER CUT"}
_HELP = {
    "off": "Enter: turn servo power on   r: mark repaired   arrows: choose joint   q: quit",
    "checking": "ANY KEY: stop here   SPACE: CUT POWER",
    "limit": "+/-: adjust   s: step size   Enter: save this limit   Esc: cancel\n"
             "SPACE: CUT POWER",
    "on": "arrows: choose joint   +/-: adjust   s: step size   r: mark repaired\n"
          "Enter: snap + next pose   p: choose pose   l: limits   q: quit\n"
          "SPACE: CUT POWER",
}


def today() -> str:
    return date.today().isoformat()


def _joint_name(letter: str) -> str:
    joint = JOINTS[letter]
    return f"{joint.leg.capitalize()} {_NAMES[joint.kind]}"


def _limit_instruction(limit) -> str:
    if limit.upper:
        knee = "knee 45° open" if limit.number == 2 else "shin folded"
        return f"Check {limit.number} of {limit.total}, {knee}: how far forward can it swing?"
    leg = "extended" if limit.number == 2 else "folded"
    return (f"Check {limit.number} of {limit.total}, leg {leg}: how far in can it tilt? "
            "Don't straighten it.")


class CalibrateScreen(Screen):
    """Move the robot through its key poses, correct any joint, and save the result."""

    BINDINGS = [
        Binding("up", "move(-1, 0)"), Binding("down", "move(1, 0)"),
        Binding("left", "move(0, -1)"), Binding("right", "move(0, 1)"),
        Binding("plus,equals_sign", "adjust(1)"), Binding("minus,underscore", "adjust(-1)"),
        Binding("s,S", "step"), Binding("r,R", "repaired"), Binding("enter", "next"),
        Binding("p,P", "pose"), Binding("l,L", "limits"), Binding("escape", "cancel"),
        Binding("q,Q", "leave"),
    ]

    def __init__(self, bank, servo_file) -> None:
        super().__init__()
        self.session = CalibrationSession(bank, servo_file, today=lambda: today())
        self.points = bank.points
        self.cursor = (0, 0)
        self._steps = list(STEPS)
        self._leaving = False
        self._shown: dict[str, str] = {}
        self._worker_done = threading.Event()

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="title")
        yield Static(id="instruction")
        with Horizontal(classes="heading"):
            yield Static("", classes="leg")
            for name in ("Knee", "Upper leg", "Shoulder"):
                yield Static(name)
        for letters in GRID:
            with Horizontal():
                yield Static(JOINTS[letters[0]].leg.capitalize(), classes="leg")
                for letter in letters:
                    yield Static(id=f"joint-{letter}", classes="joint")
        yield Static(id="message")
        yield Static(id="help")

    def on_mount(self) -> None:
        threading.Thread(target=self._keep_ticking, daemon=True).start()
        self.set_interval(0.1, self._refresh)
        self._refresh()

    def on_unmount(self) -> None:
        self.cut_power("Calibration closed")
        self._worker_done.set()

    # The worker. Everything that uses the serial port happens here.

    def _keep_ticking(self) -> None:
        while not (self._worker_done.is_set() and self.session.stopped):
            began = time.monotonic()
            try:
                self.session.tick(clock())
            except Exception as error:  # a bug here must not leave the servos running
                self.session.cut(f"Something went wrong: {error}")
            time.sleep(max(0.001, TICK - (time.monotonic() - began)))

    # Called by the app, whatever pop-up is open

    @property
    def live(self) -> bool:
        return self.session.phase not in ("off", "cut")

    def cut_power(self, reason: str = "Space was pressed") -> None:
        if self.live:
            self.session.cut(reason)

    def key_seen(self) -> bool:
        """Note that someone is there. True if the key only meant "stop the limit check"."""
        self.session.key_pressed(clock())
        if self.session.phase == "checking":
            self.session.halt()
            return True
        return False

    # Display

    @property
    def _letter(self) -> str:
        row, column = self.cursor
        return GRID[row][column]

    def _refresh(self) -> None:
        session, phase = self.session, self.session.phase
        if self._leaving and phase == "cut":
            self._leaving = False
            if session.cut_reason == "Finished":
                self.app.pop_screen()
                return
        pose = POSES[session.pose]
        number = f"Pose {MEASURED_POSES.index(pose.key) + 1} of 4: " if pose.key in MEASURED_POSES else ""
        heading, instruction = f"{number}{pose.title:<20}", pose.instruction
        if (limit := session.limit) and self.live:
            heading, instruction = f"Limit check: {_joint_name(limit.letter)}", _limit_instruction(limit)
        self._put("title", f"Calibrate   {heading} {_PHASES[phase]}")
        self._put("instruction", instruction, layout=True)
        for letter in JOINTS:
            cell = self._put(f"joint-{letter}", self._describe(letter))
            cell.set_class(letter == self._letter, "chosen")
            cell.set_class(self.live and letter in (session.changed.keys() | session.unset), "changed")
        self._put("message", self._message())
        mode = "off" if not self.live else "checking" if phase == "checking" else (
            "limit" if session.limit else "on")
        self._put("help", _HELP[mode])
        self.set_class(self.live, "powered")

    def _put(self, name: str, text: str, layout: bool = False) -> Static:
        """Show this text, if it isn't there already: redrawing is slow on the Pi."""
        widget = self.query_one(f"#{name}", Static)
        if self._shown.get(name) != text:
            self._shown[name] = text
            widget.update(Text(text), layout=layout)
        return widget

    def _describe(self, letter: str) -> str:
        session = self.session
        saved = self.points.get(letter, POSES[session.pose].point_name(JOINTS[letter]))
        now = session.reported.get(letter) if self.live else saved.us
        text = "-" if now is None else f"{now:g}"
        if self.live and letter in session.changed:
            text = f"[{'-' if saved.us is None else format(saved.us, 'g')} > {text}]"
        elif self.live and letter in session.unset:
            text += " (set)"
        elif saved.check:
            text += " (check)"
        if letter in session.at_stop:
            text += " (stop)"
        return ("*" if letter in session.repaired else " ") + text

    def _message(self) -> str:
        session = self.session
        if session.idle_warning is not None:
            return f"No key pressed for 10 minutes. Cutting power in {session.idle_warning} s: press any key."
        if session.phase == "cut" and session.cut_reason:
            return f"{session.cut_reason}. Fold the legs into Resting before turning power on again."
        letter, joint = self._letter, JOINTS[self._letter]
        if session.limit:
            if session.phase == "moving":
                return "Getting into position."
            if session.phase == "checking":
                return "Press any arrow key just before it touches anything."
            if session.limit_reached:
                return "This is as far as this check goes. If nothing touches, press Enter."
            return "Leave a gap of 2-3 mm to anything it could touch, then press Enter."
        name = POSES[session.pose].point_name(joint)
        shared = [POSES[key].title for key in MEASURED_POSES
                  if key != session.pose and POSES[key].point_name(joint) == name]
        also = f" Also used in {', '.join(shared)}." if shared else ""
        repaired = " Marked repaired." if letter in session.repaired else ""
        return f"{letter}: {_joint_name(letter).lower()}, {name}. Step {self._steps[0]} µs.{also}{repaired}"

    # Actions

    def action_move(self, rows: int, columns: int) -> None:
        row, column = self.cursor
        self.cursor = (min(3, max(0, row + rows)), min(2, max(0, column + columns)))
        self._refresh()

    def action_step(self) -> None:
        self._steps.append(self._steps.pop(0))
        self._refresh()

    def action_repaired(self) -> None:
        try:
            self.session.mark_repaired(self._letter)
        except OSError as error:
            self.notify(f"Not saved: {error}", severity="error")
        self._refresh()

    def action_adjust(self, direction: int) -> None:
        letter = self.session.limit.letter if self.session.limit else self._letter
        try:
            message = self.session.adjust(letter, direction * JOINTS[letter].sign * self._steps[0])
        except NotNow as error:
            message = str(error)
        if message:
            self.notify(message, severity="warning")
        self._refresh()

    @work(exclusive=True)
    async def action_next(self) -> None:
        if not self.live:
            await self._power_on()
        elif self.session.limit:
            await self._snap_limit()
        elif await self._snap():
            following = (MEASURED_POSES.index(self.session.pose) + 1) % len(MEASURED_POSES)
            if await self._try(lambda: self.session.go(MEASURED_POSES[following])) and not following:
                self.notify("All poses are done. Press l to check limits, or q to finish.")

    @work(exclusive=True)
    async def action_pose(self) -> None:
        if not await self._settle_changes():
            return
        items = [MenuItem(str(i), POSES[key].title, key) for i, key in enumerate(MEASURED_POSES, 1)]
        pose = await self.app.push_screen_wait(MenuScreen("Go to pose", items))
        if pose:
            await self._try(lambda: self.session.go(pose))

    @work(exclusive=True)
    async def action_limits(self) -> None:
        if not await self._settle_changes():
            return
        items = []
        for i, letter in enumerate(self.session.limits_to_check(), 1):
            end, way = ("high", "forwards") if JOINTS[letter].kind == "upper" else ("low", "inwards")
            ready = all(self.points.get(letter, name).us is not None for name in JOINTS[letter].point_names)
            state = self._limit_state(letter, end) if ready else "measure its poses first"
            items.append(MenuItem(str(i), f"{_joint_name(letter)}, {way}: {state}", letter if ready else None))
        letter = await self.app.push_screen_wait(MenuScreen("Check a limit", items))
        if letter and await self._try(lambda: self.session.check_limit(letter)):
            self.cursor = next((row, letters.index(letter)) for row, letters in enumerate(GRID)
                               if letter in letters)

    def _limit_state(self, letter: str, end: str) -> str:
        checked = self.points.limit_checked(letter, end)
        if JOINTS[letter].kind != "upper" or self.session.folded_limit_known(letter):
            return "checked" if checked else (
                "checked with shin folded only" if JOINTS[letter].kind == "upper" else "not checked")
        return "not checked"

    @work(exclusive=True)
    async def action_cancel(self) -> None:
        if self.session.limit:
            await self._try(self.session.cancel_limit)

    @work(exclusive=True)
    async def action_leave(self) -> None:
        if not self.live:
            self.app.pop_screen()
        elif self.session.limit:
            self.notify("Press Esc to cancel the limit check first.")
        elif await self._settle_changes() and await self._try(self.session.finish):
            self._leaving = True

    # Steps shared by the actions

    async def _try(self, command) -> bool:
        """Run a session command, giving the servos a moment to arrive if they need it."""
        for attempt in range(40):
            try:
                command()
                return True
            except NotNow as error:
                if "try again" not in str(error) or attempt == 39:
                    self.notify(str(error), severity="warning")
                    return False
            except OSError as error:
                self.notify(f"Not saved: {error}", severity="error")
                return False
            await asyncio.sleep(0.1)
        return False

    async def _power_on(self) -> None:
        question = ("Turn servo power on and hold RESTING?\n"
                    "Body propped up, legs folded, hands clear.")
        knees = [k for k in sorted(self.session.repaired) if JOINTS[k].kind == "knee"]
        others = [k for k in sorted(self.session.repaired) if JOINTS[k].kind != "knee"]
        if knees:
            question += f"\nPut the repaired knee ({', '.join(knees)}) about 20° open first."
        if others:
            question += f"\nRepaired {', '.join(others)} may jump by up to 14°."
        if await self.app.push_screen_wait(ConfirmScreen(question)):
            await self._try(lambda: self.session.power_on(clock()))

    async def _snap_limit(self) -> None:
        limit, poses = self.session.limit, self.session.poses_cut_off()
        if limit and poses:
            name = _joint_name(limit.letter).lower()
            question = (f"This limit stops the {name} before, or only just at,\n"
                        f"its position in {', '.join(poses)}.\n"
                        "Save it only if something really touches here. Save it?")
            if not await self.app.push_screen_wait(ConfirmScreen(question)):
                return
        await self._try(self.session.snap_limit)

    async def _snap(self) -> bool:
        results = []
        if not await self._try(lambda: results.append(self.session.snap())):
            return False
        for warning in results[0].warnings:
            self.notify(warning, severity="warning", timeout=15)
        for letter, us in results[0].offers.items():
            question = (f"{_joint_name(letter)} ({letter}) has shifted by {us:+g} µs, about "
                        f"{abs(us) / US_PER_DEGREE:.0f}°.\nShift its other positions and limits to match?")
            if await self.app.push_screen_wait(ConfirmScreen(question)):
                await self._try(lambda letter=letter: self.session.accept_shift(letter))
            else:
                self.session.decline_shift(letter)
        return True

    async def _settle_changes(self) -> bool:
        """Before leaving a pose: snap or discard any changes. False means stay here."""
        if not self.session.changed:
            return True
        choice = await self.app.push_screen_wait(MenuScreen("Unsaved changes", [
            MenuItem("S", "Snap: save them", "snap"),
            MenuItem("D", "Discard them", "discard"),
            MenuItem("Q", "<-- Stay here", "stay"),
        ]))
        if choice == "snap":
            return await self._snap()
        return choice == "discard" and await self._try(self.session.discard)
