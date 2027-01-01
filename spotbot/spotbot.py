"""Start the app: read the settings, connect to the hardware and show the main screen."""
import argparse
import atexit
import importlib
import sys

from textual.app import App

from . import file_utils
from .bank import ServoBank
from .points import PointFile
from .screens.main import MainScreen
from .simulation import SimulatedRelay, SimulatedServoController


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="spotbot")
    parser.add_argument("--config", default="config.yml", help="main config file")
    parser.add_argument("--servoconfig", help="use this servo config file instead")
    parser.add_argument("--poseconfig", help="use this pose config file instead")
    parser.add_argument(
        "-t", "--testservo", action="store_true",
        help="simulate the servo controller and relay; no serial port or GPIO is used",
    )
    return parser.parse_args(argv)


class Spotbot(App):
    CSS_PATH = "spotbot.css"
    TITLE = "spotbot"
    ENABLE_COMMAND_PALETTE = False

    def __init__(self, argv: list[str] | None = None) -> None:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        config = file_utils.ConfigFile(args.config).config
        self.points = PointFile(args.poseconfig or config["pose_config"])
        self.relay = self._make_relay(config, args.testservo)
        try:
            self.servo_ctl = self._connect(config, args.testservo)
            self.servo_configfile = file_utils.ServoConfiFile(
                args.servoconfig or config["servo_config"], self.servo_ctl
            )
        except BaseException:
            self.relay.close()
            raise
        self.servos = self.servo_configfile.servos
        self.bank = ServoBank(self.servos, self.servo_ctl, self.relay, self.points)
        super().__init__()
        if args.testservo:
            self.sub_title = "TEST MODE, nothing will move"
        atexit.register(self.shut_down)

    @staticmethod
    def _make_relay(config: dict, simulate: bool):
        # Without a relay, servo power can't be switched, but the app still
        # needs an "on" before it moves anything
        if simulate or "relay_settings" not in config:
            return SimulatedRelay()
        # imported here as RPi.GPIO is only available on a Raspberry Pi
        from .GPIO import Relay

        return Relay(**config["relay_settings"])

    @staticmethod
    def _connect(config: dict, simulate: bool):
        board = importlib.import_module(f".{config['servoboard']}", "spotbot.Servo")
        make = SimulatedServoController if simulate else board.ServoController
        try:
            controller = make(**config["serial_settings"])
            controller.get_position(0)
        except OSError as error:
            sys.exit(f"Maestro did not answer on {config['serial_settings']['tty']}: {error}")
        return controller

    def get_default_screen(self) -> MainScreen:
        return MainScreen(self)

    def shut_down(self) -> None:
        self.bank.power_off()
        self.relay.close()

    def run(self, *args, **kwargs):
        try:
            return super().run(*args, **kwargs)
        finally:
            self.shut_down()


def main() -> None:
    app = Spotbot()
    app.run()
    sys.exit(app.return_code)


if __name__ == "__main__":
    main()
