"""
ble_provisioning.py - Non-blocking BLE GATT Wi-Fi provisioning for ESP32.

Allows a Flutter mobile app (e.g. using flutter_blue_plus) to:
1. Discover the ESP32 over Bluetooth Low Energy (BLE).
2. Trigger and read/receive a scan of nearby Wi-Fi networks.
3. Send the selected Wi-Fi SSID and password to the ESP32.
4. Receive real-time provisioning status (SCANNING, CONNECTING, CONNECTED, FAILED).

All heavy operations (flash writes, Wi-Fi scans, Wi-Fi connect) are deferred
from the BLE IRQ callback to `step()` in the main loop so the hardware watchdog
and irrigation control loop are never blocked.
"""

import json
import struct

from utils.helpers import elapsed_s, now_ms
from utils.logger import info, warning

try:
    import bluetooth  # type: ignore
except ImportError:
    try:
        import ubluetooth as bluetooth  # type: ignore
    except ImportError:
        bluetooth = None


# BLE IRQ event codes (defined as plain ints for MicroPython + CPython test compatibility)
_IRQ_CENTRAL_CONNECT = 1
_IRQ_CENTRAL_DISCONNECT = 2
_IRQ_GATTS_WRITE = 3
_IRQ_MTU_EXCHANGED = 21

_FLAG_READ = 0x0002
_FLAG_WRITE_NO_RESPONSE = 0x0004
_FLAG_WRITE = 0x0008
_FLAG_NOTIFY = 0x0010

# Custom 128-bit UUIDs for Smart Irrigation Wi-Fi Provisioning Service
SERVICE_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
CHAR_WIFI_SCAN_UUID = "beb5483e-36e1-4688-b7f5-ea07361b26a8"
CHAR_WIFI_CREDS_UUID = "beb5483e-36e1-4688-b7f5-ea07361b26a9"
CHAR_STATUS_UUID = "beb5483e-36e1-4688-b7f5-ea07361b26aa"
CHAR_CONTROL_UUID = "beb5483e-36e1-4688-b7f5-ea07361b26ab"

_MAX_WRITE_BUFFER = 512


def _build_adv_payload(service_uuid_bytes):
    """Build 31-byte-safe BLE advertising payload with Flags and 128-bit Service UUID."""
    payload = bytearray()
    # Flags: General Discoverable Mode + BR/EDR Not Supported
    payload.extend(struct.pack("BBB", 2, 0x01, 0x06))
    # Complete List of 128-bit Service Class UUIDs (type 0x07)
    payload.extend(struct.pack("BB", 1 + len(service_uuid_bytes), 0x07))
    payload.extend(service_uuid_bytes)
    return bytes(payload)


def _build_scan_resp_payload(name):
    """Build BLE scan response payload containing the Complete Local Name."""
    name_bytes = name.encode("utf-8")[:29]
    payload = bytearray()
    payload.extend(struct.pack("BB", 1 + len(name_bytes), 0x09))
    payload.extend(name_bytes)
    return bytes(payload)


