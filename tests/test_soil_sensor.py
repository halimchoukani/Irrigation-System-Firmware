"""
Unit tests for firmware/hardware/soil_sensor.py.

Uses a fake ADC object so no physical ESP32 hardware is required.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "firmware")))

from hardware.soil_sensor import SoilSensor


class FakeADC:
    def __init__(self, values):
        self._values = list(values)
        self._index = 0

    def read(self):
        if isinstance(self._values[0], Exception):
            raise self._values[0]
        value = self._values[self._index % len(self._values)]
        self._index += 1
        return value


def test_soil_moisture_dry_and_wet_conversion():
    sensor = SoilSensor(pin=34, dry_value=3200, wet_value=1200, samples=1, adc=FakeADC([3200]))
    assert sensor.raw_to_percentage(3200) == 0.0
    assert sensor.raw_to_percentage(1200) == 100.0
    assert sensor.raw_to_percentage(2200) == 50.0


def test_soil_moisture_clamping():
    sensor = SoilSensor(pin=34, dry_value=3200, wet_value=1200, samples=1, adc=FakeADC([2000]))
    assert sensor.raw_to_percentage(3800) == 0.0
    assert sensor.raw_to_percentage(800) == 100.0


def test_soil_sensor_averaging():
    sensor = SoilSensor(pin=34, dry_value=3200, wet_value=1200, samples=4, adc=FakeADC([2000, 2200, 2400, 2200]))
    result = sensor.read()
    assert result["valid"] is True
    assert result["raw"] == 2200
    assert result["moisture"] == 50.0
    assert result["error"] is None


def test_soil_sensor_out_of_range_is_invalid():
    low_sensor = SoilSensor(pin=34, min_valid_raw=50, max_valid_raw=4090, samples=1, adc=FakeADC([10]))
    res_low = low_sensor.read()
    assert res_low["valid"] is False
    assert res_low["moisture"] is None
    assert res_low["error"] == "RAW_OUT_OF_RANGE"

    high_sensor = SoilSensor(pin=34, min_valid_raw=50, max_valid_raw=4090, samples=1, adc=FakeADC([4095]))
    res_high = high_sensor.read()
    assert res_high["valid"] is False
    assert res_high["moisture"] is None
    assert res_high["error"] == "RAW_OUT_OF_RANGE"


def test_soil_sensor_adc_exception_is_invalid():
    sensor = SoilSensor(pin=34, samples=1, adc=FakeADC([RuntimeError("ADC failure")]))
    result = sensor.read()
    assert result["valid"] is False
    assert result["raw"] is None
    assert result["error"] == "ADC_READ_EXCEPTION"


def test_soil_sensor_rejects_equal_calibration():
    with pytest.raises(ValueError):
        SoilSensor(pin=34, dry_value=2000, wet_value=2000, adc=FakeADC([2000]))
