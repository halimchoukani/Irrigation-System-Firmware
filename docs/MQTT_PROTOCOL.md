# MQTT Protocol Specification (HiveMQ Cloud)

All communication between the **ESP32**, **Python Backend**, and **Flutter App** uses **MQTT over TLS (port 8883)** with UTF-8 JSON payloads.

---

## 1. Broker Connection Parameters

| Parameter | Value |
| --- | --- |
| Broker Host | `YOUR_CLUSTER_ID.s1.eu.hivemq.cloud` |
| Port | `8883` |
| Transport | MQTT over TLS (`SNI` enabled) |
| Authentication | Username + Password (configured in HiveMQ Access Management) |
| Client IDs | Unique per client (e.g., `esp32-irrigation-device01`, `backend-irrigation-device01`, `flutter-<uuid>`) |
| Keepalive | `60` seconds |

---

## 2. Topics

| Topic | Publisher | Subscribers | QoS | Retained | Purpose |
| --- | --- | --- | --- | --- | --- |
| `irrigation/device01/telemetry` | ESP32 | Backend, Flutter | `0` | `false` | Periodic sensor & state snapshot |
| `irrigation/device01/commands` | Flutter | ESP32 | `1` | `false` | Remote pump/fan/mode commands |
| `irrigation/device01/command_result` | ESP32 | Backend, Flutter | `1` | `false` | Execution result with actual hardware state |
| `irrigation/device01/status` | ESP32 (+ LWT) | Backend, Flutter | `1` | `true` | Online/offline device presence |
| `irrigation/device01/settings` | Backend / Flutter | ESP32 | `1` | `true` | Validated threshold/duration config updates |

---

## 3. Payload Schemas

### Telemetry (`irrigation/device01/telemetry`)

```json
{
  "device_id": "device01",
  "soil_moisture": 25.0,
  "soil_raw": 2900,
  "water_available": true,
  "pump_running": false,
  "fan_running": false,
  "irrigation_mode": "AUTO",
  "irrigation_status": "IDLE",
  "timestamp": 1700000000
}
```

- `soil_moisture`: float (`0.0–100.0`) or `null` if sensor reading is invalid.
- `soil_raw`: integer raw ADC value or `null` on read exception.
- `irrigation_mode`: `"AUTO"` or `"MANUAL"`.
- `irrigation_status`: `"IDLE"`, `"WATERING"`, `"NO_WATER"`, `"SAFETY_STOP"`, `"COOLDOWN"`, or `"SENSOR_ERROR"`.
- `timestamp`: Unix seconds (`0` if ESP32 RTC has not synced via NTP; backend substitutes receipt time).

### Commands (`irrigation/device01/commands`)

Every command requires a unique `command_id` string and an `action`:

| Action | Payload Example | Effect |
| --- | --- | --- |
| `PUMP_ON` | `{"command_id": "cmd-001", "action": "PUMP_ON"}` | Switches to `MANUAL` and requests pump ON (still enforces all safety rules) |
| `PUMP_OFF` | `{"command_id": "cmd-002", "action": "PUMP_OFF"}` | Switches to `MANUAL` and stops pump immediately |
| `AUTO` | `{"command_id": "cmd-003", "action": "AUTO"}` | Returns to automatic hysteresis mode |
| `FAN_ON` | `{"command_id": "cmd-004", "action": "FAN_ON"}` | Turns independent fan ON |
| `FAN_OFF` | `{"command_id": "cmd-005", "action": "FAN_OFF"}` | Turns independent fan OFF |

### Command Result (`irrigation/device01/command_result`)

Returned after the ESP32 validates and attempts the action. **The app must trust `pump_running` / `fan_running` here, never assume a command succeeded.**

```json
{
  "device_id": "device01",
  "command_id": "cmd-001",
  "success": false,
  "message": "Pump blocked by safety check: NO_WATER",
  "pump_running": false,
  "fan_running": false,
  "irrigation_mode": "MANUAL",
  "irrigation_status": "NO_WATER",
  "timestamp": 1700000010
}
```

### Status (`irrigation/device01/status`)

Published as a retained message on connect (`online: true`) and via Last Will and Testament (LWT) on unexpected disconnect (`online: false`):

```json
{
  "device_id": "device01",
  "online": true,
  "timestamp": 1700000000
}
```

### Optional Settings Update (`irrigation/device01/settings`)

```json
{
  "moisture_threshold": 30,
  "moisture_stop": 50,
  "max_pump_duration": 15
}
```

The ESP32 validates `0 <= moisture_threshold < moisture_stop <= 100` and `1 <= max_pump_duration <= 300` before applying.

---

## 4. Flutter Subscription Strategy

1. Connect to HiveMQ Cloud over TLS with a unique client ID (e.g., `flutter-<userId>-<random>`).
2. Subscribe to:
   - `irrigation/device01/status` (QoS 1) for live online/offline badge.
   - `irrigation/device01/telemetry` (QoS 0) for real-time gauges while the screen is open.
   - `irrigation/device01/command_result` (QoS 1) to display success/failure snackbars and reconcile pending button states.
3. Send a UUID as `command_id` for every button press, disable the button briefly (or show a spinner) until a matching `command_result` arrives or a timeout (e.g., 5 seconds) expires.
4. Load historical charts and past events from **Firebase Realtime Database**, not MQTT.
