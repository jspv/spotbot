"""Joint positions measured on the robot, kept in pose_config.yml.

Each joint has a few named points, shared by every pose that uses them.
"""
from __future__ import annotations

import copy
import sys
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from schema import Optional, Or, Schema, SchemaError

from .files import save_yaml

# The first point of each joint is its Resting position
_KINDS = {
    "ADGJ": ("folded", "square", "straight"),  # knees
    "BEHK": ("level", "down"),  # upper legs
    "CFIL": ("vertical", "out"),  # shoulders
}
# Not part of a pose: as far forward as an upper leg may go while its shin is folded
FORWARD_FOLDED = "forward_folded"
POINT_NAMES = {letter: names for letters, names in _KINDS.items() for letter in letters}

_PULSE = Or(None, lambda us: isinstance(us, (int, float)) and 300 <= us <= 3000,
            error="us needs to be empty, or between 300 and 3000")
_POINT = {"us": _PULSE, "measured": Or(None, str), "check": bool}
_FILE = Schema({
    letter: {**{name: _POINT for name in names}, "limits_checked": {"low": bool, "high": bool},
             Optional("repaired"): bool,
             **({Optional(FORWARD_FOLDED): _POINT} if "level" in names else {})}
    for letter, names in POINT_NAMES.items()
})


@dataclass
class Point:
    us: float | None
    measured: str | None
    check: bool = False


class PointFile:
    def __init__(self, path) -> None:
        self.path = Path(path)
        try:
            self._data = YAML().load(self.path.read_text())
            plain = {k: {n: p if isinstance(p, bool) else dict(p) for n, p in v.items()} for k, v in self._data.items()}
            _FILE.validate(plain)
        except SchemaError as error:
            sys.exit(f"{self.path}: {error.code}")
        except (OSError, YAMLError, AttributeError, TypeError, ValueError) as error:
            sys.exit(f"{self.path}: {error}")

    def get(self, letter: str, name: str) -> Point:
        if name == FORWARD_FOLDED and name not in self._data[letter]:
            return Point(None, None)
        point = self._data[letter][name]
        us = point["us"]
        return Point(us if us is None else float(us), point["measured"], point["check"])

    def set(self, letter: str, name: str, us: float | None, measured: str | None,
            check: bool = False) -> None:
        self._data[letter].setdefault(name, {}).update(us=us, measured=measured, check=check)

    def limit_checked(self, letter: str, end: str) -> bool:
        """Has this travel limit been seen to be safe? Ends are the low and high angle."""
        return self._data[letter]["limits_checked"][end]

    def set_limit_checked(self, letter: str, end: str, checked: bool) -> None:
        self._data[letter]["limits_checked"][end] = checked

    def repaired(self) -> set[str]:
        """Joints that were repaired and haven't been fully calibrated since."""
        return {letter for letter, joint in self._data.items() if joint.get("repaired")}

    def set_repaired(self, letter: str, repaired: bool) -> None:
        if repaired:
            self._data[letter]["repaired"] = True
        else:
            self._data[letter].pop("repaired", None)

    def copy_data(self):
        """Everything as it is now, for restore_data if a save fails."""
        return copy.deepcopy(self._data)

    def restore_data(self, data) -> None:
        self._data = data

    def save(self) -> None:
        save_yaml(self.path, self._data)


def resting_us(points: PointFile, servo) -> float | None:
    return points.get(servo.lettermap, POINT_NAMES[servo.lettermap][0]).us
