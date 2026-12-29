"""
firebase_service.py - Firebase Realtime Database persistence layer.

Uses server-side Firebase Admin SDK credentials ONLY.
Never expose these credentials in Flutter or ESP32 firmware.
"""

from __future__ import annotations

import logging
from typing import Any

import firebase_admin
from firebase_admin import credentials, db


logger = logging.getLogger(__name__)


class FirebaseService:
    """Reads and writes Smart Irrigation data in Firebase Realtime Database."""

    def __init__(self, credentials_path: str, database_url: str) -> None:
        """Initialize the Firebase Admin SDK if not already initialized."""
        if not firebase_admin._apps:
            cred = credentials.Certificate(credentials_path)
            firebase_admin.initialize_app(cred, {"databaseURL": database_url})
            logger.info("Firebase Admin SDK initialized.")

    def _device_ref(self, device_id: str) -> db.Reference:
        return db.reference(f"devices/{device_id}")

    def update_latest(self, device_id: str, telemetry: dict[str, Any]) -> None:
        """Update `devices/{device_id}/latest` with the newest sensor state."""
        latest_data = {
            "soil_moisture": telemetry.get("soil_moisture"),
            "soil_raw": telemetry.get("soil_raw"),
            "water_available": telemetry.get("water_available"),
            "pump_running": telemetry.get("pump_running"),
            "fan_running": telemetry.get("fan_running"),
            "irrigation_mode": telemetry.get("irrigation_mode"),
            "irrigation_status": telemetry.get("irrigation_status"),
            "timestamp": telemetry.get("timestamp"),
        }
        try:
            self._device_ref(device_id).child("latest").set(latest_data)
        except Exception as exc:
            logger.error("Failed to update latest state for %s: %s", device_id, exc)

    def push_history(self, device_id: str, telemetry: dict[str, Any]) -> None:
        """Append a historical soil moisture measurement under `history`."""
        entry = {
            "soil_moisture": telemetry.get("soil_moisture"),
            "water_available": telemetry.get("water_available"),
            "pump_running": telemetry.get("pump_running"),
            "timestamp": telemetry.get("timestamp"),
        }
        try:
            self._device_ref(device_id).child("history").push(entry)
        except Exception as exc:
            logger.error("Failed to push history for %s: %s", device_id, exc)

    def push_event(self, device_id: str, event_data: dict[str, Any]) -> None:
        """Record an irrigation or safety event immediately under `events`."""
        try:
            self._device_ref(device_id).child("events").push(event_data)
            logger.info("Logged event for %s: %s", device_id, event_data.get("event"))
        except Exception as exc:
            logger.error("Failed to push event for %s: %s", device_id, exc)

    def update_status(self, device_id: str, online: bool, timestamp: int) -> None:
        """Update device connection status under `devices/{device_id}/status`."""
        try:
            self._device_ref(device_id).child("status").set(
                {"online": bool(online), "timestamp": timestamp}
            )
            logger.info("Updated status for %s: online=%s", device_id, online)
        except Exception as exc:
            logger.error("Failed to update status for %s: %s", device_id, exc)

    def save_command_result(self, device_id: str, result: dict[str, Any]) -> None:
        """Store the latest command execution result for troubleshooting/UI feedback."""
        try:
            self._device_ref(device_id).child("last_command_result").set(result)
        except Exception as exc:
            logger.error("Failed to save command result for %s: %s", device_id, exc)
