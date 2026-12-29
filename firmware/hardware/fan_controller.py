"""
fan_controller.py - High-level controller for the independent airflow fan.

Operates completely independently of the irrigation pump. No automatic
temperature control is included because no temperature sensor is present.
"""

from utils.logger import error, info


class FanController:
    """Controls the small fan through its relay channel."""

    def __init__(self, relay):
        """
        Initialize the fan controller in the OFF state.

        Args:
            relay: A RelayController instance driving the fan relay.
        """
        self._relay = relay
        self._relay.turn_off()
        info("FAN", "Fan initialized safely in OFF state.")

    def turn_on(self):
        """
        Turn the fan ON.

        Returns:
            bool: True if the relay confirms the fan is ON.
        """
        try:
            self._relay.turn_on()
            if self.is_running():
                info("FAN", "Fan turned ON.")
                return True
            return False
        except Exception as exc:
            error("FAN", "Failed to turn fan ON: {}".format(exc))
            return False

    def turn_off(self):
        """
        Turn the fan OFF.

        Returns:
            bool: True if the relay confirms the fan is OFF.
        """
        try:
            self._relay.turn_off()
            info("FAN", "Fan turned OFF.")
            return not self.is_running()
        except Exception as exc:
            error("FAN", "Failed to turn fan OFF: {}".format(exc))
            return False

    def is_running(self):
        """Return True if the fan relay is currently ON."""
        return bool(self._relay.is_on())
