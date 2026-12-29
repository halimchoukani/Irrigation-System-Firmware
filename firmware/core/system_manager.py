"""
system_manager.py - Coordinates sensors, irrigation logic, fan, LCD, and commands.

Acts as the single orchestration layer between hardware drivers and the
communication layer, keeping `main.py` small and easy to read.
"""

from utils.helpers import current_timestamp
from utils.logger import error, info


class SystemManager:
    """Orchestrates one complete Smart Irrigation device."""

    def __init__(
        self,
        device_id,
        soil_sensor,
        water_sensor,
        pump,
        fan,
        irrigation_controller,
        lcd=None,
    ):
        self.device_id = device_id
        self.soil_sensor = soil_sensor
        self.water_sensor = water_sensor
        self.pump = pump
        self.fan = fan
        self.irrigation = irrigation_controller
        self.lcd = lcd

        # Safe initial cached readings before the first sensor poll.
        self.last_soil = {"valid": False, "raw": None, "moisture": None, "error": "NOT_READ"}
        self.last_water = {
            "valid": False,
            "water_available": False,
            "raw": None,
            "mode": None,
            "error": "NOT_READ",
        }
        self.last_event = None

    def step_sensors_and_control(self):
        """
        Read sensors and run one cycle of the irrigation state machine.

        Returns:
            str or None: Event name if a notable transition occurred.
        """
        try:
            self.last_soil = self.soil_sensor.read()
            self.last_water = self.water_sensor.read()
            event = self.irrigation.update(self.last_soil, self.last_water)
            if event:
                self.last_event = event
                info("SYSTEM", "Irrigation event: {}".format(event))
            return event
        except Exception as exc:
            error("SYSTEM", "Critical error in control step: {}".format(exc))
            self.irrigation.safety.latch_emergency("CONTROL_LOOP_EXCEPTION")
            self.pump.emergency_stop()
            self.irrigation.state = "SAFETY_STOP"
            return "EMERGENCY_STOP"

    def update_display(self):
        """Refresh the I2C LCD with current readings if attached."""
        if self.lcd is None or not self.lcd.is_available():
            return
        self.lcd.update_status(
            moisture=self.last_soil.get("moisture"),
            water_available=self.last_water.get("water_available", False),
            pump_running=self.pump.is_running(),
            mode=self.irrigation.mode,
        )

    def handle_command(self, payload):
        """
        Validate and execute an incoming MQTT command dictionary.

        Expected format:
            {"command_id": "unique-id", "action": "PUMP_ON|PUMP_OFF|AUTO|FAN_ON|FAN_OFF"}

        Returns:
            dict: Command result payload confirming the actual actuator state.
        """
        if not isinstance(payload, dict):
            return self._build_command_result(None, False, "Invalid JSON payload: expected object")

        command_id = payload.get("command_id")
        action = payload.get("action")

        if not command_id or not isinstance(command_id, str):
            return self._build_command_result(command_id, False, "Missing or invalid command_id")

        if not action or not isinstance(action, str):
            return self._build_command_result(command_id, False, "Missing or invalid action")

        action = action.upper().strip()

        if action == "PUMP_ON":
            # Read fresh sensor data before allowing a manual pump start.
            self.last_soil = self.soil_sensor.read()
            self.last_water = self.water_sensor.read()
            ok, msg = self.irrigation.request_manual_pump_on(self.last_soil, self.last_water)
            return self._build_command_result(command_id, ok, msg)

        if action == "PUMP_OFF":
            ok, msg = self.irrigation.request_manual_pump_off()
            return self._build_command_result(command_id, ok, msg)

        if action == "AUTO":
            ok, msg = self.irrigation.set_auto_mode()
            return self._build_command_result(command_id, ok, msg)

        if action == "FAN_ON":
            ok = self.fan.turn_on()
            msg = "Fan started" if ok else "Fan failed to start"
            return self._build_command_result(command_id, ok, msg)

        if action == "FAN_OFF":
            ok = self.fan.turn_off()
            msg = "Fan stopped" if ok else "Fan failed to stop"
            return self._build_command_result(command_id, ok, msg)

        return self._build_command_result(
            command_id, False, "Unsupported action: {}".format(action)
        )

    def handle_settings_update(self, payload):
        """
        Validate and apply a settings update message received via MQTT.

        Optional keys: moisture_threshold, moisture_stop, max_pump_duration.
        """
        if not isinstance(payload, dict):
            return False, "Invalid settings payload"
        try:
            return self.irrigation.update_thresholds(
                start_threshold=payload.get("moisture_threshold"),
                stop_threshold=payload.get("moisture_stop"),
                max_pump_duration_s=payload.get("max_pump_duration"),
            )
        except (ValueError, TypeError) as exc:
            return False, "Invalid settings value: {}".format(exc)

    def _build_command_result(self, command_id, success, message):
        """Build a command acknowledgement reporting the actual hardware state."""
        return {
            "device_id": self.device_id,
            "command_id": command_id,
            "success": bool(success),
            "message": str(message),
            "pump_running": self.pump.is_running(),
            "fan_running": self.fan.is_running(),
            "irrigation_mode": self.irrigation.mode,
            "irrigation_status": self.irrigation.state,
            "timestamp": current_timestamp(),
        }

    def build_telemetry(self):
        """Build the MQTT telemetry JSON dictionary matching docs/MQTT_PROTOCOL.md."""
        return {
            "device_id": self.device_id,
            "soil_moisture": self.last_soil.get("moisture"),
            "soil_raw": self.last_soil.get("raw"),
            "water_available": bool(self.last_water.get("water_available", False)),
            "pump_running": self.pump.is_running(),
            "fan_running": self.fan.is_running(),
            "irrigation_mode": self.irrigation.mode,
            "irrigation_status": self.irrigation.state,
            "timestamp": current_timestamp(),
        }

    def shutdown_safe(self):
        """Force pump OFF during unexpected shutdown or unrecoverable error."""
        self.pump.emergency_stop()
        self.irrigation.safety.on_pump_stopped()
