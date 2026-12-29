"""
mqtt_client.py - Paho MQTT TLS subscriber for HiveMQ Cloud.

Subscribes to telemetry, device status, and command result topics and
delegates validated payloads to the Firebase service without crashing on
malformed messages or temporary disconnects.
"""

from __future__ import annotations

import logging
import ssl
from typing import Any

import paho.mqtt.client as mqtt

from config import BackendConfig
from firebase_service import FirebaseService
from telemetry_handler import TelemetryHandler


logger = logging.getLogger(__name__)


class IrrigationMQTTClient:
    """Bridges HiveMQ Cloud MQTT messages into Firebase Realtime Database."""

    def __init__(
        self,
        config: type[BackendConfig],
        firebase_service: FirebaseService,
        telemetry_handler: TelemetryHandler,
    ) -> None:
        self.config = config
        self.firebase = firebase_service
        self.handler = telemetry_handler

        # Support both paho-mqtt 2.x (CallbackAPIVersion) and 1.x cleanly.
        if hasattr(mqtt, "CallbackAPIVersion"):
            self.client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=config.MQTT_CLIENT_ID,
            )
        else:
            self.client = mqtt.Client(client_id=config.MQTT_CLIENT_ID)

        self.client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
        self.client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        self.client.reconnect_delay_set(min_delay=2, max_delay=60)

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        is_success = reason_code == 0 or str(reason_code) == "Success"
        if is_success:
            logger.info("Connected to HiveMQ Cloud (%s:%s)", self.config.MQTT_BROKER, self.config.MQTT_PORT)
            client.subscribe(self.config.TOPIC_TELEMETRY, qos=0)
            client.subscribe(self.config.TOPIC_STATUS, qos=1)
            client.subscribe(self.config.TOPIC_COMMAND_RESULT, qos=1)
            logger.info(
                "Subscribed to topics: %s, %s, %s",
                self.config.TOPIC_TELEMETRY,
                self.config.TOPIC_STATUS,
                self.config.TOPIC_COMMAND_RESULT,
            )
        else:
            logger.error("MQTT connection rejected (reason_code=%s)", reason_code)

    def _on_disconnect(self, client: mqtt.Client, userdata: Any, disconnect_flags: Any, reason_code: Any = None, properties: Any = None) -> None:
        logger.warning("Disconnected from MQTT broker (reason_code=%s). Auto-reconnecting...", reason_code)

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        topic = msg.topic
        payload, parse_err = self.handler.parse_json(msg.payload)
        if parse_err is not None or payload is None:
            logger.warning("Ignored malformed message on %s: %s", topic, parse_err)
            return

        try:
            if topic == self.config.TOPIC_TELEMETRY:
                self._process_telemetry(payload)
            elif topic == self.config.TOPIC_STATUS:
                self._process_status(payload)
            elif topic == self.config.TOPIC_COMMAND_RESULT:
                self._process_command_result(payload)
        except Exception as exc:
            logger.exception("Error processing message on %s: %s", topic, exc)

    def _process_telemetry(self, payload: dict[str, Any]) -> None:
        telemetry, err = self.handler.validate_telemetry(payload)
        if err is not None or telemetry is None:
            logger.warning("Invalid telemetry dropped: %s", err)
            return

        if self.handler.is_duplicate_telemetry(telemetry):
            logger.debug("Duplicate telemetry ignored for %s", telemetry["device_id"])
            return

        device_id = telemetry["device_id"]
        self.firebase.update_latest(device_id, telemetry)

        # Store notable events immediately.
        for event in self.handler.detect_events(telemetry):
            self.firebase.push_event(device_id, event)

        # Throttle periodic history writes to conserve database writes.
        if self.handler.should_write_history(device_id):
            self.firebase.push_history(device_id, telemetry)

    def _process_status(self, payload: dict[str, Any]) -> None:
        status, err = self.handler.validate_status(payload)
        if err is not None or status is None:
            logger.warning("Invalid status message dropped: %s", err)
            return

        self.firebase.update_status(
            device_id=status["device_id"],
            online=status["online"],
            timestamp=status["timestamp"],
        )

    def _process_command_result(self, payload: dict[str, Any]) -> None:
        device_id = payload.get("device_id", self.config.DEVICE_ID)
        if not isinstance(device_id, str) or not device_id.strip():
            logger.warning("Invalid device_id in command_result")
            return
        self.firebase.save_command_result(device_id.strip(), payload)

    def run_forever(self) -> None:
        """Connect to HiveMQ Cloud and block processing MQTT traffic."""
        logger.info("Connecting to HiveMQ Cloud at %s:%s...", self.config.MQTT_BROKER, self.config.MQTT_PORT)
        self.client.connect(
            self.config.MQTT_BROKER,
            self.config.MQTT_PORT,
            keepalive=self.config.MQTT_KEEPALIVE,
        )
        self.client.loop_forever()
