"""One calibration session: power, moves, adjustments, snapping and the safety rules.

Two threads use this. The screen calls the commands, which never touch the serial
port. A worker calls tick() about 20 times a second, which does all the serial work.
cut() may come from either, and opens the relay without waiting for the other.
"""
import copy
import math
import threading
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import cycle

from ..bank import NotReady, ServoBank, too_far_ahead
from ..folding import PARTNER, knee_clear_us
from ..points import FORWARD_FOLDED
from .joints import JOINTS, US_PER_DEGREE
from .poses import MEASURED_POSES, POSES, duration, interpolate, route, targets
from .results import (ABSOLUTE_US, REPAIRED, allowed, apply_scale, apply_shift, folded_angle,
                      refit_advice, snap, suggest_limits)

CHANNELS = 18
MOVE_SPEED = 6  # 150 us per second: just faster than our own moves, so servos keep up
RELAY_SETTLE, START_GAP = 0.6, 0.5  # seconds
IDLE_LIMIT, IDLE_WARNING = 600, 30  # seconds
STOP_SHORT, KNEE_START = 10, 3  # degrees
LIMIT_MARGIN = 2  # degrees a limit should leave beyond every pose
STANDSTILL = 0.25  # seconds without movement before we believe a servo has stopped
CLOSE_ENOUGH = 0.3  # us; the Maestro works in quarters

START_ORDER = [*"CIFL", *"BHEK", *"AGDJ"]  # shoulders, upper legs, knees


class NotNow(Exception):
    """This can't be done at the moment; the message says why."""


@dataclass
class Move:
    to: dict[str, float]
    pose: str  # where the robot is, once it arrives
    sweep: bool = False  # a limit check, which can be halted
    began: float | None = None
    start: dict[str, float] = field(default_factory=dict)


@dataclass
class LimitCheck:
    letter: str
    end: str  # which end of the angle: low or high
    goal: float
    poses: list[str]  # still to check from
    result: float | None = None
    total: int = 1

    @property
    def upper(self) -> bool:
        """An upper leg: checked with its shin folded, then again with its knee open."""
        return JOINTS[self.letter].kind == "upper"

    @property
    def number(self) -> int:
        return self.total - len(self.poses) + 1

    @property
    def longer(self) -> bool:
        """Is this end the joint's longest pulse?"""
        return (self.end == "high") == (JOINTS[self.letter].sign > 0)

    def tighter(self, us: float) -> float:
        """This position, or the one from the previous check if that is tighter."""
        return us if self.result is None else (min if self.longer else max)(us, self.result)


@dataclass
class SnapResult:
    offers: dict[str, float]  # repaired joints, and how far they turned out to have shifted
    warnings: list[str]


