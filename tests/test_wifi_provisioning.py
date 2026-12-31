"""
Unit tests for persistent Wi-Fi credentials, WiFiManager, and BLE provisioning.
"""

import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

from communication.ble_provisioning import (
    BLEProvisioningManager,
    _IRQ_CENTRAL_CONNECT,
    _IRQ_GATTS_WRITE,
    _IRQ_MTU_EXCHANGED,
)
from communication.wifi_credentials import WiFiCredentialStore
from communication.wifi_manager import WiFiManager


class FakeWLAN:
    def __init__(self, scan_results=None):
        self.connected = False
        self.connected_ssid = None
        self.connected_password = None
        self.ip = "192.168.1.42"
        self.scan_results = scan_results or []
        self.disconnect_calls = 0

    def active(self, state):
        pass

    def isconnected(self):
        return self.connected

    def ifconfig(self):
        return (self.ip, "255.255.255.0", "192.168.1.1", "8.8.8.8")

    def connect(self, ssid, password):
        self.connected_ssid = ssid
        self.connected_password = password

    def disconnect(self):
        self.disconnect_calls += 1
        self.connected = False

    def scan(self):
        return self.scan_results


class FakeUUID:
    def __init__(self, value):
        self.value = value

    def __bytes__(self):
        # 16-byte representation for advertising payload construction
        return b"\x01" * 16


class FakeBLEInstance:
    def __init__(self):
        self.active_state = False
        self.irq_cb = None
        self.values = {}
        self.notifications = []
        self.advertising = False

    def active(self, state):
        self.active_state = state

    def config(self, **kwargs):
        pass

    def irq(self, cb):
        self.irq_cb = cb

    def gatts_register_services(self, services):
        # Return handles (1, 2, 3, 4) for scan, creds, status, control
        return ((1, 2, 3, 4),)

    def gatts_set_buffer(self, handle, size, append):
        pass

    def gatts_read(self, handle):
        return self.values.get(handle, b"")

    def gatts_write(self, handle, data):
        self.values[handle] = data

    def gatts_notify(self, conn_handle, handle, data):
        self.notifications.append((conn_handle, handle, data))

    def gap_advertise(self, interval_us, adv_data=None, resp_data=None):
        self.advertising = interval_us is not None

    def gap_disconnect(self, conn_handle):
        pass


class FakeBluetoothModule:
    UUID = FakeUUID

    def __init__(self):
        self.instance = FakeBLEInstance()

    def BLE(self):
        return self.instance


def test_credential_store_save_load_clear(tmp_path):
    store = WiFiCredentialStore(str(tmp_path / "wifi.json"))
    assert store.load() == (None, None)

    assert store.save("", "secret") is False
    assert store.save("HomeWiFi", "pass1234") is True
    assert store.load() == ("HomeWiFi", "pass1234")

    assert store.clear() is True
    assert store.load() == (None, None)


def test_wifi_manager_loads_persisted_credentials_and_scans(tmp_path):
    store = WiFiCredentialStore(str(tmp_path / "wifi.json"))
    store.save("SavedNet", "savedpass")

    wlan = FakeWLAN(
        scan_results=[
            (b"WeakNet", b"\x00" * 6, 1, -80, 3, 0),
            (b"StrongNet", b"\x00" * 6, 6, -45, 3, 0),
            (b"StrongNet", b"\x00" * 6, 6, -60, 3, 0),
            (b"", b"\x00" * 6, 11, -50, 0, 1),
        ]
    )
    wifi = WiFiManager(credential_store=store, wlan=wlan)

    assert wifi.has_credentials() is True
    assert wifi.ssid == "SavedNet"
    assert wifi.password == "savedpass"

    networks = wifi.scan_networks()
    assert networks == [
        {"ssid": "StrongNet", "rssi": -45, "auth": 3},
        {"ssid": "WeakNet", "rssi": -80, "auth": 3},
    ]


def test_ble_provisioning_scan_and_save_credentials(tmp_path):
    store = WiFiCredentialStore(str(tmp_path / "wifi.json"))
    wlan = FakeWLAN(
        scan_results=[
            (b"MyHomeWiFi", b"\x00" * 6, 1, -52, 3, 0),
        ]
    )
    wifi = WiFiManager(credential_store=store, wlan=wlan)
    bt = FakeBluetoothModule()
    ble = BLEProvisioningManager(
        wifi_manager=wifi,
        device_name="SmartIrrigation-device01",
        ble_module=bt,
        stop_on_connect=False,
    )

    assert ble.start() is True
    assert ble.is_active() is True
    assert bt.instance.advertising is True

    # Simulate Flutter client connecting and negotiating MTU
    bt.instance.irq_cb(_IRQ_CENTRAL_CONNECT, (10, 0, b""))
    bt.instance.irq_cb(_IRQ_MTU_EXCHANGED, (10, 23))

    # 1. Flutter requests Wi-Fi scan
    bt.instance.values[4] = b"SCAN"
    bt.instance.irq_cb(_IRQ_GATTS_WRITE, (10, 4))
    ble.step()

    scan_chunks = b"".join(
        chunk for _, handle, chunk in bt.instance.notifications if handle == 1
    )
    scanned = json.loads(scan_chunks.decode("utf-8").strip())
    assert scanned == [{"ssid": "MyHomeWiFi", "rssi": -52, "auth": 3}]

    # 2. Flutter sends Wi-Fi credentials in two small BLE chunks
    payload = b'{"ssid":"MyHomeWiFi","password":"supersecret"}'
    bt.instance.values[2] = payload[:20]
    bt.instance.irq_cb(_IRQ_GATTS_WRITE, (10, 2))
    bt.instance.values[2] = payload[20:]
    bt.instance.irq_cb(_IRQ_GATTS_WRITE, (10, 2))
    ble.step()

    assert store.load() == ("MyHomeWiFi", "supersecret")
    assert wlan.connected_ssid == "MyHomeWiFi"
    assert wlan.connected_password == "supersecret"
    assert ble.get_state() == "CONNECTING"

    # 3. ESP32 connects to Wi-Fi and notifies Flutter
    wlan.connected = True
    ble.step()
    assert ble.get_state() == "CONNECTED"

    # 4. Flutter sends RESET_WIFI
    bt.instance.values[4] = b"RESET_WIFI"
    bt.instance.irq_cb(_IRQ_GATTS_WRITE, (10, 4))
    ble.step()
    assert store.load() == (None, None)
    assert wifi.has_credentials() is False
    assert ble.get_state() == "IDLE"
