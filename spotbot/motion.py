"""Sit, stand and lie down, by moving the body over feet that stay where they are."""
import math
from dataclasses import dataclass
from itertools import pairwise

from .calibration.joints import JOINTS
from .calibration.poses import interpolate, targets
from .calibration.session import IDLE_LIMIT, CalibrationSession, NotNow
from .collision import MARGIN, smallest_gap
from .folding import CLOSE, PARTNER, knee_clear_us, too_far_forward
from .geometry import FOOT, HIPS, leg_angles, leg_points, to_us
from .points import PointFile

FOOT_X = 11.5  # mm ahead of its hip, where a foot is when the robot lies down
US_PER_SECOND = 110  # fastest any joint moves at speed 1, about 15 degrees per second
SPEEDS = {1: 1, 2: 2, 3: 4, 4: 6, 5: 8}  # times as fast. 5 is about 120 degrees per second.
SPARE = 1.25  # how much faster than that the servos may go, so they keep up
LONGEST_STEP = 0.06  # seconds of movement in one go, however late we are
SAMPLES = 200  # places checked along each part of a path
ROUNDING = 1  # us; limits are rounded to whole numbers
KNEE_FLOOR = 15  # mm from the knee pivot down to the floor, at least
BALANCE = 25  # mm from the middle of the body to the nearest foot, at least


