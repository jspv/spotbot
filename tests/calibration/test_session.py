"""The calibration session, run against the simulated Maestro with a pretend clock."""
import threading
import time

import pytest

from spotbot.bank import ServoBank
from spotbot.calibration.session import CalibrationSession, NotNow
from spotbot.Servo.servo_maestro import ServoController
from spotbot.simulation import SimulatedRelay

TODAY = "2027-01-02"
SET_TARGET = ServoController.SerialCommands.SET_TARGET
ORDER = list("CIFL" "BHEK" "AGDJ")


class Rig:
    def __init__(self, servo_file, points):
        self.now = 1000.0
        self.relay = SimulatedRelay()
        self.ctl = servo_file.servo_ctl
        self.port = self.ctl._port
        self.bank = ServoBank(servo_file.servos, self.ctl, self.relay, points)
        self.points, self.servo_file = points, servo_file
        self.letters = {s.channel: letter for letter, s in servo_file.servos.items()}
        self.sent = []  # (letter, us) for every target
        write = self.port.write

        def record(data):
            if data[2] == SET_TARGET and data[3] in self.letters:
                self.sent.append((self.letters[data[3]], (data[4] | data[5] << 7) / 4))
            write(data)

        self.port.write = record
        self.session = CalibrationSession(self.bank, servo_file, today=lambda: TODAY)

    def run(self, seconds):
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            self.session.tick(self.now)

    def until(self, phase, limit=60):
        for _ in range(round(limit / 0.05)):
            self.run(0.05)
            if self.session.phase == phase:
                return
        raise AssertionError(f"still {self.session.phase}, cut: {self.session.cut_reason}")

    def start(self):
        self.session.power_on(self.now)
        self.until("holding")
        self.run(2)

    def go(self, pose):
        self.session.go(pose)
        self.until("holding")
        self.run(2)

    def measure_everything(self):
        """Adjust every new joint by 10 degrees, onto its prediction, and snap."""
        for pose in ("shins_down", "tall", "wide"):
            self.go(pose)
            for letter in sorted(self.session.unset):
                sign = 1 if letter in "ADHKFI" else -1
                self.session.adjust(letter, sign * 71.6)
            self.run(2)
            self.session.snap()
        self.go("resting")

    def us(self, letter):
        return self.bank.servos[letter].position_us


@pytest.fixture
def rig(servo_file, points):
    return Rig(servo_file, points)


# Starting

def test_start_order_and_knee_offsets(rig):
    rig.start()
    moves = [(letter, us) for letter, us in rig.sent if us]
    first = {}
    for letter, us in moves:
        first.setdefault(letter, us)
    assert list(first) == ORDER
    assert first["A"] == pytest.approx(561.48, abs=0.13)
    assert first["G"] == pytest.approx(1894.52, abs=0.13)
    assert first["B"] == 1727.75
    assert rig.us("A") == 540 and rig.us("G") == 1916
    assert rig.session.pose == "resting" and rig.relay.is_active()


def test_servos_start_half_a_second_apart(rig):
    rig.session.power_on(rig.now)
    times = {}
    for _ in range(200):
        rig.run(0.05)
        for letter, us in rig.sent:
            if us:
                times.setdefault(letter, rig.now)
    gaps = [b - a for a, b in zip(list(times.values()), list(times.values())[1:])]
    assert len(times) == 12 and min(gaps) >= 0.45


def test_repaired_knee_starts_and_stays_20_degrees_open(rig):
    rig.session.mark_repaired("A")
    rig.start()
    assert rig.us("A") == pytest.approx(683.2, abs=0.13)
    assert rig.session.unset == {"A"}


def test_power_needs_every_resting_position(rig, points):
    points.set("A", "folded", None, None)
    with pytest.raises(NotNow, match="A"):
        rig.session.power_on(rig.now)
    assert not rig.relay.log


# Moving

def test_unmeasured_pose_stops_10_degrees_short(rig):
    rig.start()
    rig.go("shins_down")
    assert rig.us("A") == pytest.approx(1112.8, abs=0.13)
    assert rig.us("G") == pytest.approx(1343.2, abs=0.13)
    assert rig.session.unset == set("ADGJ")


