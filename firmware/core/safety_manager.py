"""
safety_manager.py - Independent safety rules for irrigation pump operation.

All safety decisions run locally on the ESP32 and NEVER depend on MQTT,
Wi-Fi, or Firebase. Even manual commands from Flutter must pass through
this manager before the pump is allowed to start or continue running.
"""

from utils.helpers import elapsed_s, now_ms


SECONDS_PER_DAY = 86400


class SafetyManager:
    """
    Enforces hard safety limits for the irrigation pump:
    - Water tank must have water (and sensor must be valid).
    - Soil moisture sensor must not be in a persistent error state.
    - Maximum continuous pump runtime per cycle.
    - Maximum cumulative pump runtime per 24-hour rolling window.
    - Emergency latch for unrecoverable faults.
    """

    def __init__(
        self,
        max_pump_duration_s=15,
        max_daily_watering_s=120,
        max_sensor_errors=3,
        time_fn=None,
    ):
        """
        Initialize the safety manager.

        Args:
            max_pump_duration_s: Maximum continuous pump run time in seconds.
            max_daily_watering_s: Maximum total pump runtime per 24h window.
            max_sensor_errors: Consecutive invalid sensor readings before lockout.
            time_fn: Optional monotonic millisecond clock function for testing.
        """
        self.max_pump_duration_s = float(max_pump_duration_s)
        self.max_daily_watering_s = float(max_daily_watering_s)
        self.max_sensor_errors = max(1, int(max_sensor_errors))
        self._time_fn = time_fn if time_fn is not None else now_ms

        self._pump_started_at_ms = None
        self._daily_window_start_ms = self._time_fn()
        self._daily_runtime_s = 0.0
        self._consecutive_soil_errors = 0
        self._consecutive_water_errors = 0
        self._emergency_latched = False
        self._emergency_reason = None

    def _now(self):
        return self._time_fn()

    def _roll_daily_window_if_needed(self):
        """Reset daily runtime counter after 24 hours have elapsed."""
        current = self._now()
        if elapsed_s(self._daily_window_start_ms, current) >= SECONDS_PER_DAY:
            self._daily_window_start_ms = current
            self._daily_runtime_s = 0.0

    def get_daily_runtime_s(self):
        """Return total recorded pump runtime in the current 24-hour window."""
        self._roll_daily_window_if_needed()
        active = 0.0
        if self._pump_started_at_ms is not None:
            active = max(0.0, elapsed_s(self._pump_started_at_ms, self._now()))
        return round(self._daily_runtime_s + active, 2)

    def get_current_run_s(self):
        """Return elapsed runtime of the active pump cycle in seconds, or 0."""
        if self._pump_started_at_ms is None:
            return 0.0
        return max(0.0, elapsed_s(self._pump_started_at_ms, self._now()))

    def on_pump_started(self):
        """Record the moment the pump actually started running."""
        if self._pump_started_at_ms is None:
            self._pump_started_at_ms = self._now()

    def on_pump_stopped(self):
        """Record pump stop and accumulate its elapsed runtime into the daily total."""
        self._roll_daily_window_if_needed()
        if self._pump_started_at_ms is not None:
            duration = max(0.0, elapsed_s(self._pump_started_at_ms, self._now()))
            self._daily_runtime_s += duration
            self._pump_started_at_ms = None

    def latch_emergency(self, reason):
        """Lock the pump OFF until explicitly cleared by a reset/reboot."""
        self._emergency_latched = True
        self._emergency_reason = str(reason)

    def clear_emergency(self):
        """Clear an emergency latch only when a human/recovery check allows it."""
        self._emergency_latched = False
        self._emergency_reason = None

    def is_emergency_latched(self):
        """Return True if an unrecoverable error latched the pump OFF."""
        return self._emergency_latched

    def update_sensor_health(self, soil_valid, water_valid):
        """Track consecutive invalid sensor reads for fault detection."""
        if soil_valid:
            self._consecutive_soil_errors = 0
        else:
            self._consecutive_soil_errors += 1

        if water_valid:
            self._consecutive_water_errors = 0
        else:
            self._consecutive_water_errors += 1

    def has_critical_sensor_error(self):
        """Return True if either sensor exceeded the consecutive error limit."""
        return (
            self._consecutive_soil_errors >= self.max_sensor_errors
            or self._consecutive_water_errors >= self.max_sensor_errors
        )

    def check_can_start(self, water_available, water_valid=True, soil_valid=True):
        """
        Verify whether it is safe to START the pump.

        Returns:
            tuple (allowed: bool, reason: str or None)
        """
        self._roll_daily_window_if_needed()

        if self._emergency_latched:
            return False, self._emergency_reason or "EMERGENCY_STOP"
        if not water_valid:
            return False, "WATER_SENSOR_ERROR"
        if not water_available:
            return False, "NO_WATER"
        if not soil_valid and self._consecutive_soil_errors >= self.max_sensor_errors:
            return False, "SOIL_SENSOR_ERROR"
        if self._daily_runtime_s >= self.max_daily_watering_s:
            return False, "MAX_DAILY_WATERING"

        return True, None

    def check_can_continue(self, water_available, water_valid=True, soil_valid=True):
        """
        Verify whether an ALREADY RUNNING pump may safely keep running.

        Returns:
            tuple (allowed: bool, reason: str or None)
        """
        self._roll_daily_window_if_needed()

        if self._emergency_latched:
            return False, self._emergency_reason or "EMERGENCY_STOP"
        if not water_valid:
            return False, "WATER_SENSOR_ERROR"
        if not water_available:
            return False, "NO_WATER"
        if self.has_critical_sensor_error():
            return False, "SENSOR_ERROR"
        if not soil_valid and self._consecutive_soil_errors >= self.max_sensor_errors:
            return False, "SOIL_SENSOR_ERROR"
        if self.get_current_run_s() >= self.max_pump_duration_s:
            return False, "MAX_PUMP_DURATION"
        if self.get_daily_runtime_s() >= self.max_daily_watering_s:
            return False, "MAX_DAILY_WATERING"

        return True, None