class CalibrationSession:
    def __init__(self, bank: ServoBank, servo_file, today) -> None:
        self.bank, self.points, self.servo_file, self.today = bank, bank.points, servo_file, today
        self._by_channel = {s.channel: letter for letter, s in bank.servos.items()}
        self.repaired = self.points.repaired()
        self.cut_reason: str | None = None
        self._offered: dict[str, float] = {}
        self._seen_since_repair: set[tuple[str, str]] = set()  # (letter, point)
        self._lock = threading.RLock()  # the state below
        self._power_lock = threading.Lock()  # held only while switching the relay
        self._cut = threading.Event()
        self._stopped = True  # servos told to stop since the last cut
        self._phase = "off"
        self._reset()

    def _reset(self) -> None:
        self.pose = "resting"
        self.reported: dict[str, float] = {}
        self.changed: dict[str, float] = {}
        self.unset: set[str] = set()
        self.at_stop: set[str] = set()
        self.limit: LimitCheck | None = None
        self.idle_warning: int | None = None
        self._commanded: dict[str, float] = {}
        self._outbox: dict[str, float] = {}
        self._settled: set[str] = set()
        self._switched_on: dict[str, float] = {}  # when each servo got its first position
        self._still_since: dict[str, float] = {}  # when each last moved, or was told to
        self._moves: list[Move] = []
        self._then_cut = False
        self._starting: list[str] = []
        self._next_start = 0.0
        self._last_key = 0.0
        self._poll = cycle(range(CHANNELS))
        self._poll_ours = False

    @property
    def phase(self) -> str:
        """off, starting, moving, checking, holding or cut"""
        return "cut" if self._cut.is_set() else self._phase

    @property
    def stopped(self) -> bool:
        """Has every servo been told to stop?"""
        return self._stopped

    @property
    def powered(self) -> bool:
        return self.bank.powered

    # Commands, for the screen

    def mark_repaired(self, letter: str) -> None:
        with self._lock:
            self._save(lambda: self.points.set_repaired(letter, letter not in self.repaired))
            self._seen_since_repair = {seen for seen in self._seen_since_repair if seen[0] != letter}

    def power_on(self, now: float) -> None:
        with self._lock:
            if self.phase not in ("off", "cut"):
                raise NotNow("Already on")
            if self._cut.is_set() and not self._stopped:
                raise NotNow("Still switching off, try again")
            try:
                targets("resting", self.points)
            except ValueError as error:
                raise NotNow(str(error)) from error
            self._reset()
            self._last_key = now
            self.cut_reason = None
            self._starting = list(START_ORDER)
            self._phase = "starting"
            self._stopped = False
            self._cut.clear()

    def key_pressed(self, now: float) -> None:
        with self._lock:
            self._last_key = now
            self.idle_warning = None

    def go(self, pose: str) -> None:
        with self._lock:
            self._must_hold()
            self._must_be_saved()
            self._travel(pose)

    def adjust(self, letter: str, us: float) -> str | None:
        """Move one joint a little. Returns a message if it can't go that far."""
        with self._lock:
            self._must_hold()
            if too_far_ahead(self.reported[letter], self._commanded[letter], us):
                return None  # a held key: let the servo catch up first
            wanted = self._commanded[letter] + us
            low, high = self._range(letter)
            new = min(high, max(low, wanted))
            self.at_stop.discard(letter)
            self._command(letter, new)
            if self.limit is None:
                self.changed[letter] = new
                self.unset.discard(letter)
            if new == wanted:
                return None
            if self.limit:
                return "That is as far as this check goes"
            return (new in ABSOLUTE_US and refit_advice(JOINTS[letter], wanted)) or (
                f"{letter} is as far from its saved position as it may go. "
                "If it was repaired, mark it with r."
            )

    def discard(self) -> None:
        with self._lock:
            self._must_hold()
            for letter in self.changed:
                self._command(letter, self._approach(letter, self.pose))
            self.changed.clear()
            self._find_unset()

    def snap(self) -> SnapResult:
        """Save every joint where the Maestro says it is. Raises OSError if that fails."""
        with self._lock:
            self._must_hold()
            if self.limit:
                raise NotNow("Finish the limit check first")
            if self.unset:
                raise NotNow(f"Not set yet: {', '.join(sorted(self.unset))}")
            self._must_be_settled()
            pose, reported = POSES[self.pose], dict(self.reported)
            offers = {}
            # only the first time: after that, other positions have been confirmed as they are
            for letter in self.repaired - {seen for seen, _ in self._seen_since_repair}:
                old = self.points.get(letter, pose.point_name(JOINTS[letter])).us
                if old is not None and abs(reported[letter] - old) > CLOSE_ENOUGH:
                    offers[letter] = reported[letter] - old

            seen = self._seen_since_repair | {(k, pose.point_name(j)) for k, j in JOINTS.items()}

            def change():
                snap(reported, pose, self.points, self.today())
                for letter in self.repaired:
                    if all((letter, name) in seen for name in JOINTS[letter].point_names):
                        self.points.set_repaired(letter, False)
                for letter, joint in JOINTS.items():
                    self._update_angles(letter, joint)

            self._save(change)
            self._commanded.update(reported)
            self._seen_since_repair = seen
            self.changed.clear()
            self._offered = dict(offers)
            return SnapResult(offers, self._fold_warnings())

    def accept_shift(self, letter: str) -> None:
        with self._lock:
            delta, joint = self._offered[letter], JOINTS[letter]
            snapped = POSES[self.pose].point_name(joint)
            saved = {name: self.points.get(letter, name).us for name in joint.point_names}
            for name, us in saved.items():
                if name != snapped and us is not None:
                    self._must_fit({letter: us + delta})

            def change():
                apply_shift(joint, self.bank.servos[letter], self.points, snapped, delta)
                self.points.set_repaired(letter, False)

            self._save(change)
            self._offered.pop(letter)
            if self._cut.is_set():  # otherwise the next position sent, or a cut, does this
                servo = self.bank.servos[letter]
                self.bank.ctl.set_range(servo.channel, servo.min_us, servo.max_us)

    def decline_shift(self, letter: str) -> None:
        """Keep treating the joint as repaired, and come up to its other positions carefully."""
        with self._lock:
            self._offered.pop(letter, None)

    def limits_to_check(self) -> list[str]:
        """Joints with an end that no pose has reached, in starting order from the body out."""
        return [*"BHEK", *"CIFL"]

    def check_limit(self, letter: str) -> None:
        """Move one joint slowly to its suggested limit, with the rest holding still."""
        joint = JOINTS[letter]
        with self._lock:
            self._must_hold()
            self._must_be_saved()
            try:
                low, high = suggest_limits(joint, self.bank.servos[letter], self.points)
            except ValueError as error:
                raise NotNow(str(error)) from error
            if joint.kind == "upper":
                end, poses = "high", ["resting" if joint.leg.startswith("front") else "fronts_down"] * 2
            elif joint.kind == "shoulder":
                end, poses = "low", ["resting", "tall"]
            else:
                raise NotNow("Knees are checked by the poses")
            goal = high if (end == "high") == (joint.sign > 0) else low
            for pose in poses:
                self._check_route(pose)
            self.limit = LimitCheck(letter, end, goal, poses, total=len(poses))
            if self.folded_limit_known(letter) and not self.points.limit_checked(letter, end):
                poses.pop(0)  # only the second check is left
            self._sweep()

    def folded_limit_known(self, letter: str) -> bool:
        if JOINTS[letter].kind != "upper":
            return False
        folded = self.points.get(letter, FORWARD_FOLDED)
        return folded.us is not None and not folded.check

    def halt(self) -> None:
        """Stop a limit check where it is."""
        with self._lock:
            if self._phase == "checking":
                self._moves.clear()
                self._phase = "holding"

    @property
    def limit_reached(self) -> bool:
        """Did the limit check go all the way, rather than being stopped?"""
        with self._lock:
            check = self.limit
            return bool(check) and abs(self.reported[check.letter] - check.goal) <= CLOSE_ENOUGH

    def poses_cut_off(self) -> list[str]:
        """Poses this joint couldn't reach, or only just, if its limit were saved here."""
        with self._lock:
            if not self.limit:
                return []
            check, joint = self.limit, JOINTS[self.limit.letter]
            result, side = check.tighter(self.reported[check.letter]), 1 if check.longer else -1
            return [
                POSES[key].title for key in MEASURED_POSES
                if not (check.upper and check.number == 1 and POSES[key].points["knee"] != "folded")
                and (result - self.points.get(check.letter, POSES[key].point_name(joint)).us) * side
                < LIMIT_MARGIN * US_PER_DEGREE
            ]

    def snap_limit(self) -> None:
        """Keep this end of the travel, or the tighter one if it is checked from two poses."""
        with self._lock:
            self._must_hold()
            if not self.limit:
                raise NotNow("No limit is being checked")
            self._must_be_settled()
            check = self.limit
            result = check.tighter(self.reported[check.letter])
            if len(check.poses) == 1:
                servo = self.bank.servos[check.letter]

                def change():
                    if check.longer:
                        servo.max_us = math.floor(result)
                    else:
                        servo.min_us = math.ceil(result)
                    self.points.set_limit_checked(check.letter, check.end, True)

                self._save(change)
                self._end_limit()
            else:
                if check.upper:  # a limit of its own, not a first look at the same one
                    us = math.floor(result) if check.longer else math.ceil(result)
                    self._save(lambda: self.points.set(check.letter, FORWARD_FOLDED, us, self.today()))
                else:
                    check.result = check.goal = result
                check.poses.pop(0)
                self._put_back(check.letter)
                self._sweep()

    def cancel_limit(self) -> None:
        with self._lock:
            self._must_hold()
            if self.limit:
                self._end_limit()

    def finish(self) -> None:
        """Go back to Resting, then cut the power."""
        with self._lock:
            if self.phase in ("off", "cut"):
                return
            self._must_hold()
            self._must_be_saved()
            self._travel("resting")
            self._then_cut = True

    def cut(self, reason: str) -> None:
        """Cut servo power now. Never waits for the serial port or the other thread."""
        if not self._cut.is_set():
            self.cut_reason = reason
            self._stopped = False
        self._cut.set()
        with self._power_lock:
            self.bank.relay.off()

    # The worker

    def tick(self, now: float) -> None:
        if self._cut.is_set():
            self._stop_servos()
            return
        if self._phase == "off":
            return
        try:
            if not self.powered and not self._switch_on(now):
                return
            with self._lock:
                sends = self._advance(now)
            for letter, us in sends:
                if self._cut.is_set():
                    return
                self._send(letter, us, now)
            self._read_one(now)
        except NotReady as error:
            self.cut(str(error))
        except OSError as error:
            self.cut(f"Maestro did not answer: {error}")
        if not self._cut.is_set():
            self._watch_idle(now)

    def _switch_on(self, now: float) -> bool:
        self.bank.prepare()
        with self._power_lock:
            if self._cut.is_set():
                return False
            self.bank.relay.on()
        self._next_start = now + RELAY_SETTLE
        return True

    def _advance(self, now: float) -> list[tuple[str, float]]:
        """Work out what to send next, as (letter, us) pairs."""
        sends = list(self._outbox.items())
        self._outbox.clear()
        if self._starting:
            if now >= self._next_start:
                letter = self._starting.pop(0)
                us = self._first_position(letter)
                self._set(letter, us)
                sends.append((letter, us))
                self._next_start = now + START_GAP
        elif self._phase == "starting":
            if now >= self._next_start:
                self._queue_arrival("resting")
        elif self._moves:
            move = self._moves[0]
            if move.began is None:
                move.began, move.start = now, {k: self._commanded[k] for k in move.to}
                self._phase = "checking" if move.sweep else "moving"
            seconds = duration(move.start, move.to) * (2 if move.sweep else 1)
            fraction = (now - move.began) / seconds if seconds else 1
            for letter, us in interpolate(move.start, move.to, fraction).items():
                if us != self._commanded[letter]:
                    self._set(letter, us)
                    sends.append((letter, us))
            if fraction >= 1:
                self._arrive(self._moves.pop(0))
        return sends

    def _arrive(self, move: Move) -> None:
        self.pose = move.pose
        if self._moves:
            return
        if self._then_cut:
            self.cut("Finished")
            return
        self._phase = "holding"
        self._find_unset()

    def _find_unset(self) -> None:
        """Joints left short of this pose on purpose, for the owner to bring into place."""
        self.unset = set() if self.limit else {
            letter for letter in JOINTS
            if self._approach(letter, self.pose) != targets(self.pose, self.points)[letter]
        }

    def _send(self, letter: str, us: float, now: float) -> None:
        servo = self.bank.servos[letter]
        if not ABSOLUTE_US[0] <= us <= ABSOLUTE_US[1]:
            self.cut(f"Servo {letter} was about to be sent to {us:g} µs, outside its safe range")
            return
        self._still_since[letter] = now
        if letter not in self.reported:
            self.bank.ctl.set_speed(servo.channel, MOVE_SPEED)
            self.reported[letter] = us
            self._switched_on[letter] = now
        # the driver holds the normal limits, widened only as far as this one position
        self.bank.ctl.set_range(servo.channel, min(servo.min_us, us), max(servo.max_us, us))
        servo.position_us = us

    def _read_one(self, now: float) -> None:
        """Check one channel: in turn, or one of ours that we're waiting for."""
        waiting = [k for k in self._commanded if k not in self._settled] if self._phase == "holding" else []
        self._poll_ours = bool(waiting) and not self._poll_ours
        if self._poll_ours:
            channel = self.bank.servos[waiting[0]].channel
        else:
            channel = next(self._poll)
        letter = self._by_channel.get(channel)
        with self._lock:
            expected = self._commanded.get(letter)
        us = self.bank.ctl.get_position_us(channel)
        if expected is None:
            if us:
                name = f"Servo {letter}" if letter else f"Channel {channel}"
                self.cut(f"{name} switched on by itself")
            return
        if not us:
            if now - self._switched_on[letter] < STANDSTILL:
                return  # only just told to switch on
            self.cut(f"Servo {letter} switched off by itself. A dip in the power supply?")
            return
        with self._lock:
            if self._commanded.get(letter) != expected:
                return  # it was moved on while we were reading
            if abs(us - expected) < CLOSE_ENOUGH:
                self._settled.add(letter)
                self.at_stop.discard(letter)
            elif us != self.reported[letter]:
                self._still_since[letter] = now
            elif (self._phase == "holding" and letter not in self._outbox
                  and now - self._still_since[letter] >= STANDSTILL):
                self._settled.add(letter)  # it stopped early: the Maestro's own limit
                self.at_stop.add(letter)
            self.reported[letter] = us

    def _stop_servos(self) -> None:
        if self._stopped:
            return
        for servo in self.bank.servos.values():
            with suppress(OSError):
                servo.stop()
            self.bank.ctl.set_range(servo.channel, servo.min_us, servo.max_us)
        self._stopped = True

    def _watch_idle(self, now: float) -> None:
        with self._lock:
            idle = now - self._last_key
            if idle >= IDLE_LIMIT + IDLE_WARNING:
                self.cut("No key was pressed for 10 minutes")
            elif idle >= IDLE_LIMIT:
                self.idle_warning = math.ceil(IDLE_LIMIT + IDLE_WARNING - idle)

    # Shared rules. All of these need the lock.

    def _must_hold(self) -> None:
        if self.phase in ("off", "cut"):
            raise NotNow("Servo power is off")
        if self.phase != "holding" or self._moves:
            raise NotNow("Still moving")

    def _must_be_saved(self) -> None:
        if self.changed:
            raise NotNow(f"Unsaved changes: {', '.join(sorted(self.changed))}")
        if self.limit:
            raise NotNow("Finish the limit check first")

    def _must_be_settled(self) -> None:
        if self._outbox or len(self._settled) < len(JOINTS):
            raise NotNow("Still moving, try again in a moment")

    def _must_fit(self, positions: dict[str, float]) -> None:
        for letter, us in positions.items():
            advice = refit_advice(JOINTS[letter], us)
            if advice:
                raise NotNow(advice)

    def _set(self, letter: str, us: float) -> None:
        self._commanded[letter] = us
        self._settled.discard(letter)

    def _command(self, letter: str, us: float) -> None:
        self._set(letter, us)
        self._outbox[letter] = us

    def _range(self, letter: str) -> tuple[float, float]:
        joint, servo = JOINTS[letter], self.bank.servos[letter]
        name = POSES[self.pose].point_name(joint)
        if self.limit:
            if letter != self.limit.letter:
                here = self._commanded[letter]
                return here, here
            return tuple(sorted((self.points.get(letter, name).us, self.limit.goal)))
        return allowed(joint, servo, self.points, name, letter in self.repaired)

    def _first_position(self, letter: str) -> float:
        joint = JOINTS[letter]
        us = targets("resting", self.points)[letter]
        if joint.kind != "knee":
            return us
        degrees = REPAIRED if letter in self.repaired else KNEE_START
        return us + joint.sign * degrees * US_PER_DEGREE

    def _approach(self, letter: str, pose: str) -> float:
        """Where to take a joint for this pose: all the way only if its position is known."""
        joint, name = JOINTS[letter], POSES[pose].point_name(JOINTS[letter])
        saved, us = self.points.get(letter, name), targets(pose, self.points)[letter]
        stale = letter in self.repaired and (letter, name) not in self._seen_since_repair
        if name == "folded" and stale:
            return self._first_position(letter)
        if name in ("level", "vertical") and saved.us is not None:
            return us  # these are nowhere near a stop
        if saved.us is None or stale:
            return us - joint.sign * STOP_SHORT * US_PER_DEGREE
        return us

    def _travel(self, pose: str) -> None:
        for step in self._check_route(pose):
            self._queue_arrival(step)

    def _check_route(self, pose: str) -> list[str]:
        """The poses on the way there, if every position on it is in the servos' range."""
        steps = route(self.pose_after_moves(), pose)[1:] or [pose]
        for step in steps:
            self._must_fit({letter: self._approach(letter, step) for letter in JOINTS})
        return steps

    def pose_after_moves(self) -> str:
        return self._moves[-1].pose if self._moves else self.pose

    def _queue_arrival(self, pose: str) -> None:
        self._moves.append(Move({k: self._approach(k, pose) for k in JOINTS}, pose))
        self._phase = "moving"

    def _put_back(self, letter: str) -> None:
        pose = self.pose_after_moves()
        self._moves.append(Move({letter: self._approach(letter, pose)}, pose))
        self._phase = "moving"

    def _sweep(self) -> None:
        check, pose = self.limit, self.limit.poses[0]
        self._travel(pose)
        if check.upper and check.number == 2:
            knee = PARTNER[check.letter]
            self._moves.append(Move({knee: knee_clear_us(knee, self.points)}, pose))
        self._moves.append(Move({check.letter: check.goal}, pose, sweep=True))

    def _end_limit(self) -> None:
        check, self.limit = self.limit, None
        self._put_back(check.letter)
        if check.upper:
            self._put_back(PARTNER[check.letter])  # only now, or the foot could hit the shoulder
        if self.pose_after_moves() not in ("resting", "tall"):
            self._travel("resting")

    def _update_angles(self, letter: str, joint) -> None:
        """Refresh the degree scale and the limits that the measured points settle."""
        servo = self.bank.servos[letter]
        apply_scale(joint, servo, self.points)
        try:
            low, high = suggest_limits(joint, servo, self.points)
        except ValueError:
            if joint.kind == "knee":  # the fold is a limit by itself
                folded = self.points.get(letter, "folded").us
                if joint.sign > 0:
                    servo.min_us = math.ceil(folded)
                else:
                    servo.max_us = math.floor(folded)
            return
        unseen = {"upper": "high", "shoulder": "low"}.get(joint.kind)
        for end in ("low", "high"):
            upwards = (end == "high") == (joint.sign > 0)
            if end != unseen:
                self.points.set_limit_checked(letter, end, True)
            elif self.points.limit_checked(letter, end):
                continue  # found on the robot, which beats the sums
            if upwards:
                servo.max_us = high if end != unseen else min(high, servo.max_us)
            else:
                servo.min_us = low if end != unseen else max(low, servo.min_us)

    def _fold_warnings(self) -> list[str]:
        warnings = []
        for letter, joint in JOINTS.items():
            angle = folded_angle(joint, self.points) if joint.kind == "knee" else None
            if angle is not None and abs(angle) > 10:
                warnings.append(f"Servo {letter} folds at {angle:.0f}°, not near 0°. "
                                "Check its square and straight positions.")
        return warnings

    def _save(self, change) -> None:
        """Make a change and write both files, or leave everything as it was."""
        points_before = self.points.copy_data()
        servos_before = {k: copy.copy(vars(s)) for k, s in self.bank.servos.items()}
        try:
            change()
            self.points.save()
            self.servo_file.save()
        except OSError:
            self.points.restore_data(points_before)
            self.repaired = self.points.repaired()
            for letter, values in servos_before.items():
                vars(self.bank.servos[letter]).update(values)
            with suppress(OSError):
                self.points.save()
            raise
        self.repaired = self.points.repaired()
