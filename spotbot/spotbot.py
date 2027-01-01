"""Start the app: read the settings, connect to the hardware and show the main screen."""
import argparse
import asyncio
import atexit
import importlib
import signal
import sys

from textual import events
from textual.app import App
from textual.binding import Binding

from . import file_utils
from .bank import ServoBank
from .points import PointFile
from .screens.calibrate import CalibrateScreen
from .screens.main import MainScreen
from .simulation import SimulatedRelay, SimulatedServoController
from .watchdog import release_command, start_watchdog


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="spotbot")
    parser.add_argument("--config", default="config.yml", help="main config file")
    parser.add_argument("--servoconfig", help="use this servo config file instead")
    parser.add_argument("--poseconfig", help="use this pose config file instead")
    parser.add_argument(
        "-t", "--testservo", action="store_true",
        help="simulate the servo controller and relay; no serial port or GPIO is used",
    )
    parser.add_argument("--calibrate", action="store_true", help="open the calibration screen")
    return parser.parse_args(argv)


class Spotbot(App):
    CSS_PATH = "spotbot.css"
    TITLE = "spotbot"
    ENABLE_COMMAND_PALETTE = False
    # first in line for the key, so it works whatever pop-up is open
    BINDINGS = [Binding("space", "cut_power", show=False, priority=True)]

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
        self.open_calibration = args.calibrate
        self._calibration: CalibrateScreen | None = None
        atexit.register(self.shut_down)

    def _make_relay(self, config: dict, simulate: bool):
        # Without a relay, servo power can't be switched, but the app still
        # needs an "on" before it moves anything
        if simulate or "relay_settings" not in config:
            return SimulatedRelay()
        # imported here as RPi.GPIO is only available on a Raspberry Pi
        from .GPIO import Relay

        settings = config["relay_settings"]
        # kept, because the watchdog acts as soon as our end of its pipe closes
        self._watchdog = start_watchdog(
            release_command(settings["gpio"], settings["active_high"])
        )
        return Relay(**settings)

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

    def on_mount(self) -> None:
        loop = asyncio.get_running_loop()
        for lost in (signal.SIGHUP, signal.SIGTERM):
            loop.add_signal_handler(lost, self._connection_lost)
        if self.open_calibration:
            self.calibrate()

    def calibrate(self) -> None:
        """Hand the servos over to the calibration screen, with their power off."""
        self.bank.power_off()
        self._calibration = CalibrateScreen(self.bank, self.servo_configfile)
        self.push_screen(self._calibration)

    @property
    def calibrating(self) -> bool:
        return self._calibration is not None and self._calibration in self.screen_stack

    async def on_event(self, event: events.Event) -> None:
        if isinstance(event, events.Key) and event.key != "space":
            if self.calibrating and self._calibration.key_seen():
                return
        await super().on_event(event)

    def _live_screens(self) -> list:
        return [screen for screen in self.screen_stack if getattr(screen, "live", False)]

    def check_action(self, action: str, parameters) -> bool | None:
        if action == "cut_power":
            return bool(self._live_screens())
        return super().check_action(action, parameters)

    def action_cut_power(self) -> None:
        for screen in self._live_screens():
            screen.cut_power()

    def _connection_lost(self) -> None:
        self.shut_down()
        self.exit(return_code=1)

    def shut_down(self) -> None:
        if self._calibration:
            self._calibration.cut_power("The app closed")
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
