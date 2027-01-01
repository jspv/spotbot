"""How close the front and rear legs on one side are to each other.

Each leg is a chain of straight parts, all as thick as the foot. That thickness is an estimate, so keep
the legs at least MARGIN apart.
"""
import math
from itertools import pairwise, product

from .calibration.joints import JOINTS
from .geometry import HIPS, leg_points, to_degrees
from .points import PointFile

THICKNESS = 20.0  # mm either side of the middle of each part
MARGIN = 10.0  # mm

_LEGS = {(j.leg, j.kind): j.letter for j in JOINTS.values()}


def _to_part(spot, start, end) -> float:
    """Distance from a spot to the nearest place on a straight part."""
    dx, dz = end[0] - start[0], end[1] - start[1]
    length = dx * dx + dz * dz
    along = ((spot[0] - start[0]) * dx + (spot[1] - start[1]) * dz) / length if length else 0
    along = min(1, max(0, along))
    return math.hypot(spot[0] - start[0] - along * dx, spot[1] - start[1] - along * dz)


def _side(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _apart(a, b, c, d) -> float:
    """Distance between part a-b and part c-d, or 0 if they cross."""
    if _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0:
        return 0.0
    return min(_to_part(a, c, d), _to_part(b, c, d), _to_part(c, a, b), _to_part(d, a, b))


def leg_gap(front: tuple[float, float], rear: tuple[float, float]) -> float:
    """Millimetres between two legs, given (upper leg, knee) angles. Negative means they overlap."""
    ahead = [(x + HIPS, z) for x, z in leg_points(*front)]
    behind = leg_points(*rear)
    return min(_apart(*f, *r) for f, r in product(pairwise(ahead), pairwise(behind))) - 2 * THICKNESS


def smallest_gap(positions: dict[str, float], points: PointFile) -> float:
    """The gap between front and rear legs on the closer side, from servo positions in us."""
    def angles(leg):
        return tuple(to_degrees(_LEGS[leg, kind], positions[_LEGS[leg, kind]], points)
                     for kind in ("upper", "knee"))

    return min(leg_gap(angles(f"front {side}"), angles(f"rear {side}")) for side in ("left", "right"))
