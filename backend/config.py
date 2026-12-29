"""
config.py - Environment-based configuration for the Python backend service.

Loads settings from a local `.env` file (via python-dotenv) without ever
hardcoding real HiveMQ Cloud or Firebase Admin SDK credentials..
"""

import os

from dotenv import load_dotenv


load_dotenv()


class BackendConfig:
    """Typed configuration container for the backend MQTT-to-Firebase bridge."""

    DEVICE_ID: str = os.getenv("DEVICE_ID", "device01")

    # HiveMQ Cloud MQTT (TLS on port 8883)
    MQTT_BROKER: str = os.getenv("MQTT_BROKER", "")
    MQTT_PORT: int = int(os.getenv("MQTT_PORT", "8883"))
    MQTT_USERNAME: str = os.getenv("MQTT_USERNAME", "")
    MQTT_PASSWORD: str = os.getenv("MQTT_PASSWORD", "")
    MQTT_CLIENT_ID: str = os.getenv("MQTT_CLIENT_ID", f"backend-irrigation-{DEVICE_ID}")
    MQTT_KEEPALIVE: int = int(os.getenv("MQTT_KEEPALIVE", "60"))

    # MQTT Topics
    TOPIC_TELEMETRY: str = os.getenv("MQTT_TOPIC_TELEMETRY", f"irrigation/{DEVICE_ID}/telemetry")
    TOPIC_STATUS: str = os.getenv("MQTT_TOPIC_STATUS", f"irrigation/{DEVICE_ID}/status")
    TOPIC_COMMAND_RESULT: str = os.getenv(
        "MQTT_TOPIC_COMMAND_RESULT", f"irrigation/{DEVICE_ID}/command_result"
    )

    # Firebase Admin SDK
    FIREBASE_CREDENTIALS_PATH: str = os.getenv("FIREBASE_CREDENTIALS_PATH", "")
    FIREBASE_DATABASE_URL: str = os.getenv("FIREBASE_DATABASE_URL", "")

    # Write throttling to avoid excessive Firebase Realtime Database writes
    HISTORY_WRITE_INTERVAL_S: int = int(os.getenv("HISTORY_WRITE_INTERVAL_S", "30"))

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

    @classmethod
    def validate(cls) -> list[str]:
        """Return a list of missing required configuration variable names."""
        missing = []
        if not cls.MQTT_BROKER:
            missing.append("MQTT_BROKER")
        if not cls.MQTT_USERNAME:
            missing.append("MQTT_USERNAME")
        if not cls.MQTT_PASSWORD:
            missing.append("MQTT_PASSWORD")
        if not cls.FIREBASE_CREDENTIALS_PATH:
            missing.append("FIREBASE_CREDENTIALS_PATH")
        if not cls.FIREBASE_DATABASE_URL:
            missing.append("FIREBASE_DATABASE_URL")
        return missing
