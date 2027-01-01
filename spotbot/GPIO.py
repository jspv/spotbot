import RPi.GPIO as GPIO


class Relay:
    """The relay that switches servo power."""

    def __init__(self, gpio: int, active_high: bool) -> None:
        self.gpio = gpio
        self._on, self._off = (
            (GPIO.HIGH, GPIO.LOW) if active_high else (GPIO.LOW, GPIO.HIGH)
        )
        self.active = False
        self._open = True
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self.gpio, GPIO.OUT, initial=self._off)

    def on(self) -> None:
        GPIO.output(self.gpio, self._on)
        self.active = True

    def off(self) -> None:
        if self._open:
            GPIO.output(self.gpio, self._off)
        self.active = False

    def is_active(self) -> bool:
        return self.active

    def close(self) -> None:
        """Switch off and release the pin. Safe to call more than once."""
        if self._open:
            self.off()
            self._open = False
            GPIO.cleanup(self.gpio)
