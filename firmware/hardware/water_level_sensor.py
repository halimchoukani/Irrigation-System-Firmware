"""
water_level_sensor.py - Configurable driver for the water tank level sensor.

Supports three hardware modes because the exact red sensor module has not
yet been verified physically:
    - "ANALOG": reads an ADC pin and compares against `min_raw`.
    - "DIGITAL": reads a digital comparator DO pin.
    - "FLOAT_SWITCH": reads a mechanical float switch input pin.

For safety, invalid readings always report `water_available = False` so the
pump is prevented from running dry.
"""


class WaterLevelSensor:
    """Checks whether water is available in the irrigation tank."""

    VALID_MODES = ("ANALOG", "DIGITAL", "FLOAT_SWITCH")

    def __init__(
        self,
        pin,
        mode="ANALOG",
        min_raw=500,
        samples=5,
        min_valid_raw=0,
        max_valid_raw=4095,
        active_high=True,
        pull="PULL_UP",
        reader=None,
    ):
        """
        Initialize the water-level sensor.

        Args:
            pin: ESP32 GPIO pin number.
            mode: "ANALOG", "DIGITAL", or "FLOAT_SWITCH".
            min_raw: Minimum raw ADC value indicating water is present (ANALOG mode).
            samples: Number of samples averaged in ANALOG mode.
            min_valid_raw: Lower bound for valid ADC readings (ANALOG mode).
            max_valid_raw: Upper bound for valid ADC readings (ANALOG mode).
            active_high: For DIGITAL/FLOAT_SWITCH, True if pin value 1 means water present.
            pull: Optional internal pull resistor ("PULL_UP", "PULL_DOWN", or None).
            reader: Optional mock/injected reader object (`read()` for analog, `value()` for digital).
        """
        mode_upper = str(mode).upper()
        if mode_upper not in self.VALID_MODES:
            raise ValueError("Unsupported water-level mode: {}".format(mode))

        self.pin = pin
        self.mode = mode_upper
        self.min_raw = min_raw
        self.samples = max(1, int(samples))
        self.min_valid_raw = min_valid_raw
        self.max_valid_raw = max_valid_raw
        self.active_high = bool(active_high)
        self.pull = pull

        if reader is not None:
            self._reader = reader
        else:
            from machine import ADC, Pin  # type: ignore

            if self.mode == "ANALOG":
                self._reader = ADC(Pin(pin))
                if hasattr(ADC, "ATTN_11DB"):
                    self._reader.atten(ADC.ATTN_11DB)
                if hasattr(ADC, "WIDTH_12BIT"):
                    self._reader.width(ADC.WIDTH_12BIT)
            else:
                pull_cfg = None
                if pull == "PULL_UP" and hasattr(Pin, "PULL_UP"):
                    pull_cfg = Pin.PULL_UP
                elif pull == "PULL_DOWN" and hasattr(Pin, "PULL_DOWN"):
                    pull_cfg = Pin.PULL_DOWN

                if pull_cfg is not None:
                    self._reader = Pin(pin, Pin.IN, pull_cfg)
                else:
                    self._reader = Pin(pin, Pin.IN)

    def read(self):
        """
        Read water availability and return a structured result dictionary.

        Returns:
            dict with keys:
                - valid (bool): True if reading succeeded and is plausible.
                - water_available (bool): Safe flag (False on invalid reads).
                - raw (int or None): Raw ADC value or digital pin value (0/1).
                - mode (str): Active sensor mode.
                - error (str or None): Error description if invalid.
        """
        try:
            if self.mode == "ANALOG":
                total = 0
                for _ in range(self.samples):
                    total += int(self._reader.read())
                raw = total // self.samples

                if raw < self.min_valid_raw or raw > self.max_valid_raw:
                    return {
                        "valid": False,
                        "water_available": False,
                        "raw": raw,
                        "mode": self.mode,
                        "error": "RAW_OUT_OF_RANGE",
                    }

                return {
                    "valid": True,
                    "water_available": raw >= self.min_raw,
                    "raw": raw,
                    "mode": self.mode,
                    "error": None,
                }

            # DIGITAL or FLOAT_SWITCH mode
            digital_val = int(self._reader.value())
            if digital_val not in (0, 1):
                return {
                    "valid": False,
                    "water_available": False,
                    "raw": digital_val,
                    "mode": self.mode,
                    "error": "INVALID_DIGITAL_VALUE",
                }

            available = (digital_val == 1) if self.active_high else (digital_val == 0)
            return {
                "valid": True,
                "water_available": available,
                "raw": digital_val,
                "mode": self.mode,
                "error": None,
            }
        except Exception:
            return {
                "valid": False,
                "water_available": False,
                "raw": None,
                "mode": self.mode,
                "error": "SENSOR_READ_EXCEPTION",
            }