class BLEProvisioningManager:
    """Manages BLE GATT Wi-Fi provisioning without blocking the main loop."""

    def __init__(
        self,
        wifi_manager,
        device_name="SmartIrrigation",
        ble_module=None,
        connect_timeout_s=20,
        stop_on_connect=True,
    ):
        self.wifi = wifi_manager
        self.device_name = device_name
        self._bt = ble_module if ble_module is not None else bluetooth
        self.connect_timeout_s = connect_timeout_s
        self.stop_on_connect = stop_on_connect

        self._ble = None
        self._active = False
        self._connections = set()
        self._mtu = 23

        self._scan_handle = None
        self._creds_handle = None
        self._status_handle = None
        self._control_handle = None

        # Pending work queued by IRQ callbacks for safe execution in step()
        self._pending_scan = False
        self._pending_reset = False
        self._pending_creds = None
        self._write_buffer = bytearray()

        # Provisioning state tracking
        self._state = "IDLE"
        self._connect_started_ms = None
        self._connected_at_ms = None

    def is_available(self):
        """Return True if BLE hardware/module is available."""
        return self._bt is not None

    def is_active(self):
        """Return True if the BLE provisioning service is currently running."""
        return self._active

    def get_state(self):
        """Return the current provisioning state string."""
        return self._state

    def start(self):
        """Initialize the BLE GATT server and start advertising."""
        if self._active:
            return True
        if self._bt is None:
            warning("BLE", "Bluetooth module unavailable on this platform.")
            return False

        try:
            self._ble = self._bt.BLE()
            self._ble.active(True)
            try:
                self._ble.config(mtu=256)
            except Exception:
                pass
            self._ble.irq(self._irq_handler)

            service_uuid = self._bt.UUID(SERVICE_UUID)
            scan_char = (
                self._bt.UUID(CHAR_WIFI_SCAN_UUID),
                _FLAG_READ | _FLAG_NOTIFY,
            )
            creds_char = (
                self._bt.UUID(CHAR_WIFI_CREDS_UUID),
                _FLAG_WRITE | _FLAG_WRITE_NO_RESPONSE,
            )
            status_char = (
                self._bt.UUID(CHAR_STATUS_UUID),
                _FLAG_READ | _FLAG_NOTIFY,
            )
            control_char = (
                self._bt.UUID(CHAR_CONTROL_UUID),
                _FLAG_WRITE | _FLAG_WRITE_NO_RESPONSE,
            )

            services = (
                (service_uuid, (scan_char, creds_char, status_char, control_char)),
            )
            ((self._scan_handle, self._creds_handle, self._status_handle, self._control_handle),) = (
                self._ble.gatts_register_services(services)
            )

            try:
                self._ble.gatts_set_buffer(self._creds_handle, _MAX_WRITE_BUFFER, True)
            except Exception:
                pass

            self._active = True
            self._set_status("IDLE")
            self._start_advertising(service_uuid)
            info("BLE", "Provisioning active; advertising as '{}'.".format(self.device_name))
            return True
        except Exception as exc:
            warning("BLE", "Failed to start BLE provisioning: {}".format(exc))
            self._active = False
            return False

    def stop(self):
        """Stop BLE advertising and deactivate the BLE radio to free RAM."""
        if not self._active:
            return
        try:
            if self._ble is not None:
                try:
                    self._ble.gap_advertise(None)
                except Exception:
                    pass
                for conn_handle in list(self._connections):
                    try:
                        self._ble.gap_disconnect(conn_handle)
                    except Exception:
                        pass
                self._ble.active(False)
        except Exception as exc:
            warning("BLE", "Error stopping BLE: {}".format(exc))
        finally:
            self._connections.clear()
            self._active = False
            info("BLE", "Provisioning stopped.")

    def step(self):
        """
        Process queued BLE actions and monitor Wi-Fi connection progress.

        Must be called periodically from the main loop.
        """
        if not self._active:
            return

        if self._pending_reset:
            self._pending_reset = False
            self.wifi.clear_credentials()
            self._connect_started_ms = None
            self._connected_at_ms = None
            self._set_status("IDLE")

        if self._pending_scan:
            self._pending_scan = False
            self._perform_wifi_scan()

        if self._pending_creds is not None:
            ssid, password = self._pending_creds
            self._pending_creds = None
            self._apply_credentials(ssid, password)

        if self._state == "CONNECTING":
            if self.wifi.is_connected():
                self._connected_at_ms = now_ms()
                self._set_status("CONNECTED")
            elif (
                self._connect_started_ms is not None
                and elapsed_s(self._connect_started_ms) >= self.connect_timeout_s
            ):
                self._connect_started_ms = None
                self._set_status("FAILED", error="Wi-Fi connection timed out")

        if (
            self.stop_on_connect
            and self._state == "CONNECTED"
            and self._connected_at_ms is not None
            and elapsed_s(self._connected_at_ms) >= 3.0
        ):
            self.stop()

    def _start_advertising(self, service_uuid=None):
        """Start BLE advertising with Service UUID and Scan Response Name."""
        if self._ble is None:
            return
        if service_uuid is None:
            service_uuid = self._bt.UUID(SERVICE_UUID)
        adv_data = _build_adv_payload(bytes(service_uuid))
        resp_data = _build_scan_resp_payload(self.device_name)
        self._ble.gap_advertise(100000, adv_data=adv_data, resp_data=resp_data)

    def _irq_handler(self, event, data):
        """Lightweight BLE IRQ handler; defers all I/O to step()."""
        if event == _IRQ_CENTRAL_CONNECT:
            conn_handle, _, _ = data
            self._connections.add(conn_handle)
            self._write_buffer = bytearray()
            info("BLE", "Client connected (handle={}).".format(conn_handle))
        elif event == _IRQ_CENTRAL_DISCONNECT:
            conn_handle, _, _ = data
            self._connections.discard(conn_handle)
            self._write_buffer = bytearray()
            info("BLE", "Client disconnected (handle={}).".format(conn_handle))
            if self._active:
                self._start_advertising()
        elif event == _IRQ_MTU_EXCHANGED:
            _, mtu = data
            if mtu and mtu >= 23:
                self._mtu = mtu
        elif event == _IRQ_GATTS_WRITE:
            conn_handle, value_handle = data
            raw = self._ble.gatts_read(value_handle)
            if value_handle == self._control_handle:
                self._handle_control_write(raw)
            elif value_handle == self._creds_handle:
                self._handle_creds_write(raw)

    def _handle_control_write(self, raw):
        """Parse control commands ('SCAN' or 'RESET_WIFI') from Flutter."""
        try:
            cmd = raw.decode("utf-8").strip().upper()
        except Exception:
            return

        if cmd == "SCAN":
            self._pending_scan = True
        elif cmd == "RESET_WIFI":
            self._pending_reset = True

    def _handle_creds_write(self, raw):
        """Buffer incoming credential bytes until a complete JSON object is received."""
        if not raw:
            return

        if len(self._write_buffer) + len(raw) > _MAX_WRITE_BUFFER:
            self._write_buffer = bytearray()

        self._write_buffer.extend(raw)
        try:
            text = bytes(self._write_buffer).decode("utf-8").strip()
        except Exception:
            return

        if not text:
            return

        # Support JSON payload {"ssid": "...", "password": "..."}
        if text.startswith("{"):
            if not text.endswith("}"):
                return
            try:
                payload = json.loads(text)
            except ValueError:
                return
            self._write_buffer = bytearray()
            if isinstance(payload, dict):
                ssid = payload.get("ssid", "")
                password = payload.get("password", "")
                if isinstance(ssid, str) and ssid.strip():
                    self._pending_creds = (ssid.strip(), password if isinstance(password, str) else "")

    def _perform_wifi_scan(self):
        """Scan nearby Wi-Fi networks and publish results to the Scan characteristic."""
        self._set_status("SCANNING")
        networks = self.wifi.scan_networks()
        payload = json.dumps(networks) + "\n"
        encoded = payload.encode("utf-8")

        if self._ble is not None and self._scan_handle is not None:
            try:
                self._ble.gatts_write(self._scan_handle, encoded[:512])
            except Exception:
                pass
            self._notify_chunked(self._scan_handle, encoded)

        self._set_status("IDLE")

    def _apply_credentials(self, ssid, password):
        """Save credentials to flash and start a non-blocking Wi-Fi connection."""
        saved = self.wifi.set_credentials(ssid, password, save=True)
        if not saved:
            self._set_status("FAILED", error="Failed to save credentials")
            return

        self._connect_started_ms = now_ms()
        self._connected_at_ms = None
        self._set_status("CONNECTING")
        self.wifi.ensure_connected(force=True)

    def _set_status(self, state, error=None):
        """Update the Status characteristic and notify connected BLE clients."""
        self._state = state
        status = {
            "state": state,
            "ssid": self.wifi.ssid or "",
            "ip": self.wifi.get_ip() or "",
        }
        if error:
            status["error"] = error

        encoded = (json.dumps(status) + "\n").encode("utf-8")
        if self._ble is not None and self._status_handle is not None:
            try:
                self._ble.gatts_write(self._status_handle, encoded[:512])
            except Exception:
                pass
            self._notify_chunked(self._status_handle, encoded)

    def _notify_chunked(self, handle, data):
        """Send BLE notifications in MTU-safe chunks to all connected clients."""
        if self._ble is None or not self._connections:
            return
        chunk_size = max(20, self._mtu - 3)
        for conn_handle in list(self._connections):
            for offset in range(0, len(data), chunk_size):
                chunk = data[offset : offset + chunk_size]
                try:
                    self._ble.gatts_notify(conn_handle, handle, chunk)
                except Exception as exc:
                    warning("BLE", "Notify failed: {}".format(exc))
                    break
