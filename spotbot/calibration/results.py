"""Turn what was seen on the robot into saved positions, angles and limits."""
import math

from ..points import FORWARD_FOLDED, PointFile
from .joints import ANGLES, JOINTS, US_PER_DEGREE, Joint, predict
from .poses import Pose

ABSOLUTE_US = (500, 2000)

# How far a joint may go, in degrees
PAST_SAVED, PAST_PREDICTION, REPAIRED = 5, 15, 20

_SCALE_POINTS = {
    "knee": ("square", "straight"),
    "upper": ("level", "down"),
    "shoulder": ("vertical", "out"),
}
# As far as walking should need. A knee's low end is its measured fold.
_LIMIT_ANGLES = {"knee": (None, 170), "upper": (0, 135), "shoulder": (75, 120)}

_DIRECTIONS = {  # smaller angle, larger angle
    "knee": ("more folded", "more open"),
    "upper": ("closer to level", "further down"),
    "shoulder": ("further in", "further out"),
}


def _within_absolute(low: float, high: float) -> tuple[float, float]:
    return max(low, ABSOLUTE_US[0]), min(high, ABSOLUTE_US[1])


def allowed(joint: Joint, servo, points: PointFile, name: str, repaired: bool) -> tuple[float, float]:
    """How far this joint may be adjusted in a pose that puts it at this point.

    It may pass its saved position or limit by only a little, but may always come
    back from it, as long as it stays near the pose.
    """
    centre = predict(joint, points, name)
    far = REPAIRED * US_PER_DEGREE
    if repaired:
        return _within_absolute(centre - far, centre + far)
    if points.get(joint.letter, name).us is None:
        near = PAST_PREDICTION * US_PER_DEGREE
        return _within_absolute(centre - near, centre + near)
    near = PAST_SAVED * US_PER_DEGREE
    return _within_absolute(
        max(centre - far, min(centre, servo.min_us) - near),
        min(centre + far, max(centre, servo.max_us) + near),
    )


def snap(reported: dict[str, float], pose: Pose, points: PointFile, today: str) -> None:
    """Keep these positions. Joints that haven't changed keep their original date."""
    for letter, us in reported.items():
        name = pose.point_name(JOINTS[letter])
        saved = points.get(letter, name)
        if saved.us != us or saved.check:
            points.set(letter, name, us, today)


def apply_shift(joint: Joint, servo, points: PointFile, snapped: str, delta_us: float) -> None:
    """A refitted horn moves everything by the same amount: shift the rest to match."""
    for name in joint.point_names:
        saved = points.get(joint.letter, name)
        if name != snapped and saved.us is not None:
            points.set(joint.letter, name, saved.us + delta_us, saved.measured, check=True)
    folded = points.get(joint.letter, FORWARD_FOLDED)
    if folded.us is not None:
        points.set(joint.letter, FORWARD_FOLDED, folded.us + delta_us, folded.measured, check=True)
    low, high = _within_absolute(servo.min_us + delta_us, servo.max_us + delta_us)
    servo.min_us, servo.max_us = math.ceil(low), math.floor(high)
    for end in ("low", "high"):
        points.set_limit_checked(joint.letter, end, False)


def _scale(joint: Joint, points: PointFile):
    """The two points that set the degree scale, as (us, degrees), or None."""
    pair = [(points.get(joint.letter, name).us, ANGLES[name]) for name in _SCALE_POINTS[joint.kind]]
    if any(us is None for us, _ in pair) or pair[0][0] == pair[1][0]:
        return None
    return pair


def apply_scale(joint: Joint, servo, points: PointFile) -> None:
    """Give the servo its two measured angles, once both are known."""
    pair = _scale(joint, points)
    if pair:
        (servo.angle1_us, angle1), (servo.angle2_us, angle2) = pair
        servo.angle1_deg, servo.angle2_deg = float(angle1), float(angle2)


def folded_angle(joint: Joint, points: PointFile) -> float | None:
    """The real angle of a fully folded knee, which should be close to 0."""
    pair = _scale(joint, points)
    folded = points.get(joint.letter, "folded").us
    if not pair or folded is None:
        return None
    (us1, deg1), (us2, deg2) = pair
    return deg1 + (folded - us1) * (deg2 - deg1) / (us2 - us1)


def suggest_limits(joint: Joint, servo, points: PointFile) -> tuple[int, int]:
    """Travel limits in us, from the measured angles, rounded towards the safe side."""
    pair = _scale(joint, points)
    if not pair:
        raise ValueError(f"Servo {joint.letter} needs both of its angles measured first")
    (us1, deg1), (us2, deg2) = pair
    ends = []
    for degrees in _LIMIT_ANGLES[joint.kind]:
        if degrees is None:
            us = points.get(joint.letter, "folded").us
            if us is None:
                raise ValueError(f"Servo {joint.letter} has no folded position yet")
        else:
            us = us1 + (degrees - deg1) * (us2 - us1) / (deg2 - deg1)
        ends.append(round(us, 6))  # so 540.0000001 doesn't round up to 541
    low, high = _within_absolute(*sorted(ends))
    return math.ceil(low), math.floor(high)


def refit_advice(joint: Joint, us: float) -> str | None:
    """What to do when a joint can only line up outside the servo's safe range."""
    low, high = ABSOLUTE_US
    if low <= us <= high:
        return None
    larger_angle = (us > high) == (joint.sign > 0)
    return (
        f"Servo {joint.letter} would need {us:g} µs, outside {low}-{high}. Its horn is probably "
        f"out of place: refit it one tooth {_DIRECTIONS[joint.kind][larger_angle]}."
    )