def test_moves_are_smooth_and_follow_the_route(rig):
    rig.start()
    rig.measure_everything()
    rig.sent.clear()
    rig.session.go("tall")
    seen = []
    while rig.session.phase != "holding" or not seen:
        rig.run(0.05)
        if rig.session.pose not in seen:
            seen.append(rig.session.pose)
    assert seen[-2:] == ["shins_down", "tall"]
    a = [us for letter, us in rig.sent if letter == "A"]
    assert max(abs(y - x) for x, y in zip(a, a[1:])) <= 107.4 * 0.05 + 0.5


def test_no_second_move_while_moving(rig):
    rig.start()
    rig.session.go("shins_down")
    rig.run(0.5)
    with pytest.raises(NotNow):
        rig.session.go("wide")
    with pytest.raises(NotNow):
        rig.session.adjust("A", 5)


# Adjusting and snapping

def test_adjust_goes_past_a_limit_only_by_the_allowance(rig):
    rig.start()
    others = {s.channel: rig.ctl.get_min(s.channel) for k, s in rig.bank.servos.items() if k != "A"}
    for _ in range(3):
        message = rig.session.adjust("A", -20)
    rig.run(1)
    assert rig.us("A") == pytest.approx(504.2, abs=0.13)
    assert "repaired" in message
    assert {ch: rig.ctl.get_min(ch) for ch in others} == others


def test_refit_advice_when_the_servo_range_runs_out(rig):
    rig.session.mark_repaired("A")
    rig.start()
    for _ in range(12):
        message = rig.session.adjust("A", -20)
    assert "refit" in message


def test_snap_saves_what_the_maestro_reports(rig, points):
    rig.port.stored_min[12] = 544 * 4
    rig.start()
    rig.session.adjust("D", -9)
    rig.run(3)
    assert rig.session.at_stop == {"D"} and rig.session.reported["D"] == 544
    rig.session.snap()
    assert points.get("D", "folded").us == 544
    assert rig.session.changed == {}


def test_snap_writes_both_files(rig, points, servo_file):
    rig.start()
    rig.measure_everything()
    saved = type(points)(points.path)
    assert saved.get("A", "square").us == pytest.approx(1184.4, abs=0.13)
    assert saved.get("A", "square").measured == TODAY
    text = open(servo_file.configfile).read()
    assert "angle1_us: 1184.5" in text


def test_snap_is_refused_while_moving(rig):
    rig.start()
    rig.session.go("shins_down")
    rig.run(0.5)
    with pytest.raises(NotNow):
        rig.session.snap()


def test_snap_waits_for_the_last_adjustment_to_arrive(rig):
    rig.start()
    rig.session.adjust("B", -20)
    with pytest.raises(NotNow, match="moving"):
        rig.session.snap()
    rig.run(2)
    rig.session.snap()


def test_snap_is_refused_until_new_joints_are_set(rig, points):
    rig.start()
    rig.go("shins_down")
    with pytest.raises(NotNow, match="A, D, G, J"):
        rig.session.snap()
    assert points.get("A", "square").us is None


def test_failed_save_changes_nothing(rig, points, servo_file, monkeypatch):
    rig.start()
    rig.session.adjust("B", -5)
    rig.run(2)

    def fail():
        raise OSError("disk full")

    monkeypatch.setattr(servo_file, "save", fail)
    with pytest.raises(OSError):
        rig.session.snap()
    assert points.get("B", "level").us == 1727.75
    assert type(points)(points.path).get("B", "level").us == 1727.75
    assert rig.session.changed == {"B": 1722.75} and rig.session.phase == "holding"


def test_leaving_with_changes_is_refused_until_they_are_dropped(rig):
    rig.start()
    rig.session.adjust("B", -5)
    rig.run(2)
    with pytest.raises(NotNow, match="[Uu]nsaved"):
        rig.session.go("wide")
    rig.session.discard()
    rig.run(2)
    assert rig.us("B") == 1727.75 and rig.session.changed == {}
    rig.go("wide")


# Repairs

def test_repair_offers_a_shift_once(rig, points):
    rig.start()
    rig.measure_everything()
    rig.session.mark_repaired("B")
    rig.session.adjust("B", -100)
    rig.run(2)
    result = rig.session.snap()
    assert result.offers == {"B": -100}
    rig.session.accept_shift("B")
    assert points.get("B", "down").us == pytest.approx(983.35, abs=0.2) and points.get("B", "down").check
    assert "B" not in rig.session.repaired
    assert type(points)(points.path).get("B", "down").check
    assert rig.session.snap().offers == {}


