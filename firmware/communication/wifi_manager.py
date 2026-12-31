"""
wifi_manager.py - Non-blocking Wi-Fi station manager for ESP32 MicroPython.

Loads Wi-Fi credentials from persistent flash storage (populated via BLE
provisioning) and keeps track of retry intervals so the main irrigation loop
never stalls waiting indefinitely for a Wi-Fi access point.
"""

from communication.wifi_credentials import WiFiCredentialStore
from utils.helpers import elapsed_s, now_ms
from utils.logger import info, warning


class WiFiManager:
    """Manages the ESP32 STA Wi-Fi connection with dynamic credentials."""

    def __init__(
        self,
        ssid=None,
        password=None,
        connect_timeout_s=15,
        retry_interval_s=10,
        credential_store=None,
        wlan=None,
    ):
        self.store = credential_store if credential_store is not None else WiFiCredentialStore()
        self.connect_timeout_s = connect_timeout_s
        self.retry_interval_s = retry_interval_s
        self._wlan = wlan
        self._last_attempt_ms = None
        self.failed_attempts = 0

        # Load persisted credentials first; fall back to explicit args only if valid.
        saved_ssid, saved_password = self.store.load()
        if saved_ssid:
            self.ssid = saved_ssid
            self.password = saved_password
        elif ssid and ssid != "YOUR_WIFI_SSID":
            self.ssid = ssid
            self.password = password or ""
        else:
            self.ssid = None
            self.password = ""

        if self._wlan is None:
            try:
                import network  # type: ignore

                self._wlan = network.WLAN(network.STA_IF)
                self._wlan.active(True)
            except Exception as exc:
                warning("WIFI", "Wi-Fi interface unavailable: {}".format(exc))

    def has_credentials(self):
        """Return True if a non-empty Wi-Fi SSID is configured."""
        return bool(self.ssid and self.ssid != "YOUR_WIFI_SSID")

    def set_credentials(self, ssid, password="", save=True):
        """
        Update active Wi-Fi credentials and optionally persist them to flash.

        Disconnects any existing Wi-Fi session so the next connect uses the
        new credentials.
        """
        if not isinstance(ssid, str) or not ssid.strip():
            return False

        clean_ssid = ssid.strip()
        clean_password = password if isinstance(password, str) else ""

        if save and not self.store.save(clean_ssid, clean_password):
            return False

        self.ssid = clean_ssid
        self.password = clean_password
        self._last_attempt_ms = None
        self.failed_attempts = 0

        if self._wlan is not None:
            try:
                if self._wlan.isconnected():
                    self._wlan.disconnect()
            except Exception:
                pass

        return True

    def clear_credentials(self):
        """Clear stored Wi-Fi credentials and disconnect from Wi-Fi."""
        self.ssid = None
        self.password = ""
        self._last_attempt_ms = None
        self.failed_attempts = 0
        self.store.clear()
        if self._wlan is not None:
            try:
                if self._wlan.isconnected():
                    self._wlan.disconnect()
            except Exception:
                pass

    def scan_networks(self, max_results=15):
        """
        Scan nearby Wi-Fi networks and return deduplicated entries sorted by RSSI.

        Returns:
            list[dict]: Entries of the form {"ssid": str, "rssi": int, "auth": int}.
        """
        if self._wlan is None:
            return []
        try:
            raw_list = self._wlan.scan()
        except Exception as exc:
            warning("WIFI", "Wi-Fi scan failed: {}".format(exc))
            return []

        best_by_ssid = {}
        for entry in raw_list:
            # MicroPython scan tuple: (ssid, bssid, channel, rssi, authmode, hidden)
            raw_ssid = entry[0]
            ssid = raw_ssid.decode("utf-8", "ignore") if isinstance(raw_ssid, (bytes, bytearray)) else str(raw_ssid)
            ssid = ssid.strip()
            if not ssid:
                continue
            rssi = int(entry[3]) if len(entry) > 3 else -100
            auth = int(entry[4]) if len(entry) > 4 else 0

            existing = best_by_ssid.get(ssid)
            if existing is None or rssi > existing["rssi"]:
                best_by_ssid[ssid] = {"ssid": ssid, "rssi": rssi, "auth": auth}

        networks = sorted(best_by_ssid.values(), key=lambda n: n["rssi"], reverse=True)
        return networks[:max_results]

    def is_connected(self):
        """Return True if the ESP32 currently has an active Wi-Fi link."""
        if self._wlan is None:
            return False
        try:
            connected = bool(self._wlan.isconnected())
            if connected:
                self.failed_attempts = 0
            return connected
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

    def ensure_connected(self, force=False):
        """
        Initiate or maintain a Wi-Fi connection without long blocking waits.

        Attempts a new connection only once every `retry_interval_s` seconds
        unless `force=True`. Returns True if connected, False otherwise.
        """
        if self._wlan is None:
            return False

        if self.is_connected():
            return True

        if not self.has_credentials():
            return False

        current_ms = now_ms()
        if (
            not force
            and self._last_attempt_ms is not None
            and elapsed_s(self._last_attempt_ms, current_ms) < self.retry_interval_s
        ):
            return False

        self._last_attempt_ms = current_ms
        self.failed_attempts += 1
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
            import ntptime  # type: ignore

            ntptime.settime()
            info("WIFI", "RTC synchronized via NTP.")
            return True
        except Exception as exc:
            warning("WIFI", "NTP sync failed: {}".format(exc))
            return False
