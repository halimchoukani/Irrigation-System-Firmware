"""
wifi_credentials.py - Persistent Wi-Fi credential storage for ESP32 MicroPython.

Stores and loads the Wi-Fi SSID and password in a JSON file on the ESP32
flash filesystem so credentials are never hardcoded in source files and
survive reboots.
"""

import json
import os

from utils.logger import info, warning

DEFAULT_CREDENTIALS_FILE = "wifi_credentials.json"


class WiFiCredentialStore:
    """Loads, saves, and clears Wi-Fi credentials on flash storage."""

    def __init__(self, filepath=DEFAULT_CREDENTIALS_FILE):
        self.filepath = filepath

    def load(self):
        """
        Load saved credentials from disk.

        Returns:
            tuple[str, str] or tuple[None, None]: (ssid, password) if valid,
            otherwise (None, None).
        """
        try:
            with open(self.filepath, "r") as f:
                data = json.load(f)
        except OSError:
            return None, None
        except Exception as exc:
            warning("WIFI_STORE", "Failed to read credentials file: {}".format(exc))
            return None, None

        if not isinstance(data, dict):
            return None, None

        ssid = data.get("ssid")
        password = data.get("password", "")

        if not isinstance(ssid, str) or not ssid.strip():
            return None, None
        if not isinstance(password, str):
            password = ""

        return ssid, password

    def save(self, ssid, password=""):
        """
        Persist Wi-Fi credentials to flash storage.

        Args:
            ssid (str): Non-empty Wi-Fi network name.
            password (str): Wi-Fi password (empty string for open networks).

        Returns:
            bool: True if saved successfully, False otherwise.
        """
        if not isinstance(ssid, str) or not ssid.strip():
            warning("WIFI_STORE", "Cannot save empty Wi-Fi SSID.")
            return False

        if password is None:
            password = ""
        if not isinstance(password, str):
            warning("WIFI_STORE", "Invalid password type.")
            return False

        payload = {"ssid": ssid, "password": password}
        tmp_path = self.filepath + ".tmp"
        try:
            with open(tmp_path, "w") as f:
                json.dump(payload, f)
            # Atomic-style replace where supported by MicroPython/OS.
            try:
                os.remove(self.filepath)
            except OSError:
                pass
            os.rename(tmp_path, self.filepath)
            info("WIFI_STORE", "Saved Wi-Fi credentials for SSID '{}'.".format(ssid))
            return True
        except Exception as exc:
            warning("WIFI_STORE", "Failed to save credentials: {}".format(exc))
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            return False

    def clear(self):
        """Remove saved Wi-Fi credentials from flash storage."""
        try:
            os.remove(self.filepath)
            info("WIFI_STORE", "Cleared saved Wi-Fi credentials.")
            return True
        except OSError:
            return True
        except Exception as exc:
            warning("WIFI_STORE", "Failed to clear credentials: {}".format(exc))
            return False
