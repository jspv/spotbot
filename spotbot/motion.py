"""Sit, stand and lie down, by moving the body over feet that stay where they are."""
import math
from dataclasses import dataclass, replace
from itertools import pairwise

from .calibration.joints import JOINTS
from .calibration.poses import interpolate, targets
from .calibration.session import IDLE_LIMIT, CalibrationSession, NotNow
from .collision import MARGIN, smallest_gap
from .folding import CLOSE, PARTNER, knee_clear_us, too_far_forward
from .geometry import (
    FOOT,
    HIP_BELOW,
    HIP_OUT,
    HIPS,
    SHOULDERS,
    joint_angles,
    leg_points,
    to_us,
)
from .points import FORWARD_FOLDED, Point, PointFile

FOOT_X = 11.5  # mm ahead of its hip, where a foot is when the robot lies down
US_PER_SECOND = 110  # fastest any joint moves at speed 1, about 15 degrees per second
SPEEDS = {1: 1, 2: 2, 3: 4, 4: 6, 5: 8}  # times as fast. 5 is about 120 degrees per second.
SPARE = 1.25  # how much faster than that the servos may go, so they keep up
LONGEST_STEP = 0.06  # seconds of movement in one go, however late we are
SAMPLES = 60  # places checked along each part of a path. The Pi needs a while for each.
ROUNDING = 1  # us; limits are rounded to whole numbers
KNEE_FLOOR = 15  # mm from the knee pivot down to the floor, at least
BALANCE = 25  # mm from the middle of the body to the edge of the area between the feet, at least
MOMENTUM = 15  # mm of that which starting and stopping may use up, at most, whatever the speed
GRAVITY = 9810  # mm per second, per second


LEGS = ("front left", "front right", "rear left", "rear right")
FOOT_OUT = SHOULDERS / 2 + HIP_OUT  # mm from the middle of the robot to each foot


