"""
Unit tests for firmware/core/safety_manager.py.

Uses a controllable fake clock so time-based safety rules run instantly.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "firmware")))

from core.safety_manager import SECONDS_PER_DAY, SafetyManager


class FakeClock:
    def __init__(self):
        self.ms = 0

    def now_ms(self):
        return self.ms

    def advance_s(self, seconds):
        self.ms += int(seconds * 1000)


def test_blocks_start_when_no_water():
    clock = FakeClock()
    safety = SafetyManager(time_fn=clock.now_ms)
    allowed, reason = safety.check_can_start(water_available=False, water_valid=True, soil_valid=True)
    assert allowed is False
    assert reason == "NO_WATER"


def test_blocks_start_when_water_sensor_invalid():
    clock = FakeClock()
    safety = SafetyManager(time_fn=clock.now_ms)
    allowed, reason = safety.check_can_start(water_available=True, water_valid=False, soil_valid=True)
    assert allowed is False
    assert reason == "WATER_SENSOR_ERROR"


def test_max_continuous_pump_duration():
    clock = FakeClock()
    safety = SafetyManager(max_pump_duration_s=15, max_daily_watering_s=120, time_fn=clock.now_ms)
    safety.on_pump_started()

    clock.advance_s(14)
    allowed, _ = safety.check_can_continue(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is True

    clock.advance_s(1)
    allowed, reason = safety.check_can_continue(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is False
    assert reason == "MAX_PUMP_DURATION"


def test_max_daily_watering_limit_and_reset():
    clock = FakeClock()
    safety = SafetyManager(max_pump_duration_s=20, max_daily_watering_s=30, time_fn=clock.now_ms)

    safety.on_pump_started()
    clock.advance_s(18)
    safety.on_pump_stopped()

    safety.on_pump_started()
    clock.advance_s(12)
    allowed, reason = safety.check_can_continue(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is False
    assert reason == "MAX_DAILY_WATERING"

    safety.on_pump_stopped()
    allowed, reason = safety.check_can_start(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is False
    assert reason == "MAX_DAILY_WATERING"

    clock.advance_s(SECONDS_PER_DAY)
    allowed, reason = safety.check_can_start(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is True
    assert reason is None


def test_consecutive_sensor_errors_trigger_critical_fault():
    clock = FakeClock()
    safety = SafetyManager(max_sensor_errors=3, time_fn=clock.now_ms)
    safety.update_sensor_health(soil_valid=False, water_valid=True)
    safety.update_sensor_health(soil_valid=False, water_valid=True)
    assert safety.has_critical_sensor_error() is False

    safety.update_sensor_health(soil_valid=False, water_valid=True)
    assert safety.has_critical_sensor_error() is True

    allowed, reason = safety.check_can_start(water_available=True, water_valid=True, soil_valid=False)
    assert allowed is False
    assert reason == "SOIL_SENSOR_ERROR"


def test_emergency_latch_blocks_start_until_cleared():
    clock = FakeClock()
    safety = SafetyManager(time_fn=clock.now_ms)
    safety.latch_emergency("UNRECOVERABLE_ERROR")

    allowed, reason = safety.check_can_start(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is False
    assert reason == "UNRECOVERABLE_ERROR"

    safety.clear_emergency()
    allowed, _ = safety.check_can_start(water_available=True, water_valid=True, soil_valid=True)
    assert allowed is True
