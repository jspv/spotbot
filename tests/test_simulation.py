"""Test mode (-t) must run the whole app without touching any hardware."""


async def test_app_starts_with_all_servos_off(app):
    async with app.run_test() as pilot:
        await pilot.pause()
        assert len(app.servos) == 12
        assert all(servo.position_us == 0 for servo in app.servos.values())
        assert not app.bank.powered


def test_simulated_servo_reports_the_position_it_was_sent(app):
    app.servos["A"].position_us = 1500
    assert app.servos["A"].position_us == 1500
    assert app.servos["B"].position_us == 0


def test_simulated_servo_obeys_configured_limits(app):
    app.servos["A"].position_us = 3000
    assert app.servos["A"].position_us == app.servos["A"].max_us


def test_simulated_servo_can_be_switched_off(app):
    app.servos["A"].position_us = 1500
    app.servos["A"].stop()
    assert app.servos["A"].position_us == 0


def test_simulator_tracks_multiple_target_command(app):
    app.servo_ctl.set_targets_us({4: 1500, 5: 1600})
    assert app.servos["A"].position_us == 1500
    assert app.servos["B"].position_us == 1600


def test_relay_starts_off_and_is_simulated(app):
    assert app.relay.is_active() is False
    app.relay.on()
    assert app.relay.is_active() is True
