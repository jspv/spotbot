"""Release the servo power relay if the app dies without doing it."""
import shutil
import subprocess
import sys

# Waits for the app's end of the pipe to close, which happens however the app ends
_WAIT_THEN_RUN = "trap '' HUP INT TERM; cat >/dev/null; exec \"$@\""


def start_watchdog(release: list[str]) -> subprocess.Popen:
    """Start a separate process that runs this command once the app is gone."""
    return subprocess.Popen(
        ["sh", "-c", _WAIT_THEN_RUN, "watchdog", *release],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def release_command(gpio: int, active_high: bool) -> list[str]:
    """Let go of the relay's pin, pulled towards the relay being off."""
    for tool in ("raspi-gpio", "pinctrl"):  # older and newer Raspberry Pi OS
        if shutil.which(tool):
            return [tool, "set", str(gpio), "ip", "pd" if active_high else "pu"]
    sys.exit("Needs raspi-gpio or pinctrl, to release the relay if the app dies")
