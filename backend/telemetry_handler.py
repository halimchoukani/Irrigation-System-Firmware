"""
telemetry_handler.py - Validation, deduplication, and event detection.

Pure Python logic (no network or Firebase imports) so it can be unit-tested
directly with pytest.
"""

from __future__ import annotations

import json
import time
from typing import Any


REQUIRED_TELEMETRY_FIELDS = (
    "device_id",
    "water_available",
    "pump_running",
    "fan_running",
    "irrigation_mode",
)

VALID_MODES = {"AUTO", "MANUAL"}
VALID_STATUSES = {
    "IDLE",
    "WATERING",
    "NO_WATER",
    "SAFETY_STOP",
    "COOLDOWN",
    "SENSOR_ERROR",
}


class TelemetryHandler:
    """Validates incoming MQTT JSON payloads and detects notable state events."""

    def __init__(self, history_write_interval_s: int = 30) -> None:
        self.history_write_interval_s = max(1, int(history_write_interval_s))
        self._last_state_by_device: dict[str, dict[str, Any]] = {}
        self._last_history_write_by_device: dict[str, float] = {}
        self._last_timestamp_by_device: dict[str, int] = {}

    @staticmethod
    def parse_json(raw_payload: bytes | str) -> tuple[dict[str, Any] | None, str | None]:
        """Parse UTF-8 bytes or text into a JSON dictionary."""
        try:
            text = raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else raw_payload
            data = json.loads(text)
            if not isinstance(data, dict):
                return None, "Expected JSON object"
            return data, None
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            return None, f"Invalid JSON: {exc}"

    def validate_telemetry(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """
        Validate and normalize a telemetry payload from the ESP32.

        Returns:
            (normalized_dict, None) if valid, or (None, error_message) if invalid.
        """
        if not isinstance(payload, dict):
            return None, "Telemetry payload must be a dict"

        for field in REQUIRED_TELEMETRY_FIELDS:
            if field not in payload:
                return None, f"Missing required field: {field}"

        device_id = payload.get("device_id")
        if not isinstance(device_id, str) or not device_id.strip():
            return None, "Invalid device_id"

        soil_moisture = payload.get("soil_moisture")
        if soil_moisture is not None:
            if not isinstance(soil_moisture, (int, float)) or isinstance(soil_moisture, bool):
                return None, "soil_moisture must be a number or null"
            if not (0 <= soil_moisture <= 100):
                return None, "soil_moisture out of range (0-100)"
            soil_moisture = round(float(soil_moisture), 1)

        soil_raw = payload.get("soil_raw")
        if soil_raw is not None and (not isinstance(soil_raw, int) or isinstance(soil_raw, bool)):
            return None, "soil_raw must be an integer or null"

        for bool_field in ("water_available", "pump_running", "fan_running"):
            if not isinstance(payload.get(bool_field), bool):
                return None, f"{bool_field} must be a boolean"

        mode = str(payload.get("irrigation_mode", "")).upper()
        if mode not in VALID_MODES:
            return None, f"Invalid irrigation_mode: {mode}"

        status = str(payload.get("irrigation_status", "IDLE")).upper()
        if status not in VALID_STATUSES:
            return None, f"Invalid irrigation_status: {status}"

        raw_ts = payload.get("timestamp", 0)
        if not isinstance(raw_ts, int) or isinstance(raw_ts, bool) or raw_ts < 0:
            return None, "timestamp must be a non-negative integer"

        # Use server receipt time when the ESP32 RTC has not synced yet (timestamp == 0).
        effective_ts = raw_ts if raw_ts > 0 else int(time.time())

        normalized = {
            "device_id": device_id.strip(),
            "soil_moisture": soil_moisture,
            "soil_raw": soil_raw,
            "water_available": payload["water_available"],
            "pump_running": payload["pump_running"],
            "fan_running": payload["fan_running"],
            "irrigation_mode": mode,
            "irrigation_status": status,
            "timestamp": effective_ts,
        }
        return normalized, None

    def is_duplicate_telemetry(self, telemetry: dict[str, Any]) -> bool:
        """
        Return True if the exact same non-zero device timestamp was already processed.
        """
        device_id = telemetry["device_id"]
        ts = telemetry["timestamp"]
        # Only deduplicate if timestamps strictly move forward and match previous value.
        last_ts = self._last_timestamp_by_device.get(device_id)
        prev_state = self._last_state_by_device.get(device_id)
        if last_ts is not None and ts == last_ts and prev_state == telemetry:
            return True
        self._last_timestamp_by_device[device_id] = ts
        return False

    def detect_events(self, telemetry: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Compare new telemetry with the previous state to generate irrigation events.
        """
        device_id = telemetry["device_id"]
        ts = telemetry["timestamp"]
        prev = self._last_state_by_device.get(device_id)
        events: list[dict[str, Any]] = []

        if prev is not None:
            if not prev["pump_running"] and telemetry["pump_running"]:
                events.append({"event": "PUMP_STARTED", "timestamp": ts})
            elif prev["pump_running"] and not telemetry["pump_running"]:
                events.append({"event": "PUMP_STOPPED", "timestamp": ts})

            if prev["water_available"] and not telemetry["water_available"]:
                events.append({"event": "WATER_TANK_EMPTY", "timestamp": ts})
            elif not prev["water_available"] and telemetry["water_available"]:
                events.append({"event": "WATER_TANK_RESTORED", "timestamp": ts})

            if prev["irrigation_status"] != telemetry["irrigation_status"]:
                if telemetry["irrigation_status"] in ("SAFETY_STOP", "SENSOR_ERROR"):
                    events.append(
                        {"event": telemetry["irrigation_status"], "timestamp": ts}
                    )

        self._last_state_by_device[device_id] = dict(telemetry)
        return events

    def should_write_history(self, device_id: str, now_monotonic: float | None = None) -> bool:
        """
        Throttle historical measurement writes to avoid excessive Firebase writes.
        """
        now = time.monotonic() if now_monotonic is None else now_monotonic
        last = self._last_history_write_by_device.get(device_id)
        if last is None or (now - last) >= self.history_write_interval_s:
            self._last_history_write_by_device[device_id] = now
            return True
        return False

    @staticmethod
    def validate_status(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """Validate a device online/offline status message."""
        if not isinstance(payload, dict):
            return None, "Status payload must be a dict"

        device_id = payload.get("device_id")
        if not isinstance(device_id, str) or not device_id.strip():
            return None, "Missing or invalid device_id"

        online = payload.get("online")
        if not isinstance(online, bool):
            return None, "online must be a boolean"

        raw_ts = payload.get("timestamp", 0)
        ts = raw_ts if isinstance(raw_ts, int) and not isinstance(raw_ts, bool) and raw_ts > 0 else int(time.time())

        return {"device_id": device_id.strip(), "online": online, "timestamp": ts}, None
