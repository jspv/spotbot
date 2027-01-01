"""The rules for powering and moving the servos, in one place."""
from contextlib import suppress

from .points import PointFile, resting_us

SPEED = 4  # Maestro units: 100 us, or about 14 degrees, per second


def too_far_ahead(now: float, target: float, us: float) -> bool:
    """Would this step put the target over two steps ahead of the servo?

    Otherwise a held key would leave it moving long after the key is released.
    """
    ahead = abs(target + us - now)
    return ahead > 2 * abs(us) + 0.5 and ahead > abs(target - now)


class NotReady(Exception):
    """The servo can't be powered or started yet; the message says why."""


class ServoBank:
    def __init__(self, servos: dict, ctl, relay, points: PointFile) -> None:
        self.servos, self.ctl, self.relay, self.points = servos, ctl, relay, points

    @property
    def powered(self) -> bool:
        return self.relay.is_active()

    def power_on(self) -> None:
        self.prepare()
        self.relay.on()

    def prepare(self) -> None:
        """Make sure every servo is off, which must come before closing the relay.

        Otherwise the Maestro could still hold old targets, and the robot would jump to them.
        """
        try:
            for servo in self.servos.values():
                servo.stop()
            if any(servo.position_us for servo in self.servos.values()):
                raise NotReady("A servo didn't switch off, so power stays off")
        except OSError as error:
            raise NotReady(f"Maestro did not answer: {error}") from error

    def power_off(self) -> None:
        """Open the relay first, so this works even if the Maestro has gone."""
        self.relay.off()
        for servo in self.servos.values():
            with suppress(OSError):
                servo.stop()

    def start(self, letter: str) -> None:
        """Start a servo that is off, at its Resting position. The first move is at full speed."""
        servo = self.servos[letter]
        if not self.powered:
            raise NotReady("Servo power is off")
        if servo.position_us:
            return
        target = resting_us(self.points, servo)
        if target is None:
            raise NotReady(f"Servo {letter} has no saved Resting position")
        self.ctl.set_speed(servo.channel, SPEED)
        servo.position_us = target

    def stop(self, letter: str) -> None:
        self.servos[letter].stop()

    def nudge(self, letter: str, us: float) -> bool:
        """Move a running servo by this much. Returns False, without moving, if it is off."""
        servo = self.servos[letter]
        target, now = self.ctl.targets_us[servo.channel], servo.position_us
        if not target or not now:
            return False
        if not too_far_ahead(now, target, us):
            # from where it is going, not where it is, so quick presses add up
            servo.position_us = target + us
        return True
