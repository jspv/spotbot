"""The one rule that links two joints: an upper leg can only swing far forward with its knee open.

With the shin folded flat against the upper leg, the foot hits the shoulder. Seen on the robot on
2027-01-01; from about 45 degrees open, it clears.
"""
from .calibration.joints import ANGLES, JOINTS, predict
from .points import FORWARD_FOLDED, PointFile

CLEAR = 45  # degrees from fully folded
CLOSE = 0.5  # us; the Maestro works in quarters

PARTNER = {
    a.letter: b.letter for a in JOINTS.values() for b in JOINTS.values()
    if a.leg == b.leg and {a.kind, b.kind} == {"knee", "upper"}
}


def knee_clear_us(knee: str, points: PointFile) -> float:
    """Where this knee is open just far enough for the foot to miss the shoulder."""
    folded, square = (predict(JOINTS[knee], points, name) for name in ("folded", "square"))
    return folded + (square - folded) * CLEAR / (ANGLES["square"] - ANGLES["folded"])


def too_far_forward(upper: str, us: float, points: PointFile) -> bool:
    """Is this upper leg past where it may go with its shin folded?"""
    limit, sign = points.get(upper, FORWARD_FOLDED).us, JOINTS[upper].sign
    return limit is not None and sign * (us - limit) > CLOSE


def limited(letter: str, wanted: float, here: float, partner: list[float | None],
            points: PointFile) -> float:
    """How far towards this position a joint may go, given where the other one is.

    `partner` is where the leg's other joint is, and where it has been told to go. It has to be out
    of the way in both. If it's off, it could be anywhere. Coming back is always allowed.
    """
    joint = JOINTS[letter]
    upper = letter if joint.kind == "upper" else PARTNER.get(letter)
    if upper is None or points.get(upper, FORWARD_FOLDED).us is None:
        return wanted
    sign = joint.sign
    if joint.kind == "upper":
        clear, opens = knee_clear_us(PARTNER[letter], points), JOINTS[PARTNER[letter]].sign
        if all(us and opens * (us - clear) >= -CLOSE for us in partner):
            return wanted
        end = points.get(upper, FORWARD_FOLDED).us
        return sign * min(sign * wanted, max(sign * end, sign * here))
    if all(us and not too_far_forward(upper, us, points) for us in partner):
        return wanted
    end = knee_clear_us(letter, points)
    return sign * max(sign * wanted, min(sign * end, sign * here))
