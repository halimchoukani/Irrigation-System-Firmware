"""
soil_sensor.py - Driver for the FC-28 analog soil moisture sensor.

Uses the analog output (AO) connected to an ESP32 ADC1 pin.
Supports dependency injection of a custom `adc` reader so unit tests can
run on a PC without physical ESP32 hardware.

IMPORTANT:
The returned percentage is a linear scaling between calibrated dry and wet
ADC readings. It is NOT scientifically calibrated volumetric water content.
"""

from utils.helpers import clamp


class SoilSensor:
    """Reads and converts FC-28 soil moisture sensor readings."""

    def __init__(
        self,
        pin,
        dry_value=3200,
        wet_value=1200,
        samples=10,
        min_valid_raw=50,
        max_valid_raw=4090,
        adc=None,
    ):
        """
        Initialize the soil moisture sensor.

        Args:
            pin: ESP32 ADC1 GPIO pin number (e.g., 34).
            dry_value: Calibrated raw ADC reading in dry soil.
            wet_value: Calibrated raw ADC reading in wet soil.
            samples: Number of consecutive readings to average.
            min_valid_raw: Lower bound for plausible raw readings.
            max_valid_raw: Upper bound for plausible raw readings.
            adc: Optional mock/injected ADC object with a `read()` method.
        """
        if dry_value == wet_value:
            raise ValueError("dry_value and wet_value must differ")

        self.pin = pin
        self.dry_value = dry_value
        self.wet_value = wet_value
        self.samples = max(1, int(samples))
        self.min_valid_raw = min_valid_raw
        self.max_valid_raw = max_valid_raw

        if adc is not None:
            self._adc = adc
        else:
            from machine import ADC, Pin  # type: ignore

            self._adc = ADC(Pin(pin))
            # ATTN_11DB allows reading roughly 0V - 3.3V across the 12-bit range (0-4095).
            if hasattr(ADC, "ATTN_11DB"):
                self._adc.atten(ADC.ATTN_11DB)
            if hasattr(ADC, "WIDTH_12BIT"):
                self._adc.width(ADC.WIDTH_12BIT)

    def read_raw(self):
        """
        Return the averaged raw ADC reading as an integer.

        Returns None if reading the ADC raises an exception.
        """
        try:
            total = 0
            for _ in range(self.samples):
                total += int(self._adc.read())
            return total // self.samples
        except Exception:
            return None

    def is_raw_valid(self, raw_value):
        """Return True if a raw ADC reading falls within the plausible range."""
        if raw_value is None:
            return False
        return self.min_valid_raw <= raw_value <= self.max_valid_raw

    def raw_to_percentage(self, raw_value):
        """
        Convert a raw ADC value into a clamped 0-100% moisture estimate.

        Formula:
            moisture = ((DRY_VALUE - raw_value) / (DRY_VALUE - WET_VALUE)) * 100
        """
        percent = ((self.dry_value - raw_value) / float(self.dry_value - self.wet_value)) * 100.0
        return round(clamp(percent, 0.0, 100.0), 1)

    def read(self):
        """
        Take an averaged reading and return a structured result dictionary.

        Returns:
            dict with keys:
                - valid (bool): True if reading is within valid bounds.
                - raw (int or None): Averaged raw ADC value.
                - moisture (float or None): Estimated moisture percentage (0-100).
                - error (str or None): Error description when valid is False.
        """
        raw = self.read_raw()
        if raw is None:
            return {
                "valid": False,
                "raw": None,
                "moisture": None,
                "error": "ADC_READ_EXCEPTION",
            }

        if not self.is_raw_valid(raw):
            return {
                "valid": False,
                "raw": raw,
                "moisture": None,
                "error": "RAW_OUT_OF_RANGE",
            }

        return {
            "valid": True,
            "raw": raw,
            "moisture": self.raw_to_percentage(raw),
            "error": None,
        }