def test_declined_shift_stops_short_of_the_old_positions(rig, points):
    rig.start()
    rig.measure_everything()
    rig.session.mark_repaired("B")
    rig.session.adjust("B", -100)
    rig.run(2)
    rig.session.snap()
    old = points.get("B", "down").us
    rig.session.decline_shift("B")
    rig.go("shins_down")
    rig.go("tall")
    assert rig.us("B") == pytest.approx(old + 71.6, abs=0.13) and rig.session.unset == {"B"}


def test_warns_if_folded_is_far_from_0_degrees(rig, points):
    rig.start()
    rig.measure_everything()
    points.set("A", "square", 1100, TODAY)
    warnings = rig.session.snap().warnings
    assert len(warnings) == 1 and "A" in warnings[0]


# Cutting power

def test_cut_does_not_wait_for_a_blocked_read(rig):
    rig.start()
    blocked, release = threading.Event(), threading.Event()
    read = rig.port.read

    def slow_read(size=1):
        blocked.set()
        release.wait(5)
        return read(size)

    rig.port.read = slow_read
    worker = threading.Thread(target=rig.session.tick, args=(rig.now + 0.05,))
    worker.start()
    assert blocked.wait(2)
    began = time.monotonic()
    rig.session.cut("Space pressed")
    assert time.monotonic() - began < 0.1
    assert not rig.relay.is_active() and rig.session.phase == "cut"
    release.set()
    worker.join()


def test_cut_while_switching_on_keeps_power_off(rig):
    """Space at the very moment of power on must win."""
    rig.session.power_on(rig.now)
    read = rig.port.read

    def read_then_cut(size=1):
        rig.session.cut("Space pressed")
        return read(size)

    rig.port.read = read_then_cut
    rig.run(1)
    assert True not in rig.relay.log and rig.session.phase == "cut"


def test_cut_during_a_move_sends_no_more_positions(rig):
    rig.start()
    rig.session.go("shins_down")
    rig.run(1)
    rig.session.cut("Space pressed")
    rig.sent.clear()
    rig.run(1)
    assert sorted(rig.sent) == [(letter, 0) for letter in sorted(ORDER)]
    assert rig.session.cut_reason == "Space pressed"


def test_cut_restores_the_normal_limits(rig):
    rig.start()
    rig.session.adjust("A", -20)
    rig.run(1)
    assert rig.ctl.get_min(4) == 520
    rig.session.cut("Space pressed")
    rig.run(0.1)
    assert rig.ctl.get_min(4) == 540


def test_after_a_cut_the_session_restarts_from_resting(rig):
    rig.start()
    rig.measure_everything()
    rig.go("tall")
    rig.session.cut("Space pressed")
    rig.run(0.1)
    rig.sent.clear()
    rig.start()
    assert rig.session.pose == "resting" and rig.session.cut_reason is None
    assert [us for letter, us in rig.sent if letter == "B" and us][0] == 1727.75


@pytest.mark.parametrize("fault, reason", [
    (lambda rig: rig.port.positions.__setitem__(16, 6000), "16"),
    (lambda rig: rig.port.positions.__setitem__(6, 0), "Servo C"),
    (lambda rig: rig.port.positions.__setitem__(slice(None), [0] * 24), "switched off"),
    (lambda rig: setattr(rig.port, "silent", True), "did not answer"),
], ids=["another channel wakes", "a servo drops out", "Maestro resets", "Maestro goes silent"])
@pytest.mark.parametrize("moving", [False, True])
def test_cuts_on_trouble(rig, fault, reason, moving):
    rig.start()
    if moving:
        rig.session.go("shins_down")
        rig.run(0.5)
    fault(rig)
    rig.run(1.5)
    assert rig.session.phase == "cut" and reason in rig.session.cut_reason
    assert not rig.relay.is_active()


def test_idle_warning_then_cut(rig):
    rig.start()
    rig.session.key_pressed(rig.now)
    rig.run(599)
    assert rig.session.idle_warning is None
    rig.run(2)
    assert rig.session.idle_warning in (29, 30)
    rig.session.key_pressed(rig.now)
    rig.run(1)
    assert rig.session.idle_warning is None and rig.session.phase == "holding"
    rig.run(631)
    assert rig.session.phase == "cut" and "10 minutes" in rig.session.cut_reason


