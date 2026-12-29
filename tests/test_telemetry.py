"""
Unit tests for backend telemetry validation and firmware command handling.
"""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

from core.irrigation_controller import IrrigationController
from core.safety_manager import SafetyManager
from core.system_manager import SystemManager
from telemetry_handler import TelemetryHandler


class FakeSensor:
    def __init__(self, result):
        self.result = result

    def read(self):
        return self.result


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


class FakeFan:
    def __init__(self):
        self.running = False

    def turn_on(self):
        self.running = True
        return True

    def turn_off(self):
        self.running = False
        return True

    def is_running(self):
        return self.running


def _make_system(water_available=True):
    pump = FakePump()
    fan = FakeFan()
    safety = SafetyManager()
    ctrl = IrrigationController(pump, safety)
    return SystemManager(
        device_id="device01",
        soil_sensor=FakeSensor({"valid": True, "raw": 2900, "moisture": 25.0, "error": None}),
        water_sensor=FakeSensor({"valid": True, "water_available": water_available, "raw": 2000, "mode": "ANALOG", "error": None}),
        pump=pump,
        fan=fan,
        irrigation_controller=ctrl,
        lcd=None,
    )


def test_parse_invalid_json():
    handler = TelemetryHandler()
    data, err = handler.parse_json(b"{not-valid-json")
    assert data is None
    assert err is not None

    data, err = handler.parse_json(b"[1, 2, 3]")
    assert data is None
    assert err == "Expected JSON object"


def test_validate_valid_telemetry_payload():
    handler = TelemetryHandler()
    payload = {
        "device_id": "device01",
        "soil_moisture": 25,
        "soil_raw": 2900,
        "water_available": True,
        "pump_running": False,
        "fan_running": False,
        "irrigation_mode": "AUTO",
        "irrigation_status": "IDLE",
        "timestamp": 1700000000,
    }
    normalized, err = handler.validate_telemetry(payload)
    assert err is None
    assert normalized is not None
    assert normalized["soil_moisture"] == 25.0
    assert normalized["device_id"] == "device01"


def test_validate_rejects_invalid_telemetry():
    handler = TelemetryHandler()
    _, err = handler.validate_telemetry({"device_id": "device01"})
    assert err is not None

    bad_moisture = {
        "device_id": "device01",
        "soil_moisture": 150,
        "water_available": True,
        "pump_running": False,
        "fan_running": False,
        "irrigation_mode": "AUTO",
    }
    _, err = handler.validate_telemetry(bad_moisture)
    assert "range" in err


def test_event_detection_for_pump_and_tank():
    handler = TelemetryHandler()
    base = {
        "device_id": "device01",
        "soil_moisture": 25.0,
        "soil_raw": 2900,
        "water_available": True,
        "pump_running": False,
        "fan_running": False,
        "irrigation_mode": "AUTO",
        "irrigation_status": "IDLE",
        "timestamp": 1000,
    }
    assert handler.detect_events(base) == []

    started = dict(base, pump_running=True, irrigation_status="WATERING", timestamp=1010)
    events = handler.detect_events(started)
    assert events == [{"event": "PUMP_STARTED", "timestamp": 1010}]

    no_water = dict(started, pump_running=False, water_available=False, irrigation_status="NO_WATER", timestamp=1020)
    events = handler.detect_events(no_water)
    event_names = [e["event"] for e in events]
    assert "PUMP_STOPPED" in event_names
    assert "WATER_TANK_EMPTY" in event_names


def test_command_validation_and_execution():
    system = _make_system(water_available=True)

    # Invalid command action
    res = system.handle_command({"command_id": "c1", "action": "EXPLODE"})
    assert res["success"] is False

    # Missing command_id
    res = system.handle_command({"action": "PUMP_ON"})
    assert res["success"] is False

    # Valid PUMP_ON
    res = system.handle_command({"command_id": "c2", "action": "PUMP_ON"})
    assert res["success"] is True
    assert res["pump_running"] is True

    # Valid FAN_ON / FAN_OFF
    res = system.handle_command({"command_id": "c3", "action": "FAN_ON"})
    assert res["success"] is True
    assert res["fan_running"] is True

    res = system.handle_command({"command_id": "c4", "action": "FAN_OFF"})
    assert res["success"] is True
    assert res["fan_running"] is False

    # Valid PUMP_OFF and AUTO
    res = system.handle_command({"command_id": "c5", "action": "PUMP_OFF"})
    assert res["success"] is True
    assert res["pump_running"] is False

    res = system.handle_command({"command_id": "c6", "action": "AUTO"})
    assert res["success"] is True
    assert res["irrigation_mode"] == "AUTO"


def test_command_pump_on_blocked_when_tank_empty():
    system = _make_system(water_available=False)
    res = system.handle_command({"command_id": "c9", "action": "PUMP_ON"})
    assert res["success"] is False
    assert res["pump_running"] is False
