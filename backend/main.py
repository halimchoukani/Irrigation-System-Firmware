"""
main.py - Entry point for the Smart Irrigation Python backend service.

Run from the `backend/` folder after creating `.env` from `.env.example`:
    python main.py test test
"""

import logging
import sys

from config import BackendConfig
from firebase_service import FirebaseService
from mqtt_client import IrrigationMQTTClient
from telemetry_handler import TelemetryHandler

def configure_logging(level_name: str) -> None:
    """Configure structured console logging for the backend service."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> int:
    """Validate configuration and start the MQTT-to-Firebase bridge."""
    configure_logging(BackendConfig.LOG_LEVEL)
    logger = logging.getLogger("backend.main")

    missing = BackendConfig.validate()
    if missing:
        logger.error("Missing required environment variables: %s", ", ".join(missing))
        logger.error("Copy backend/.env.example to backend/.env and fill in your credentials.")
        return 1

    try:
        firebase_service = FirebaseService(
            credentials_path=BackendConfig.FIREBASE_CREDENTIALS_PATH,
            database_url=BackendConfig.FIREBASE_DATABASE_URL,
        )
        telemetry_handler = TelemetryHandler(
            history_write_interval_s=BackendConfig.HISTORY_WRITE_INTERVAL_S
        )
        mqtt_bridge = IrrigationMQTTClient(
            config=BackendConfig,
            firebase_service=firebase_service,
            telemetry_handler=telemetry_handler,
        )
        mqtt_bridge.run_forever()
    except KeyboardInterrupt:
        logger.info("Backend stopped by user.")
    except Exception as exc:
        logger.exception("Fatal backend error: %s", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
