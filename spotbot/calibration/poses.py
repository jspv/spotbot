"""The poses used for calibration, and the only routes allowed between them.

Nothing here checks for legs hitting each other in general, so every move must
follow a route. Rear knees must never be square while the upper legs are down: the
rear feet would come within about 2 cm of the front legs.
"""
from collections import deque
from dataclasses import dataclass, field

from ..points import PointFile
from .joints import JOINTS, US_PER_DEGREE, Joint, predict

DEGREES_PER_SECOND = 15


@dataclass(frozen=True)
class Pose:
    key: str
    title: str
    instruction: str
    points: dict[str, str]  # kind of joint: point name
    front_points: dict[str, str] = field(default_factory=dict)  # where the front legs differ

    def point_name(self, joint: Joint) -> str:
        if joint.leg.startswith("front") and joint.kind in self.front_points:
            return self.front_points[joint.kind]
        return self.points[joint.kind]


_RESTING = {"knee": "folded", "upper": "level", "shoulder": "vertical"}

POSES = {
    pose.key: pose
    for pose in (
        Pose("resting", "RESTING",
             "Upper legs level. Knees folded, not pressing. Legs vertical from the front.",
             _RESTING),
        Pose("shins_down", "SHINS DOWN",
             "Upper legs level. Lower legs straight down: check with a plumb line.",
             {**_RESTING, "knee": "square"}),
        Pose("tall", "TALL",
             "Whole leg straight down: check with a plumb line, from the side and front.",
             {"knee": "straight", "upper": "down", "shoulder": "vertical"}),
        Pose("wide", "WIDE",
             "Knees folded, upper legs level. Legs 30 degrees out: check with a cut-out.",
             {**_RESTING, "shoulder": "out"}),
        # Only used to make room for checking how far the rear legs swing forward. The front shins
        # point forwards, away from the rear legs: folded, a foot could hit its own shoulder.
        Pose("fronts_down", "FRONT LEGS DOWN", "Front upper legs down, out of the way.",
             _RESTING, {"upper": "down", "knee": "square"}),
    )
}
MEASURED_POSES = ("resting", "shins_down", "tall", "wide")

_NEIGHBOURS = {
    "resting": ("shins_down", "wide", "fronts_down"),
    "shins_down": ("resting", "tall"),
    "tall": ("shins_down",),
    "wide": ("resting",),
    "fronts_down": ("resting",),
}


def route(start: str, end: str) -> list[str]:
    """The shortest way between two poses, through neighbours only."""
    paths = deque([[start]])
    while paths:
        path = paths.popleft()
        if path[-1] == end:
            return path
        paths.extend([*path, pose] for pose in _NEIGHBOURS[path[-1]] if pose not in path)
    raise ValueError(f"No route from {start} to {end}")


def targets(pose: str, points: PointFile) -> dict[str, float]:
    """Where every servo should be in this pose, measured or predicted."""
    return {
        letter: predict(joint, points, POSES[pose].point_name(joint))
        for letter, joint in JOINTS.items()
    }


def interpolate(a: dict[str, float], b: dict[str, float], fraction: float) -> dict[str, float]:
    """Part of the way from a to b, with every joint the same fraction through its move."""
    if fraction >= 1:
        return dict(b)
    return {letter: us + (b[letter] - us) * fraction for letter, us in a.items()}


def duration(a: dict[str, float], b: dict[str, float]) -> float:
    """Seconds for the joint with furthest to go."""
    return max(abs(b[k] - a[k]) for k in a) / (US_PER_DEGREE * DEGREES_PER_SECOND)
