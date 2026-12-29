"""
helpers.py - Small utility helpers compatible with both MicroPython and CPython.

Keeping timing and clamping helpers here allows core modules to be tested
easily on a PC with pytest as well as running directly on the ESP32.
"""

import time


def clamp(value, minimum, maximum):
    """Restrict a numeric value to the inclusive range [minimum, maximum]."""
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


def now_ms():
    """Return a monotonic millisecond counter suitable for elapsed-time math."""
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def elapsed_ms(start_ms, end_ms=None):
    """
    Compute elapsed milliseconds between two ticks, safely handling
    MicroPython's integer wrap-around.
    """
    if end_ms is None:
        end_ms = now_ms()
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(end_ms, start_ms)
    return end_ms - start_ms


def elapsed_s(start_ms, end_ms=None):
    """Compute elapsed seconds as a float."""
    return elapsed_ms(start_ms, end_ms) / 1000.0


def current_timestamp():
    """
    Return the current Unix timestamp in seconds when available, or 0 if the
    ESP32 clock has not been synchronized via NTP.
    """
    try:
        ts = int(time.time())
        # MicroPython's epoch starts at 2000-01-01 (946684800s after Unix epoch).
        # If the clock is unset on ESP32, return 0 rather than a misleading value.
        if ts < 1600000000:
            return 0
        return ts
    except Exception:
        return 0
