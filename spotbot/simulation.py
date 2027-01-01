"""Stand-ins for the robot's hardware, used by test mode (-t)."""
from .Servo.servo_maestro import ServoController


class SimulatedMaestroPort:
    """Serial port with an imaginary Maestro on the other end.

    Servos reach their target instantly, unless it is given a clock. Then they keep to their
    speed, in steps of 20 ms like the real one. Acceleration is ignored.
    """

    PERIOD = 0.02  # seconds

    def __init__(self) -> None:
        self.clock = None  # a function that returns the time in seconds
        self._periods = None
        self._targets, self._speeds = [0] * 24, [0] * 24
        self.positions = [0] * 24  # quarter-microseconds, 0 is off
        self._reply = b""
        self.stored_min = {}  # channel: lowest position, like the limits saved in the Maestro
        self.silent = False  # never answers

    def _move(self, channel: int, target: int) -> None:
        lowest = self.stored_min.get(channel, 0)
        self._targets[channel] = target = max(target, lowest) if target else 0
        if not (self.clock and target and self.positions[channel]):
            self.positions[channel] = target  # the first move from off is never slowed down

    def _keep_moving(self) -> None:
        if not self.clock:
            return
        periods = int(self.clock() / self.PERIOD)
        elapsed = periods - (periods if self._periods is None else self._periods)
        self._periods = periods
        for channel, (now, target) in enumerate(zip(self.positions, self._targets)):
            if now and target:
                # speed is in quarter-us per 10 ms, and 0 means as fast as it can
                most = self._speeds[channel] * 2 * elapsed if self._speeds[channel] else 10000 * elapsed
                self.positions[channel] = now + max(-most, min(most, target - now))

    def write(self, data: bytes) -> None:
        commands = ServoController.SerialCommands
        command, args = data[2], data[3:]  # skip lead-in and device number
        self._keep_moving()
        if command == commands.SET_TARGET:
            self._move(args[0], args[1] | args[2] << 7)
        elif command == commands.SET_MULTIPLE_TARGETS:
            count, first_channel = args[0], args[1]
            for i in range(count):
                lsb, msb = args[2 + 2 * i], args[3 + 2 * i]
                self._move(first_channel + i, lsb | msb << 7)
        elif command == commands.GET_POSITION:
            self._reply += self.positions[args[0]].to_bytes(2, "little")
        elif command == commands.SET_SPEED:
            self._speeds[args[0]] = args[1] | args[2] << 7
        elif command != commands.SET_ACCELERATION:
            raise NotImplementedError(f"command 0x{command:02X} is not simulated")

    def read(self, size: int = 1) -> bytes:
        if self.silent:
            self._reply = b""
        data, self._reply = self._reply[:size], self._reply[size:]
        return data

    def reset_input_buffer(self) -> None:
        self._reply = b""

    def flush(self) -> None:
        pass

    def close(self) -> None:
        pass


class SimulatedServoController(ServoController):
    """The real driver, talking to an imaginary Maestro."""

    def _open_port(self, **settings) -> SimulatedMaestroPort:
        return SimulatedMaestroPort()


class SimulatedRelay:
    """Servo power relay that switches nothing, and remembers what it was told."""

    def __init__(self) -> None:
        self.active = False
        self.log = []

    def on(self) -> None:
        self.active = True
        self.log.append(True)

    def off(self) -> None:
        self.active = False
        self.log.append(False)

    def is_active(self) -> bool:
        return self.active

    def close(self) -> None:
        self.off()
