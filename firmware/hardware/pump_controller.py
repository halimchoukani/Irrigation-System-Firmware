"""
pump_controller.py - High-level controller for the water pump relay.

Wraps a RelayController to provide safe startup, explicit state confirmation,
and an emergency shutdown method.
"""

from utils.logger import error, info


class PumpController:
    """Controls the irrigation water pump through a relay."""

    def __init__(self, relay):
        """
        Initialize the pump controller.

        Args:
            relay: A RelayController instance driving the pump relay.
        """
        self._relay = relay
        self._relay.turn_off()
        info("PUMP", "Pump initialized safely in OFF state.")

    def start(self):
        """
        Start the water pump.

        Returns:
            bool: True if the relay confirms the pump is ON.
        """
        if self.is_running():
            return True
        try:
            self._relay.turn_on()
            running = self.is_running()
            if running:
                info("PUMP", "Pump STARTED.")
            return running
        except Exception as exc:
            error("PUMP", "Failed to start pump: {}".format(exc))
            self.emergency_stop()
            return False

    def stop(self):
        """
        Stop the water pump.

        Returns:
            bool: True if the relay confirms the pump is OFF.
        """
        was_running = self.is_running()
        try:
            self._relay.turn_off()
            if was_running:
                info("PUMP", "Pump STOPPED.")
            return not self.is_running()
        except Exception as exc:
            error("PUMP", "Error stopping pump: {}".format(exc))
            return False

    def emergency_stop(self):
        """Force the pump relay OFF immediately regardless of previous state."""
        try:
            self._relay.turn_off()
        except Exception as exc:
            error("PUMP", "Emergency stop exception: {}".format(exc))
        info("PUMP", "Pump EMERGENCY STOP executed.")

    def is_running(self):
        """Return True if the pump relay is currently ON."""
        return bool(self._relay.is_on())
