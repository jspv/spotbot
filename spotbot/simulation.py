"""Stand-ins for the robot's hardware, used by test mode (-t)."""
from .Servo.servo_maestro import ServoController


class SimulatedMaestroPort:
    """Serial port with an imaginary Maestro on the other end.

    Servos reach their target instantly; speed and acceleration are ignored.
    """

    def __init__(self) -> None:
        self.positions = [0] * 24  # quarter-microseconds, 0 is off
        self._reply = b""
        self.stored_min = {}  # channel: lowest position, like the limits saved in the Maestro
        self.silent = False  # never answers

    def _move(self, channel: int, target: int) -> None:
        lowest = self.stored_min.get(channel, 0)
        self.positions[channel] = max(target, lowest) if target else 0

    def write(self, data: bytes) -> None:
        commands = ServoController.SerialCommands
        command, args = data[2], data[3:]  # skip lead-in and device number
        if command == commands.SET_TARGET:
            self._move(args[0], args[1] | args[2] << 7)
        elif command == commands.SET_MULTIPLE_TARGETS:
            count, first_channel = args[0], args[1]
            for i in range(count):
                lsb, msb = args[2 + 2 * i], args[3 + 2 * i]
                self._move(first_channel + i, lsb | msb << 7)
        elif command == commands.GET_POSITION:
            self._reply += self.positions[args[0]].to_bytes(2, "little")
        elif command not in (commands.SET_SPEED, commands.SET_ACCELERATION):
            raise NotImplementedError(f"command 0x{command:02X} is not simulated")

    def read(self, size: int = 1) -> bytes:
        if self.silent:
            self._reply = b""
        data, self._reply = self._reply[:size], self._reply[size:]
        return data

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