@dataclass(frozen=True)
class Body:
    """Where the body is, compared with four feet on level ground."""
    height: float  # mm from the middle of the rear feet up to the rear hips
    pitch: float = 0  # degrees, front up
    back: float = 0  # mm that the rear hips have moved backwards
    side: float = 0  # mm that the body has moved to its left
    lift: float = 0  # mm that one foot is off the ground
    lifted: str = ""  # which leg that is

    def towards(self, other: "Body", fraction: float) -> "Body":
        """Part of the way from here to there."""
        def mix(name):
            return getattr(self, name) + (getattr(other, name) - getattr(self, name)) * fraction

        return Body(*(mix(name) for name in ("height", "pitch", "back", "side", "lift")),
                    self.lifted or other.lifted)

    def ground(self, leg: str) -> tuple[float, float]:
        """Where this foot belongs on the floor: forwards from where the rear hips rest, and left."""
        return (FOOT_X + (HIPS if leg.startswith("front") else 0), FOOT_OUT if leg.endswith("left") else -FOOT_OUT)

    def foot(self, leg: str) -> tuple[float, float, float]:
        """This foot from its own shoulder axis, in the body's frame: forwards, outwards and up."""
        slope = math.radians(self.pitch)
        cos, sin = math.cos(slope), math.sin(slope)
        hip = HIPS if leg.startswith("front") else 0
        x, y = self.ground(leg)
        x += self.back - hip * cos
        z = -self.height - hip * sin + (self.lift if leg == self.lifted else 0)
        out = (y - self.side) * (1 if y > 0 else -1) - SHOULDERS / 2
        return x * cos + z * sin, out, z * cos - x * sin - HIP_BELOW

    def positions(self, points: PointFile) -> dict[str, float]:
        """Where every servo should be, in us."""
        angles = {leg: dict(zip(("shoulder", "upper", "knee"), joint_angles(*self.foot(leg)))) for leg in LEGS}
        return {letter: to_us(letter, angles[joint.leg][joint.kind], points) for letter, joint in JOINTS.items()}

    def middle(self) -> tuple[float, float]:
        """The middle of the body on the floor, which is where the weight is taken to be."""
        return math.cos(math.radians(self.pitch)) * HIPS / 2 - self.back, self.side

    def balance(self) -> float:
        """Millimetres from there to the edge of the area between the feet on the ground. Negative is outside."""
        order = ("front left", "rear left", "rear right", "front right")  # anticlockwise, from above
        feet = [self.ground(leg) for leg in order if not (self.lift and leg == self.lifted)]
        x, y = self.middle()
        return min(((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / math.dist((ax, ay), (bx, by))
                   for (ax, ay), (bx, by) in zip(feet, feet[1:] + feet[:1]))

    def problems(self) -> list[str]:
        """Is a knee too near the floor, or the weight too near the edge of the feet?"""
        found = []
        slope = math.radians(self.pitch)
        for leg in LEGS:
            _, upper, knee = joint_angles(*self.foot(leg))
            _, _, pivot, foot = leg_points(upper, knee)
            above = (pivot[0] - foot[0]) * math.sin(slope) + (pivot[1] - foot[1]) * math.cos(slope)
            if above + FOOT < KNEE_FLOOR:
                found.append(f"the {leg} knee is {above + FOOT:.0f} mm from the floor")
        if self.balance() < BALANCE:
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
TOUR = "tour"  # every direction the body can move in while standing, feet planted
LIFT = 30  # mm
# mm to lean away from a foot before lifting it: along the robot, and sideways. Less far back for a front
# foot, because the robot has fallen over backwards.
LEAN_AWAY = {"front": (25, 45), "rear": (40, 40)}


def _lift_foot(leg: str) -> list[Body]:
    """Lean until the other three feet carry the weight, then lift this one and put it back."""
    stand = BODIES["stand"]
    along, sideways = LEAN_AWAY[leg.split()[0]]
    away_back = along if leg.startswith("front") else -along
    away_side = -sideways if leg.endswith("left") else sideways
    # the middle of the feet is FOOT_X ahead of the middle of the body
    leaning = Body(stand.height, back=away_back - FOOT_X, side=away_side)
    return [leaning, replace(leaning, lift=LIFT, lifted=leg), leaning]


# Moves that start and end standing, and the places they go through
STANDING = {
    TOUR: [Body(190, back=-35), Body(190, back=30), Body(190), Body(190, side=35), Body(190, side=-35),
           Body(190), Body(140), Body(205)],
    **{f"lift {leg}": _lift_foot(leg) for leg in LEGS},
}
NEXT = {RESTING: "sit", "sit": "stand", "stand": RESTING}


class Glide:
    """The body moves from one place to another, straight there or curving towards a third."""

    def __init__(self, start: Body, end: Body, points: PointFile, towards: Body | None = None) -> None:
        self.start, self.end, self.points, self.towards = start, end, points, towards

    def body(self, fraction: float) -> Body:
        if self.towards is None:
            return self.start.towards(self.end, fraction)
        return self.start.towards(self.towards, fraction).towards(self.towards.towards(self.end, fraction), fraction)

    def at(self, fraction: float) -> dict[str, float]:
        return self.body(fraction).positions(self.points)


    def least_seconds(self) -> float:
        """The quickest this can be without momentum using more than MOMENTUM of the balance.

        Starting or stopping acts as if the weight had moved by its height x acceleration / gravity.
        """
        spots = []
        for i in range(SAMPLES + 1):
            body = self.body(ease(i / SAMPLES))
            high = FOOT + body.height + math.sin(math.radians(body.pitch)) * HIPS / 2
            spots.append((*body.middle(), high))
        spots = [spots[1], *spots, spots[-2]]  # it's still before and after, which mirrors like this
        most = max(z * math.hypot(a[0] - 2 * x + b[0], a[1] - 2 * y + b[1])
                   for a, (x, y, z), b in zip(spots, spots[1:], spots[2:])) * SAMPLES**2
        return math.sqrt(most / (GRAVITY * MOMENTUM))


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
    """One move from a pose to another, or one of the STANDING moves, which come back to where they began."""

    def __init__(self, start: str, name: str, points: PointFile) -> None:
        self.start, self.name, self.points = start, name, points
        self.end = end = start if name in STANDING else name
        resting, crouch = targets(RESTING, points), CROUCH.positions(points)
        self.parts = []
        if start == RESTING:
            self.parts.append(Blend(resting, crouch))
        if (start, end) == ("sit", "stand"):
            self.parts += [Glide(BODIES["sit"], LEAN, points), Glide(LEAN, BODIES["stand"], points, RISE)]
        elif name in STANDING:
            stops = [BODIES[start], *STANDING[name], BODIES[start]]
            self.parts += [Glide(a, b, points) for a, b in pairwise(stops)]
        else:
            self.parts.append(Glide(BODIES.get(start, CROUCH), BODIES.get(end, CROUCH), points))
        if end == RESTING:
            self.parts.append(Blend(crouch, resting))
        self._samples = [[part.at(ease(i / SAMPLES)) for i in range(SAMPLES + 1)] for part in self.parts]
        # slow enough that the fastest joint, at its fastest, keeps to speed 1
        self._joint_seconds = [
            max(abs(b[k] - a[k]) for a, b in pairwise(samples) for k in a) * SAMPLES / US_PER_SECOND
            for samples in self._samples
        ]

        # and never so quick that momentum tips the robot over
        self._least_seconds = [part.least_seconds() if isinstance(part, Glide) else 0 for part in self.parts]

    def _lengths(self, factor: float) -> list[float]:
        return [max(joints / factor, least) for joints, least in zip(self._joint_seconds, self._least_seconds)]

    def seconds(self, factor: float = 1) -> float:
        """How long it takes, at this many times speed 1."""
        return sum(self._lengths(factor))

    def at(self, seconds: float, factor: float = 1) -> dict[str, float]:
        for part, length in zip(self.parts, self._lengths(factor)):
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
        return [f"{self.start} to {self.name}: {problem}" for problem in found]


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


class Snapshot:
    """The measured points as they are now. Far quicker to look up than the file they came from."""

    def __init__(self, points: PointFile) -> None:
        self._points = {(letter, name): points.get(letter, name)
                        for letter, joint in JOINTS.items() for name in (*joint.point_names, FORWARD_FOLDED)}

    def get(self, letter: str, name: str) -> Point:
        return self._points[letter, name]


def plan(servos: dict, points: PointFile) -> dict[tuple[str, str], Path]:
    """Every move there is, all checked. Raises NotNow if the robot can't do them safely."""
    unmeasured = [k for k, j in JOINTS.items()
                  if any(points.get(k, name).us is None or points.get(k, name).check for name in j.point_names)]
    unready = sorted({*unmeasured, *points.repaired()})
    if unready:
        raise NotNow(f"Calibrate these joints first: {', '.join(unready)}")
    points = Snapshot(points)
    try:
        paths = {(a, b): Path(a, b, points) for a, b in (*NEXT.items(), ("sit", RESTING), *(("stand", name) for name in STANDING))}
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
        """What it is doing, if it's moving: a pose, or one of the STANDING moves."""
        return self._path.name if self._path else None

    def next(self) -> None:
        """Start the next move. Raises NotNow if the last one hasn't finished."""
        self._start(NEXT[self.place])

    def perform(self, name: str) -> None:
        """Start one of the STANDING moves."""
        self._start(name)

    def _start(self, name: str) -> None:
        with self._lock:
            self._must_hold()
            self._must_be_settled()
            if self._lie_down:
                raise NotNow("Lying down")
            if self.at_stop:
                raise NotNow(f"Servo {', '.join(sorted(self.at_stop))} stopped short. Press q to lie down")
            if (self.place, name) not in self.paths:
                raise NotNow("It has to be standing for that")
            self._set_off(name)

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
            self._travelled += min(now - self._last_step, LONGEST_STEP)
            self._elapsed += now - self._last_step
        self._last_step = now
        sends = []
        for letter, us in self._path.at(self._travelled, self._factor).items():
            us = round(us * 4) / 4  # all the Maestro can do
            if us != self._commanded[letter]:
                self._set(letter, us)
                sends.append((letter, us))
        if self._travelled >= self._path.seconds(self._factor):
            self.took = self._elapsed, self._path.seconds(self._factor)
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