@dataclass(frozen=True)
class Body:
    """Where the body is, compared with four feet on level ground."""
    height: float  # mm from the middle of the rear feet up to the rear hips
    pitch: float = 0  # degrees, front up
    back: float = 0  # mm that the rear hips have moved backwards

    def feet(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """The front and rear feet, each from its own hip, in the body's frame."""
        cos, sin = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        spots = []
        for hip in (HIPS, 0):
            x = FOOT_X + self.back + hip - hip * cos
            z = -self.height - hip * sin
            spots.append((x * cos + z * sin, z * cos - x * sin))
        return tuple(spots)

    def positions(self, points: PointFile) -> dict[str, float]:
        """Where every servo should be, in us."""
        angles = dict(zip(("front", "rear"), (leg_angles(*foot) for foot in self.feet())))
        positions = {}
        for letter, joint in JOINTS.items():
            upper, knee = angles[joint.leg.split()[0]]
            degrees = {"upper": upper, "knee": knee, "shoulder": 90}[joint.kind]
            positions[letter] = to_us(letter, degrees, points)
        return positions

    def problems(self) -> list[str]:
        """Is a knee too near the floor, or the weight too near the edge of the feet?"""
        found = []
        slope = math.radians(self.pitch)
        for name, foot in zip(("front", "rear"), self.feet()):
            pivot = leg_points(*leg_angles(*foot))[2]
            above = (pivot[0] - foot[0]) * math.sin(slope) + (pivot[1] - foot[1]) * math.cos(slope)
            if above + FOOT < KNEE_FLOOR:
                found.append(f"the {name} knees are {above + FOOT:.0f} mm from the floor")
        middle = math.cos(slope) * HIPS / 2 - self.back
        if min(middle - FOOT_X, HIPS + FOOT_X - middle) < BALANCE:
            found.append("the body is out of balance")
        return found


RESTING = "resting"
CROUCH = Body(50)  # feet just taking the weight
# Where the body goes, in order. Every other position comes from these.
# Sitting, the front legs are as straight as they go with the feet planted and the rear upper legs level.
BODIES = {"sit": Body(98, pitch=34, back=36), "stand": Body(190)}
# Getting up from a sit: first the front drops and the body slides forward, to take the weight off the
# rear legs. Then it heads for RISE, rear high and front low, but bends away to end up standing.
LEAN = Body(111, pitch=-2, back=-25)
RISE = Body(190, pitch=-30, back=-70)
NEXT = {RESTING: "sit", "sit": "stand", "stand": RESTING}


class Glide:
    """The body moves from one place to another, straight there or curving towards a third."""

    def __init__(self, start: Body, end: Body, points: PointFile, towards: Body | None = None) -> None:
        self.start, self.end, self.points, self.towards = start, end, points, towards

    def body(self, fraction: float) -> Body:
        def between(a: Body, b: Body) -> Body:
            return Body(*(x + (y - x) * fraction for x, y in zip(vars(a).values(), vars(b).values())))

        if self.towards is None:
            return between(self.start, self.end)
        return between(between(self.start, self.towards), between(self.towards, self.end))

    def at(self, fraction: float) -> dict[str, float]:
        return self.body(fraction).positions(self.points)


class Blend:
    """The joints move from one position to another. Only for getting to and from Resting."""

    def __init__(self, start: dict[str, float], end: dict[str, float]) -> None:
        self.start, self.end = start, end

    def at(self, fraction: float) -> dict[str, float]:
        return interpolate(self.start, self.end, fraction)


def ease(fraction: float) -> float:
    """Start and stop gently."""
    fraction = min(1.0, max(0.0, fraction))
    return fraction * fraction * (3 - 2 * fraction)


class Path:
    def __init__(self, start: str, end: str, points: PointFile) -> None:
        self.start, self.end, self.points = start, end, points
        resting, crouch = targets(RESTING, points), CROUCH.positions(points)
        self.parts = []
        if start == RESTING:
            self.parts.append(Blend(resting, crouch))
        if (start, end) == ("sit", "stand"):
            self.parts += [Glide(BODIES["sit"], LEAN, points), Glide(LEAN, BODIES["stand"], points, RISE)]
        else:
            self.parts.append(Glide(BODIES.get(start, CROUCH), BODIES.get(end, CROUCH), points))
        if end == RESTING:
            self.parts.append(Blend(crouch, resting))
        self._samples = [[part.at(ease(i / SAMPLES)) for i in range(SAMPLES + 1)] for part in self.parts]
        # slow enough that the fastest joint, at its fastest, keeps to the speed
        self._seconds = [
            max(abs(b[k] - a[k]) for a, b in pairwise(samples) for k in a) * SAMPLES / US_PER_SECOND
            for samples in self._samples
        ]

    @property
    def seconds(self) -> float:
        return sum(self._seconds)

    def at(self, seconds: float) -> dict[str, float]:
        for part, length in zip(self.parts, self._seconds):
            if seconds < length:
                return part.at(ease(seconds / length))
            seconds -= length
        return self.parts[-1].at(1)

    def problems(self, servos: dict) -> list[str]:
        """Everything wrong anywhere on the way, each only once."""
        found = {}
        for part, samples in zip(self.parts, self._samples):
            for i, positions in enumerate(samples):
                problems = joint_problems(positions, servos, self.points)
                if isinstance(part, Glide):
                    problems += part.body(ease(i / SAMPLES)).problems()
                found.update(dict.fromkeys(problems))
        return [f"{self.start} to {self.end}: {problem}" for problem in found]


def joint_problems(positions: dict[str, float], servos: dict, points: PointFile) -> list[str]:
    found = []
    for letter, us in positions.items():
        servo = servos[letter]
        if not servo.min_us - ROUNDING <= us <= servo.max_us + ROUNDING:
            found.append(f"servo {letter} would pass its limit")
        if JOINTS[letter].kind == "upper" and too_far_forward(letter, us, points):
            knee = PARTNER[letter]
            if JOINTS[knee].sign * (positions[knee] - knee_clear_us(knee, points)) < -CLOSE:
                found.append(f"the foot would hit the shoulder at servo {letter}")
    if smallest_gap(positions, points) < MARGIN:
        found.append("a front and rear leg would be too close")
    return found


def plan(servos: dict, points: PointFile) -> dict[tuple[str, str], Path]:
    """Every move there is, all checked. Raises NotNow if the robot can't do them safely."""
    unmeasured = [k for k, j in JOINTS.items()
                  if any(points.get(k, name).us is None or points.get(k, name).check for name in j.point_names)]
    unready = sorted({*unmeasured, *points.repaired()})
    if unready:
        raise NotNow(f"Calibrate these joints first: {', '.join(unready)}")
    try:
        paths = {(a, b): Path(a, b, points) for a, b in (*NEXT.items(), ("sit", RESTING))}
    except ValueError as error:
        raise NotNow(str(error)) from error
    problems = [problem for path in paths.values() for problem in path.problems(servos)]
    if problems:
        raise NotNow("Not safe with these settings:\n  " + "\n  ".join(problems))
    return paths


class BodySession(CalibrationSession):
    """A calibration session's power and safety rules, moving the whole body instead."""

    def __init__(self, bank) -> None:
        self.paths = plan(bank.servos, bank.points)
        self.speed = 2
        super().__init__(bank, servo_file=None, today=None)

    def _reset(self) -> None:
        super()._reset()
        self.place = RESTING  # the last pose it reached
        self._path: Path | None = None
        self._travelled = 0.0
        self._last_step: float | None = None
        self._lie_down = False
        self._factor = 1  # of the current move
        self._caps: dict[str, int] = {}  # the speed each servo has been set to, in Maestro units
        self.took: tuple[float, float] | None = None  # the last move: real seconds, planned seconds

    @property
    def heading(self) -> str | None:
        """Where it is going, if it's moving."""
        return self._path.end if self._path else None

    def next(self) -> None:
        """Start the next move. Raises NotNow if the last one hasn't finished."""
        with self._lock:
            self._must_hold()
            self._must_be_settled()
            if self._lie_down:
                raise NotNow("Lying down")
            if self.at_stop:
                raise NotNow(f"Servo {', '.join(sorted(self.at_stop))} stopped short. Press q to lie down")
            self._set_off(NEXT[self.place])

    def finish(self) -> None:
        """Lie down, after the current move if there is one, then cut the power."""
        with self._lock:
            if self.phase in ("off", "cut"):
                return
            self._lie_down = True
            if self._phase == "holding":
                self._arrived()

    def _set_off(self, place: str) -> None:
        self._path, self._travelled, self._last_step = self.paths[self.place, place], 0.0, None
        self._factor, self._elapsed = SPEEDS[self.speed], 0.0
        self._phase = "moving"

    def _arrived(self) -> None:
        self._phase = "holding"
        if self._lie_down:
            if self.place == RESTING:
                self.cut("Finished")
            else:
                self._set_off(RESTING)

    def _arrive(self, move) -> None:
        super()._arrive(move)
        if self._phase == "holding":
            self._arrived()

    def _advance(self, now: float) -> list[tuple[str, float]]:
        if self._path is None:
            return super()._advance(now)
        if self._last_step is not None:
            self._travelled += min(now - self._last_step, LONGEST_STEP) * self._factor
            self._elapsed += now - self._last_step
        self._last_step = now
        sends = []
        for letter, us in self._path.at(self._travelled).items():
            us = round(us * 4) / 4  # all the Maestro can do
            if us != self._commanded[letter]:
                self._set(letter, us)
                sends.append((letter, us))
        if self._travelled >= self._path.seconds:
            self.took = self._elapsed, self._path.seconds / self._factor
            self.place, self._path = self._path.end, None
            self._arrived()
        return sends

    def _send(self, letter: str, us: float, now: float) -> None:
        cap = math.ceil(US_PER_SECOND * self._factor * SPARE / 25)  # one unit is 25 us per second
        if letter in self.reported and self._caps.get(letter) != cap:
            self.bank.ctl.set_speed(self.bank.servos[letter].channel, cap)
            self._caps[letter] = cap
        super()._send(letter, us, now)

    def _watch_idle(self, now: float) -> None:
        """Lie down after a while, rather than dropping."""
        with self._lock:
            if now - self._last_key >= IDLE_LIMIT and not self._lie_down:
                self.finish()

    @property
    def ready(self) -> bool:
        """Can the next move start?"""
        with self._lock:
            return self.phase == "holding" and not self._lie_down and len(self._settled) == len(JOINTS)
