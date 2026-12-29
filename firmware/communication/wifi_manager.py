"""
wifi_manager.py - Non-blocking Wi-Fi station manager for ESP32 MicroPython.

Keeps track of retry intervals so the main irrigation loop never stalls
waiting indefinitely for a Wi-Fi access point.
"""

from utils.helpers import elapsed_s, now_ms
from utils.logger import info, warning


class WiFiManager:
    """Manages the ESP32 STA Wi-Fi connection with safe retry throttling."""

    def __init__(self, ssid, password, connect_timeout_s=15, retry_interval_s=10):
        self.ssid = ssid
        self.password = password
        self.connect_timeout_s = connect_timeout_s
        self.retry_interval_s = retry_interval_s
        self._wlan = None
        self._last_attempt_ms = None

        try:
            import network

            self._wlan = network.WLAN(network.STA_IF)
            self._wlan.active(True)
        except Exception as exc:
            warning("WIFI", "Wi-Fi interface unavailable: {}".format(exc))

    def is_connected(self):
        """Return True if the ESP32 currently has an active Wi-Fi link."""
        if self._wlan is None:
            return False
        try:
            return bool(self._wlan.isconnected())
        except Exception:
            return False

    def get_ip(self):
        """Return the assigned IPv4 address string, or None when offline."""
        if not self.is_connected():
            return None
        try:
            return self._wlan.ifconfig()[0]
        except Exception:
            return None

    def ensure_connected(self):
        """
        Initiate or maintain a Wi-Fi connection without long blocking waits.

        Attempts a new connection only once every `retry_interval_s` seconds.
        Returns True if connected, False otherwise.
        """
        if self._wlan is None:
            return False

        if self.is_connected():
            return True

        if not self.ssid or self.ssid == "YOUR_WIFI_SSID":
            return False

        current_ms = now_ms()
        if (
            self._last_attempt_ms is not None
            and elapsed_s(self._last_attempt_ms, current_ms) < self.retry_interval_s
        ):
            return False

        self._last_attempt_ms = current_ms
        try:
            info("WIFI", "Connecting to SSID '{}'...".format(self.ssid))
            self._wlan.connect(self.ssid, self.password)
        except Exception as exc:
            warning("WIFI", "Connection attempt failed: {}".format(exc))
            return False

        return self.is_connected()

    def sync_time_ntp(self):
        """
        Synchronize the ESP32 RTC via NTP if Wi-Fi is connected.

        Failure is non-fatal: telemetry timestamps simply remain 0.
        """
        if not self.is_connected():
            return False
        try:
            import ntptime

            ntptime.settime()
            info("WIFI", "RTC synchronized via NTP.")
            return True
        except Exception as exc:
            warning("WIFI", "NTP sync failed: {}".format(exc))
            return False
