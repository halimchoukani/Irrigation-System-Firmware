"""
irrigation_controller.py - Non-blocking irrigation state machine.

Supports two operating modes:
    - AUTO: uses soil moisture hysteresis (start < start_threshold, stop >= stop_threshold)
            with cooldown protection between watering cycles.
    - MANUAL: accepts explicit pump ON / OFF requests from the user/app while
              still enforcing EVERY safety check via SafetyManager.

States:
    IDLE         - Ready, pump OFF.
    WATERING     - Pump actively running.
    NO_WATER     - Water tank empty; pump blocked.
    SAFETY_STOP  - Stopped by max duration, daily limit, or emergency latch.
    COOLDOWN     - Waiting after a watering cycle before allowing auto restart.
    SENSOR_ERROR - Persistent invalid sensor reading; pump blocked.
"""

from utils.helpers import elapsed_s, now_ms


MODE_AUTO = "AUTO"
MODE_MANUAL = "MANUAL"

STATE_IDLE = "IDLE"
STATE_WATERING = "WATERING"
STATE_NO_WATER = "NO_WATER"
STATE_SAFETY_STOP = "SAFETY_STOP"
STATE_COOLDOWN = "COOLDOWN"
STATE_SENSOR_ERROR = "SENSOR_ERROR"


class IrrigationController:
    """Makes irrigation decisions without depending on hardware GPIO directly."""

    def __init__(
        self,
        pump,
        safety_manager,
        start_threshold=30,
        stop_threshold=50,
        cooldown_s=60,
        time_fn=None,
    ):
        """
        Initialize the irrigation controller.

        Args:
            pump: Object implementing `start()`, `stop()`, `emergency_stop()`, `is_running()`.
            safety_manager: SafetyManager instance enforcing protection limits.
            start_threshold: Moisture % below which AUTO mode starts watering.
            stop_threshold: Moisture % at/above which AUTO mode stops watering.
            cooldown_s: Wait period in seconds after a watering cycle stops.
            time_fn: Optional monotonic millisecond clock function for unit tests.
        """
        if start_threshold >= stop_threshold:
            raise ValueError("start_threshold must be less than stop_threshold")

        self.pump = pump
        self.safety = safety_manager
        self.start_threshold = float(start_threshold)
        self.stop_threshold = float(stop_threshold)
        self.cooldown_s = float(cooldown_s)
        self._time_fn = time_fn if time_fn is not None else now_ms

        self.mode = MODE_AUTO
        self.state = STATE_IDLE
        self.last_reason = None
        self._cooldown_started_at_ms = None
        self._manual_pump_requested = False

        # Guarantee pump starts OFF on controller creation.
        self.pump.stop()

    def _now(self):
        return self._time_fn()

    def _enter_cooldown(self, reason):
        self._cooldown_started_at_ms = self._now()
        self.state = STATE_COOLDOWN
        self.last_reason = reason

    def _stop_pump_safe(self, new_state, reason):
        was_running = self.pump.is_running()
        self.pump.stop()
        if was_running:
            self.safety.on_pump_stopped()
        self._manual_pump_requested = False
        self.state = new_state
        self.last_reason = reason

    def _start_pump_safe(self):
        started = self.pump.start()
        if started:
            self.safety.on_pump_started()
            self.state = STATE_WATERING
            self.last_reason = None
            return True
        self.state = STATE_SAFETY_STOP
        self.last_reason = "PUMP_START_FAILED"
        return False

    def set_auto_mode(self):
        """
        Switch back to automatic irrigation mode.

        Returns:
            tuple (success: bool, message: str)
        """
        self.mode = MODE_AUTO
        self._manual_pump_requested = False
        return True, "Switched to AUTO mode"

    def request_manual_pump_on(self, soil_result, water_result):
        """
        Switch to MANUAL mode and request pump ON, subject to all safety checks.

        Returns:
            tuple (success: bool, message: str)
        """
        self.mode = MODE_MANUAL
        soil_valid = bool(soil_result.get("valid", False))
        water_valid = bool(water_result.get("valid", False))
        water_available = bool(water_result.get("water_available", False))

        self.safety.update_sensor_health(soil_valid, water_valid)
        allowed, reason = self.safety.check_can_start(
            water_available=water_available,
            water_valid=water_valid,
            soil_valid=soil_valid,
        )
        if not allowed:
            self._stop_pump_safe(
                STATE_NO_WATER if reason == "NO_WATER" else STATE_SAFETY_STOP,
                reason,
            )
            return False, "Pump blocked by safety check: {}".format(reason)

        if self.pump.is_running():
            self.state = STATE_WATERING
            self._manual_pump_requested = True
            return True, "Pump is already running"

        if self._start_pump_safe():
            self._manual_pump_requested = True
            return True, "Manual pump started"
        return False, "Pump hardware failed to start"

    def request_manual_pump_off(self):
        """
        Switch to MANUAL mode and turn the pump OFF immediately.

        Returns:
            tuple (success: bool, message: str)
        """
        self.mode = MODE_MANUAL
        was_running = self.pump.is_running()
        ok = self.pump.stop()
        if was_running:
            self.safety.on_pump_stopped()
        self._manual_pump_requested = False
        self.state = STATE_IDLE
        self.last_reason = "MANUAL_OFF"
        if ok:
            return True, "Manual pump stopped"
        return False, "Failed to confirm pump stopped"

    def update_thresholds(self, start_threshold=None, stop_threshold=None, max_pump_duration_s=None):
        """
        Validate and apply updated irrigation settings at runtime.

        Returns:
            tuple (success: bool, message: str)
        """
        new_start = self.start_threshold if start_threshold is None else float(start_threshold)
        new_stop = self.stop_threshold if stop_threshold is None else float(stop_threshold)
        new_max = self.safety.max_pump_duration_s if max_pump_duration_s is None else float(max_pump_duration_s)

        if not (0 <= new_start < new_stop <= 100):
            return False, "Thresholds must satisfy 0 <= start < stop <= 100"
        if not (1 <= new_max <= 300):
            return False, "max_pump_duration must be between 1 and 300 seconds"

        self.start_threshold = new_start
        self.stop_threshold = new_stop
        self.safety.max_pump_duration_s = new_max
        return True, "Settings updated"

    def update(self, soil_result, water_result):
        """
        Run one non-blocking control cycle using the latest sensor readings.

        Returns:
            str or None: Optional event name when a notable transition occurred
                         (e.g., "PUMP_STARTED", "PUMP_STOPPED", "NO_WATER_STOP").
        """
        prev_running = self.pump.is_running()
        soil_valid = bool(soil_result.get("valid", False))
        moisture = soil_result.get("moisture")
        water_valid = bool(water_result.get("valid", False))
        water_available = bool(water_result.get("water_available", False))

        self.safety.update_sensor_health(soil_valid, water_valid)

        # 1. Highest priority: tank empty or water sensor failure.
        if not water_valid:
            if prev_running:
                self._stop_pump_safe(STATE_SENSOR_ERROR, "WATER_SENSOR_ERROR")
                return "SAFETY_STOP_SENSOR_ERROR"
            self.state = STATE_SENSOR_ERROR
            self.last_reason = "WATER_SENSOR_ERROR"
            return None

        if not water_available:
            if prev_running:
                self._stop_pump_safe(STATE_NO_WATER, "NO_WATER")
                return "NO_WATER_STOP"
            self.state = STATE_NO_WATER
            self.last_reason = "NO_WATER"
            return None

        # 2. Persistent soil sensor error blocks pumping.
        if self.safety.has_critical_sensor_error():
            if prev_running:
                self._stop_pump_safe(STATE_SENSOR_ERROR, "SOIL_SENSOR_ERROR")
                return "SAFETY_STOP_SENSOR_ERROR"
            self.state = STATE_SENSOR_ERROR
            self.last_reason = "SOIL_SENSOR_ERROR"
            return None

        # 3. If pump is currently running, check continuous safety limits.
        if prev_running:
            allowed, reason = self.safety.check_can_continue(
                water_available=water_available,
                water_valid=water_valid,
                soil_valid=soil_valid,
            )
            if not allowed:
                self._stop_pump_safe(STATE_SAFETY_STOP, reason)
                if reason in ("MAX_PUMP_DURATION", "MAX_DAILY_WATERING"):
                    self._cooldown_started_at_ms = self._now()
                    self.state = STATE_COOLDOWN if reason == "MAX_PUMP_DURATION" else STATE_SAFETY_STOP
                return "SAFETY_STOP_" + str(reason)

            # In AUTO mode, stop once moisture reaches the upper hysteresis threshold.
            if self.mode == MODE_AUTO and soil_valid and moisture is not None:
                if moisture >= self.stop_threshold:
                    self.pump.stop()
                    self.safety.on_pump_stopped()
                    self._enter_cooldown("MOISTURE_REACHED")
                    return "PUMP_STOPPED"

            self.state = STATE_WATERING
            return None

        # 4. Pump is currently OFF. Handle MANUAL mode simply.
        if self.mode == MODE_MANUAL:
            if self.state in (STATE_NO_WATER, STATE_SENSOR_ERROR):
                self.state = STATE_IDLE
                self.last_reason = None
            return None

        # 5. AUTO mode cooldown check.
        if self.state == STATE_COOLDOWN and self._cooldown_started_at_ms is not None:
            if elapsed_s(self._cooldown_started_at_ms, self._now()) < self.cooldown_s:
                return None
            self._cooldown_started_at_ms = None
            self.state = STATE_IDLE
            self.last_reason = None

        # 6. Recover from NO_WATER or SENSOR_ERROR once conditions are healthy again.
        if self.state in (STATE_NO_WATER, STATE_SENSOR_ERROR):
            self.state = STATE_IDLE
            self.last_reason = None

        # 7. AUTO mode watering decision (hysteresis lower threshold).
        if soil_valid and moisture is not None and moisture < self.start_threshold:
            allowed, reason = self.safety.check_can_start(
                water_available=water_available,
                water_valid=water_valid,
                soil_valid=soil_valid,
            )
            if not allowed:
                self.state = STATE_SAFETY_STOP
                self.last_reason = reason
                return None

            if self._start_pump_safe():
                return "PUMP_STARTED"
            return "PUMP_START_FAILED"

        if self.state != STATE_SAFETY_STOP:
            self.state = STATE_IDLE
        return None
