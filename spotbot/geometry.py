"""Where the parts of a leg are, from its joint angles, and back.

Millimetres, from the leg's own hip, in the body's frame: x is forwards and z is up. Angles are the
calibration's: upper leg 0 is level with the knee backwards and 90 straight down; knee 0 is folded and
180 straight. Both are measured along the casing. A shoulder is 90 with the leg vertical, and more with the
leg outwards: that turns the whole leg, hip included, about an axis along the body.

Dimensions are from the SpotMicroESP32 drawings.
"""
import math

from .calibration.joints import ANGLES, JOINTS, predict
from .points import PointFile

CASING, OFFSET = 107.0, 30.0  # hip to knee pivot, along the upper leg's casing and across it
SHIN = 118.5  # knee pivot to the middle of the foot
FOOT = 20.0  # radius of the foot
HIPS = 207.5  # front hip to rear hip
SHOULDERS = 78.0  # left shoulder axis to right shoulder axis
HIP_OUT, HIP_BELOW = 60.5, 10.0  # from a shoulder's axis to the middle of its hip, leg vertical

_UPPER = math.hypot(CASING, OFFSET)
_LEAN = math.degrees(math.atan2(OFFSET, CASING))  # the pivot line, compared with the casing

Spot = tuple[float, float]


def _along(start: Spot, length: float, degrees: float) -> Spot:
    angle = math.radians(degrees)
    return start[0] + length * math.cos(angle), start[1] + length * math.sin(angle)


def leg_points(upper: float, knee: float) -> tuple[Spot, Spot, Spot, Spot]:
    """The hip, the end of the casing, the knee pivot and the middle of the foot."""
    hip = (0.0, 0.0)
    pivot = _along(hip, _UPPER, 180 + upper + _LEAN)
    return hip, _along(hip, CASING, 180 + upper), pivot, _along(pivot, SHIN, upper - knee)


def leg_angles(x: float, z: float) -> tuple[float, float]:
    """Upper leg and knee angles that put the foot here, with the knee bent backwards."""
    reach = math.hypot(x, z)
    if not abs(SHIN - _UPPER) < reach < SHIN + _UPPER:
        raise ValueError(f"A foot can't reach {x:.0f}, {z:.0f} mm from its hip")
    bend = math.acos((_UPPER**2 + reach**2 - SHIN**2) / (2 * _UPPER * reach))
    line = math.degrees(math.atan2(z, x) - bend)
    pivot = _along((0.0, 0.0), _UPPER, line)
    shin = math.degrees(math.atan2(z - pivot[1], x - pivot[0]))
    upper = _wrap(line - 180 - _LEAN)
    return upper, _wrap(upper - shin)


def foot_spot(shoulder: float, upper: float, knee: float) -> tuple[float, float, float]:
    """The middle of the foot: forwards, outwards and up from the shoulder's axis."""
    x, z = leg_points(upper, knee)[3]
    turn, down = math.radians(shoulder - 90), HIP_BELOW - z
    return (x, HIP_OUT * math.cos(turn) + down * math.sin(turn),
            HIP_OUT * math.sin(turn) - down * math.cos(turn))


def joint_angles(x: float, out: float, up: float) -> tuple[float, float, float]:
    """Shoulder, upper leg and knee angles that put the foot here, from the shoulder's axis."""
    down = math.sqrt(max(0.0, out**2 + up**2 - HIP_OUT**2))
    turn = math.atan2(up, out) - math.atan2(-down, HIP_OUT)
    return (90 + math.degrees(turn), *leg_angles(x, HIP_BELOW - down))


def _wrap(degrees: float) -> float:
    """The same angle, between -90 and 270, which covers every position of a leg."""
    return (degrees + 90) % 360 - 90


def _scale(letter: str, points: PointFile) -> tuple[float, float, float]:
    names = {"knee": ("square", "straight"), "upper": ("level", "down"),
             "shoulder": ("vertical", "out")}[JOINTS[letter].kind]
    (a, b), (us_a, us_b) = (ANGLES[n] for n in names), (predict(JOINTS[letter], points, n) for n in names)
    return us_a, a, (us_b - us_a) / (b - a)


def to_us(letter: str, degrees: float, points: PointFile) -> float:
    us, angle, per_degree = _scale(letter, points)
    return us + (degrees - angle) * per_degree


def to_degrees(letter: str, us: float, points: PointFile) -> float:
    start, angle, per_degree = _scale(letter, points)
    return angle + (us - start) / per_degree
