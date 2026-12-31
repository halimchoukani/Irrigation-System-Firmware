"""
mqtt_manager.py - HiveMQ Cloud TLS MQTT client wrapper for MicroPython.

Features:
- TLS connection on port 8883 with SNI (`server_hostname`) for HiveMQ Cloud.
- Username/password authentication.
- Retained online/offline status via Last Will and Testament (LWT).
- Exponential backoff reconnection so outages do not halt local irrigation.
- Strict JSON parsing before forwarding messages to callbacks.
"""

import json

from utils.helpers import current_timestamp, elapsed_s, now_ms
from utils.logger import error, info, warning


class MQTTManager:
    """Manages HiveMQ Cloud MQTT publishing, subscribing, and reconnection."""

    def __init__(
        self,
        device_id,
        broker,
        port,
        username,
        password,
        client_id,
        topic_telemetry,
        topic_commands,
        topic_status,
        topic_command_result,
        topic_settings=None,
        keepalive=60,
        use_tls=True,
        retry_min_s=2,
        retry_max_s=60,
        on_command=None,
        on_settings=None,
    ):
        self.device_id = device_id
        self.broker = broker
        self.port = port
        self.username = username
        self.password = password
        self.client_id = client_id
        self.topic_telemetry = topic_telemetry
        self.topic_commands = topic_commands
        self.topic_status = topic_status
        self.topic_command_result = topic_command_result
        self.topic_settings = topic_settings
        self.keepalive = keepalive
        self.use_tls = use_tls
        self.retry_min_s = retry_min_s
        self.retry_max_s = retry_max_s
        self._on_command = on_command
        self._on_settings = on_settings

        self._client = None
        self._connected = False
        self._backoff_s = retry_min_s
        self._last_attempt_ms = None

    def is_connected(self):
        """Return True if the MQTT client believes it is connected."""
        return self._connected

    def _build_client(self):
        """Create a new MicroPython `umqtt.simple.MQTTClient` instance."""
        from umqtt.simple import MQTTClient  # type: ignore

        ssl_params = {"server_hostname": self.broker} if self.use_tls else {}
        client = MQTTClient(
            client_id=self.client_id,
            server=self.broker,
            port=self.port,
            user=self.username,
            password=self.password,
            keepalive=self.keepalive,
            ssl=self.use_tls,
            ssl_params=ssl_params,
        )

        # Retained LWT notifies the backend & Flutter if ESP32 drops unexpectedly.
        offline_payload = json.dumps(
            {
                "device_id": self.device_id,
                "online": False,
                "timestamp": 0,
            }
        )
        client.set_last_will(self.topic_status, offline_payload, retain=True, qos=1)
        client.set_callback(self._handle_raw_message)
        return client

    def connect(self):
        """Attempt to connect to HiveMQ Cloud, respecting exponential backoff."""
        if self._connected:
            return True

        if not self.broker or "YOUR_CLUSTER_ID" in self.broker:
            return False

        current_ms = now_ms()
        if (
            self._last_attempt_ms is not None
            and elapsed_s(self._last_attempt_ms, current_ms) < self._backoff_s
        ):
            return False

        self._last_attempt_ms = current_ms
        try:
            self._client = self._build_client()
            self._client.connect()
            self._connected = True
            self._backoff_s = self.retry_min_s

            self._client.subscribe(self.topic_commands, qos=1)
            if self.topic_settings:
                self._client.subscribe(self.topic_settings, qos=1)

            self.publish_status(online=True)
            info("MQTT", "Connected to HiveMQ Cloud ({})".format(self.broker))
            return True
        except Exception as exc:
            self._connected = False
            self._client = None
            warning(
                "MQTT",
                "Connect failed ({}). Retrying in {}s.".format(exc, self._backoff_s),
            )
            self._backoff_s = min(self.retry_max_s, self._backoff_s * 2)
            return False

    def disconnect(self):
        """Gracefully publish offline status and disconnect from broker."""
        if self._client is not None and self._connected:
            try:
                self.publish_status(online=False)
                self._client.disconnect()
            except Exception:
                pass
        self._connected = False
        self._client = None

    def _mark_disconnected(self, exc):
        warning("MQTT", "Connection lost: {}".format(exc))
        self._connected = False
        self._client = None

    def _handle_raw_message(self, topic_bytes, msg_bytes):
        """Parse incoming JSON MQTT messages and route them safely."""
        try:
            topic = topic_bytes.decode("utf-8")
            raw_text = msg_bytes.decode("utf-8")
            payload = json.loads(raw_text)
        except Exception as exc:
            warning("MQTT", "Invalid JSON message ignored: {}".format(exc))
            if self._connected:
                self.publish_command_result(
                    {
                        "device_id": self.device_id,
                        "command_id": None,
                        "success": False,
                        "message": "Invalid JSON payload",
                        "timestamp": current_timestamp(),
                    }
                )
            return

        if topic == self.topic_commands and self._on_command is not None:
            result = self._on_command(payload)
            if result is not None:
                self.publish_command_result(result)
        elif (
            self.topic_settings
            and topic == self.topic_settings
            and self._on_settings is not None
        ):
            self._on_settings(payload)

    def check_messages(self):
        """Non-blocking poll for incoming MQTT commands."""
        if not self._connected or self._client is None:
            return
        try:
            self._client.check_msg()
        except Exception as exc:
            self._mark_disconnected(exc)

    def _publish_json(self, topic, data, retain=False, qos=0):
        if not self._connected or self._client is None:
            return False
        try:
            payload = json.dumps(data)
            self._client.publish(topic, payload, retain=retain, qos=qos)
            return True
        except Exception as exc:
            error("MQTT", "Publish failed on {}: {}".format(topic, exc))
            self._mark_disconnected(exc)
            return False

    def publish_telemetry(self, telemetry):
        """Publish sensor telemetry (non-retained, QoS 0)."""
        return self._publish_json(self.topic_telemetry, telemetry, retain=False, qos=0)

    def publish_status(self, online):
        """Publish retained device online/offline status (QoS 1)."""
        payload = {
            "device_id": self.device_id,
            "online": bool(online),
            "timestamp": current_timestamp(),
        }
        return self._publish_json(self.topic_status, payload, retain=True, qos=1)

    def publish_command_result(self, result):
        """Publish command execution result (non-retained, QoS 1)."""
        return self._publish_json(self.topic_command_result, result, retain=False, qos=1)