def test_holding_with_keys_never_cuts(rig):
    rig.start()
    for _ in range(24):
        rig.now += 300
        rig.session.key_pressed(rig.now)
        rig.run(1)
    assert rig.session.phase == "holding"


# Limits

def test_limits_tighten_by_themselves_but_never_widen(rig):
    rig.start()
    servos = rig.bank.servos
    servos["C"].max_us = 1300  # tighter than 75 degrees inwards
    rig.measure_everything()
    assert servos["A"].max_us == 1757 and servos["A"].min_us == 540
    assert servos["I"].min_us == 1231  # was 896
    assert servos["C"].max_us == 1300
    limits = rig.session.limits_to_check()
    assert limits == list("BHEK" "CIFL")


def test_limit_check_needs_measured_angles(rig):
    rig.start()
    with pytest.raises(NotNow, match="measured"):
        rig.session.check_limit("B")


def test_front_upper_limit_check(rig, points):
    rig.start()
    rig.measure_everything()
    rig.sent.clear()
    rig.session.check_limit("B")
    rig.until("holding")
    rig.run(2)
    assert {letter for letter, _ in rig.sent} == {"B"}
    assert rig.us("B") == pytest.approx(1727.75 - 135 * 7.16, abs=1)
    rig.session.snap_limit()
    assert points.limit_checked("B", "high")
    assert rig.bank.servos["B"].min_us == rig.us("B") == 761  # from the quarter-us points
    rig.until("holding")
    assert rig.us("B") == 1727.75 and rig.session.limit is None


def test_rear_upper_limit_check_moves_the_fronts_down_first(rig):
    rig.start()
    rig.measure_everything()
    rig.session.check_limit("E")
    rig.until("checking")
    assert rig.us("B") == pytest.approx(1083.35, abs=0.5)
    assert rig.us("E") == pytest.approx(1736.75, abs=6)
    rig.until("holding")
    rig.run(2)
    rig.session.snap_limit()
    rig.until("holding")
    rig.run(1)
    assert rig.session.pose == "resting" and rig.us("B") == 1727.75


def test_halt_stops_a_limit_check_where_it_is(rig, points):
    rig.start()
    rig.measure_everything()
    rig.session.check_limit("B")
    rig.until("checking")
    rig.run(5)
    rig.session.halt()
    rig.run(0.2)
    stopped = rig.us("B")
    rig.run(3)
    assert rig.us("B") == stopped and 762 < stopped < 1700
    rig.session.adjust("B", 20)  # back off
    rig.run(2)
    rig.session.snap_limit()
    assert rig.bank.servos["B"].min_us >= stopped + 20


def test_shoulder_inward_limit_keeps_the_tighter_result(rig):
    rig.start()
    rig.measure_everything()
    rig.session.check_limit("C")
    rig.until("checking")
    rig.until("holding")
    rig.run(2)
    rig.session.snap_limit()  # from resting, all the way
    rig.until("checking")
    assert rig.session.pose == "tall"
    rig.run(1)
    rig.session.halt()
    rig.run(2)
    stopped = rig.us("C")
    rig.session.snap_limit()
    assert rig.bank.servos["C"].max_us == int(stopped) < 1366
    rig.until("holding")
    assert rig.us("C") == 1259


def test_cancelling_a_limit_check_puts_the_joint_back(rig, points):
    rig.start()
    rig.measure_everything()
    before = rig.bank.servos["B"].min_us
    rig.session.check_limit("B")
    rig.until("holding")
    rig.run(2)
    rig.session.cancel_limit()
    rig.until("holding")
    rig.run(1)
    assert rig.us("B") == 1727.75 and rig.bank.servos["B"].min_us == before
    assert not points.limit_checked("B", "high")


# Finishing

def test_finish_returns_by_the_route_then_cuts(rig):
    rig.start()
    rig.measure_everything()
    rig.go("tall")
    rig.session.finish()
    rig.until("cut")
    assert rig.session.cut_reason == "Finished" and rig.session.pose == "resting"
    last = {}
    for letter, us in rig.sent:
        if us:
            last[letter] = us
    assert last["A"] == 540 and last["B"] == 1727.75


def test_finish_before_starting_does_nothing(rig):
    rig.session.finish()
    rig.run(0.2)
    assert rig.session.phase == "off"
