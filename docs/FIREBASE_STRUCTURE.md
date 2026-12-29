# Firebase Realtime Database Structure & Flutter Contract

Only the **Python backend** holds Firebase Admin SDK credentials and writes sensor telemetry, history, events, and status. Never bundle the Admin SDK service account JSON inside Flutter or ESP32 firmware.

---

## 1. Database Schema

```json
{
  "devices": {
    "device01": {
      "latest": {
        "soil_moisture": 25.0,
        "soil_raw": 2900,
        "water_available": true,
        "pump_running": false,
        "fan_running": false,
        "irrigation_mode": "AUTO",
        "irrigation_status": "IDLE",
        "timestamp": 1700000000
      },
      "history": {
        "-NxMeasurementId": {
          "soil_moisture": 25.0,
          "water_available": true,
          "pump_running": false,
          "timestamp": 1700000000
        }
      },
      "settings": {
        "moisture_threshold": 30,
        "moisture_stop": 50,
        "max_pump_duration": 15
      },
      "events": {
        "-NxEventId": {
          "event": "PUMP_STARTED",
          "timestamp": 1700000005
        }
      },
      "status": {
        "online": true,
        "timestamp": 1700000000
      },
      "last_command_result": {
        "device_id": "device01",
        "command_id": "cmd-001",
        "success": true,
        "message": "Manual pump started",
        "pump_running": true,
        "fan_running": false,
        "irrigation_mode": "MANUAL",
        "irrigation_status": "WATERING",
        "timestamp": 1700000010
      }
    }
  }
}
```

---

## 2. Firebase Paths Used by Flutter

| Feature in Flutter | Firebase Path | Access |
| --- | --- | --- |
| Live soil moisture, tank, pump, fan, mode | `devices/device01/latest` | Read only |
| Online/offline indicator | `devices/device01/status` | Read only |
| Historical moisture chart | `devices/device01/history` (query last N by `timestamp`) | Read only |
| Event log (pump start/stop, empty tank, safety stop) | `devices/device01/events` | Read only |
| Latest command confirmation | `devices/device01/last_command_result` | Read only |
| Threshold configuration | `devices/device01/settings` | Read/Write (also publish validated update to `irrigation/device01/settings` over MQTT) |

> **Critical Rule:** Flutter must **NOT** write `pump_running` or `fan_running` directly into `devices/device01/latest`. Commands go over MQTT to the ESP32, and the ESP32 reports the actual hardware state back.

---

## 3. Recommended Firebase Security Rules

Require Firebase Authentication for mobile clients. The Python backend uses Admin SDK credentials, which bypass rules automatically on the server.

```json
{
  "rules": {
    "devices": {
      "$deviceId": {
        ".read": "auth != null",
        "latest": { ".write": false },
        "history": { ".write": false },
        "events": { ".write": false },
        "status": { ".write": false },
        "last_command_result": { ".write": false },
        "settings": {
          ".write": "auth != null",
          ".validate": "newData.hasChildren(['moisture_threshold', 'moisture_stop', 'max_pump_duration']) && newData.child('moisture_threshold').isNumber() && newData.child('moisture_stop').isNumber() && newData.child('max_pump_duration').isNumber() && newData.child('moisture_threshold').val() >= 0 && newData.child('moisture_threshold').val() < newData.child('moisture_stop').val() && newData.child('moisture_stop').val() <= 100 && newData.child('max_pump_duration').val() >= 1 && newData.child('max_pump_duration').val() <= 300"
        }
      }
    }
  }
}
```

---

## 4. Write-Rate Strategy

- `latest`: updated on incoming validated telemetry (~every 10 s or on state change).
- `events`: written **immediately** when pump starts/stops, tank empties/restores, or safety/sensor errors occur.
- `history`: throttled by `HISTORY_WRITE_INTERVAL_S` (default `30` s) to keep Firebase Realtime Database usage modest.
