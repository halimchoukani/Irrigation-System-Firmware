"""
Unit tests for firmware/core/irrigation_controller.py.

Covers automatic hysteresis, empty tank protection, max pump duration,
cooldown period, manual mode, and safety enforcement during manual control.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "firmware")))

from core.irrigation_controller import (
    MODE_AUTO,
    MODE_MANUAL,
    STATE_COOLDOWN,
    STATE_IDLE,
    STATE_NO_WATER,
    STATE_WATERING,
    IrrigationController,
)
from core.safety_manager import SafetyManager


class FakePump:
    def __init__(self):
        self.running = False

    def start(self):
        self.running = True
        return True

    def stop(self):
        self.running = False
        return True

    def emergency_stop(self):
        self.running = False

    def is_running(self):
        return self.running


class FakeClock:
    def __init__(self):
        self.ms = 0

    def now_ms(self):
        return self.ms

    def advance_s(self, seconds):
        self.ms += int(seconds * 1000)


def _soil(moisture, valid=True):
    return {"valid": valid, "moisture": moisture, "raw": 2500 if valid else None, "error": None if valid else "ERR"}


def _water(available=True, valid=True):
    return {"valid": valid, "water_available": available, "raw": 2000 if available else 100, "mode": "ANALOG", "error": None}


def test_dry_soil_starts_and_wet_soil_stops_with_hysteresis():
    clock = FakeClock()
    pump = FakePump()
    safety = SafetyManager(max_pump_duration_s=15, time_fn=clock.now_ms)
    ctrl = IrrigationController(pump, safety, start_threshold=30, stop_threshold=50, cooldown_s=60, time_fn=clock.now_ms)

    # Dry soil (<30%) triggers watering.
    event = ctrl.update(_soil(25), _water(True))
    assert event == "PUMP_STARTED"
    assert pump.is_running() is True
    assert ctrl.state == STATE_WATERING

    # Between thresholds (40%) keeps watering due to hysteresis.
    event = ctrl.update(_soil(40), _water(True))
    assert event is None
    assert pump.is_running() is True

    # Wet soil (>=50%) stops watering and enters COOLDOWN.
    event = ctrl.update(_soil(50), _water(True))
    assert event == "PUMP_STOPPED"
    assert pump.is_running() is False
    assert ctrl.state == STATE_COOLDOWN


def test_empty_tank_stops_running_pump_immediately():
    clock = FakeClock()
    pump = FakePump()
    safety = SafetyManager(time_fn=clock.now_ms)
    ctrl = IrrigationController(pump, safety, time_fn=clock.now_ms)

    ctrl.update(_soil(20), _water(True))
    assert pump.is_running() is True

    event = ctrl.update(_soil(20), _water(False))
    assert event == "NO_WATER_STOP"
    assert pump.is_running() is False
    assert ctrl.state == STATE_NO_WATER


def test_max_pump_duration_stops_pump():
    clock = FakeClock()
    pump = FakePump()
    safety = SafetyManager(max_pump_duration_s=15, time_fn=clock.now_ms)
    ctrl = IrrigationController(pump, safety, cooldown_s=60, time_fn=clock.now_ms)

    ctrl.update(_soil(20), _water(True))
    assert pump.is_running() is True

    clock.advance_s(15)
    event = ctrl.update(_soil(25), _water(True))
    assert event == "SAFETY_STOP_MAX_PUMP_DURATION"
    assert pump.is_running() is False
    assert ctrl.state == STATE_COOLDOWN


def test_cooldown_prevents_immediate_restart():
    clock = FakeClock()
    pump = FakePump()
    safety = SafetyManager(time_fn=clock.now_ms)
    ctrl = IrrigationController(pump, safety, cooldown_s=60, time_fn=clock.now_ms)

    ctrl.update(_soil(20), _water(True))
    ctrl.update(_soil(55), _water(True))
    assert ctrl.state == STATE_COOLDOWN

    clock.advance_s(30)
    ctrl.update(_soil(20), _water(True))
    assert pump.is_running() is False
    assert ctrl.state == STATE_COOLDOWN

    clock.advance_s(31)
    event = ctrl.update(_soil(20), _water(True))
    assert event == "PUMP_STARTED"
    assert pump.is_running() is True


def test_manual_pump_on_off_and_auto_mode():
    clock = FakeClock()
    pump = FakePump()
    safety = SafetyManager(time_fn=clock.now_ms)
    ctrl = IrrigationController(pump, safety, time_fn=clock.now_ms)

    # Manual ON works when tank has water.
    ok, _ = ctrl.request_manual_pump_on(_soil(60), _water(True))
    assert ok is True
    assert ctrl.mode == MODE_MANUAL
    assert pump.is_running() is True

    # Manual OFF stops pump immediately.
    ok, _ = ctrl.request_manual_pump_off()
    assert ok is True
    assert pump.is_running() is False
    assert ctrl.state == STATE_IDLE

    # Manual ON must NEVER bypass empty tank protection.
    ok, msg = ctrl.request_manual_pump_on(_soil(20), _water(False))
    assert ok is False
    assert "NO_WATER" in msg
    assert pump.is_running() is False

    # Switching back to AUTO restores automatic control.
    ok, _ = ctrl.set_auto_mode()
    assert ok is True
    assert ctrl.mode == MODE_AUTO
