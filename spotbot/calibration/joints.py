"""The 12 joints, which way each one turns, and where its points should be."""
from dataclasses import dataclass

from ..points import POINT_NAMES, PointFile

US_PER_DEGREE = 7.16  # average of the servos measured in 2022

# The angle each measured point stands for. Folded is a stop, so 0 is only nominal.
ANGLES = {
    "folded": 0, "square": 90, "straight": 180,
    "level": 0, "down": 90,
    "vertical": 90, "out": 120,
}


@dataclass(frozen=True)
class Joint:
    letter: str
    channel: int
    leg: str
    kind: str  # knee, upper or shoulder
    sign: int  # +1 if a longer pulse increases the angle

    @property
    def point_names(self) -> tuple[str, ...]:
        return POINT_NAMES[self.letter]


# Directions were seen on the robot on 2026-12-31
JOINTS = {
    joint.letter: joint
    for joint in (
        Joint("A", 4, "front left", "knee", 1),
        Joint("B", 5, "front left", "upper", -1),
        Joint("C", 6, "front left", "shoulder", -1),
        Joint("D", 12, "rear left", "knee", 1),
        Joint("E", 13, "rear left", "upper", -1),
        Joint("F", 14, "rear left", "shoulder", 1),
        Joint("G", 0, "front right", "knee", -1),
        Joint("H", 1, "front right", "upper", 1),
        Joint("I", 2, "front right", "shoulder", 1),
        Joint("J", 8, "rear right", "knee", -1),
        Joint("K", 9, "rear right", "upper", 1),
        Joint("L", 10, "rear right", "shoulder", -1),
    )
}


def predict(joint: Joint, points: PointFile, name: str) -> float:
    """The measured position, or the best guess from the Resting position."""
    measured = points.get(joint.letter, name).us
    if measured is not None:
        return measured
    resting = joint.point_names[0]
    start = points.get(joint.letter, resting).us
    if start is None:
        raise ValueError(f"Servo {joint.letter} has no saved Resting position")
    return start + joint.sign * US_PER_DEGREE * (ANGLES[name] - ANGLES[resting])
