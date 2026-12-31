"""
relay_controller.py - Reusable GPIO relay driver with safe OFF initialization.

Supports both active-LOW and active-HIGH relay modules.
Always forces the relay OFF during initialization to prevent accidental pump
or fan activation on boot or reset.
"""


class RelayController:
    """Controls a single digital relay channel."""

    def __init__(self, pin, active_low=True, name="relay", gpio=None):
        """
        Initialize the relay and immediately force it to the OFF state.

        Args:
            pin: ESP32 GPIO output pin number.
            active_low: True if GPIO LOW (0) energizes the relay, False for active-HIGH.
            name: Human-readable label for logs/diagnostics.
            gpio: Optional injected pin object with a `value(v)` method for testing.
        """
        self.pin = pin
        self.active_low = bool(active_low)
        self.name = name
        self._is_on = False

        if gpio is not None:
            self._gpio = gpio
        else:
            from machine import Pin  # type: ignore

            # Set the initial output level to OFF before configuring as active driver.
            off_level = 1 if self.active_low else 0
            self._gpio = Pin(pin, Pin.OUT, value=off_level)

        # Explicitly force OFF as an extra guarantee.
        self.turn_off()

    def _level_for_state(self, on):
        """Return the GPIO logic level (0 or 1) corresponding to the desired state."""
        if self.active_low:
            return 0 if on else 1
        return 1 if on else 0

    def turn_on(self):
        """Energize the relay and record its state as ON."""
        self._gpio.value(self._level_for_state(True))
        self._is_on = True

    def turn_off(self):
        """De-energize the relay and record its state as OFF."""
        self._gpio.value(self._level_for_state(False))
        self._is_on = False

    def is_on(self):
        """Return True if the relay is currently energized."""
        return self._is_on
