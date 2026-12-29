# Smart Irrigation System – Complete IoT Solution f

A clean, modular, well-documented Smart Irrigation System built with **ESP32 (MicroPython)**, **HiveMQ Cloud MQTT (TLS)**, **Python 3 Backend**, and **Firebase Realtime Database**, designed to integrate cleanly with an existing **Flutter** mobile application.

---

## 1. Project Overview

The system monitors soil moisture and water tank availability, automatically irrigates using hysteresis and strict local safety limits, displays real-time status on an I2C LCD, and synchronizes telemetry and remote commands via HiveMQ Cloud and Firebase.

> **Autonomous Safety First:** The ESP32 makes all irrigation and safety decisions locally. If Wi-Fi, HiveMQ Cloud, or Firebase goes offline, automatic irrigation and dry-run protection continue working normally.

## 2. Objectives

- Automatic irrigation based on calibrated soil moisture thresholds (with hysteresis).
- Manual pump control from Flutter without bypassing safety rules.
- Water tank level monitoring and dry-run pump protection.
- Independent fan control (no temperature sensor is assumed).
- Flicker-free I2C LCD status display.
- Secure MQTT over TLS (port 8883) through HiveMQ Cloud.
- Firebase Realtime Database persistence (latest state, history, events, status).
- Unit-testable core logic and backend validation using `pytest`.

## 3. Hardware Components

1. **ESP32** (Wi-Fi + Bluetooth)
2. **FC-28 soil moisture sensor** (analog output `AO`)
3. **Water-level sensor** (red module — *exact model requires physical verification*)
4. **Water pump** (*verify voltage and current before powering*)
5. **5V relay module** (pump control — *verify active-LOW vs active-HIGH*)
6. **Two 3V relay modules** (one for fan, one spare — *verify trigger polarity*)
7. **Small fan** (independent ON/OFF control)
8. **Lithium battery** (blue battery — *verify voltage, BMS, and regulator needs*)
9. **I2C LCD display** (16x2 or 20x4, auto-detected I2C address)

See [WIRING.md](docs/WIRING.md) for GPIO mapping and safety checks.

## 4. Software Technologies

| Layer | Technology |
| --- | --- |
| ESP32 Firmware | MicroPython (`machine`, `network`, `umqtt.simple`, TLS) |
| Communication | HiveMQ Cloud MQTT over TLS (port `8883`), JSON payloads |
| Backend Service | Python 3, `paho-mqtt`, `firebase-admin`, `python-dotenv` |
| Database | Firebase Realtime Database |
| Mobile App | Existing Flutter app (documented integration contract) |
| Testing | `pytest` |

## 5. Architecture Overview

```mermaid
flowchart LR
    ESP["ESP32 Firmware<br/>(MicroPython)"] -- "MQTT over TLS (8883)<br/>telemetry / status / command_result" --> Broker["HiveMQ Cloud<br/>MQTT Broker"]
    Broker -- "commands / settings" --> ESP
    Broker -- "telemetry / status / command_result" --> Backend["Python Backend<br/>(paho-mqtt)"]
    Backend -- "Admin SDK (server-side)" --> Firebase["Firebase Realtime DB"]
    Flutter["Existing Flutter App"] -- "Read live state & history" --> Firebase
    Flutter -- "Publish commands<br/>(MQTT TLS)" --> Broker
```

See [ARCHITECTURE.md](docs/ARCHITECTURE.md) for module details and the irrigation state-transition diagram.

## 6. Folder Structure

```text
smart-irrigation/
├── firmware/
│   ├── boot.py
│   ├── config.py
│   ├── main.py
│   ├── core/
│   │   ├── irrigation_controller.py
│   │   ├── safety_manager.py
│   │   └── system_manager.py
│   ├── hardware/
│   │   ├── fan_controller.py
│   │   ├── lcd_controller.py
│   │   ├── pump_controller.py
│   │   ├── relay_controller.py
│   │   ├── soil_sensor.py
│   │   └── water_level_sensor.py
│   ├── communication/
│   │   ├── mqtt_manager.py
│   │   └── wifi_manager.py
│   └── utils/
│       ├── helpers.py
│       └── logger.py
├── backend/
│   ├── .env.example
│   ├── config.py
│   ├── firebase_service.py
│   ├── main.py
│   ├── mqtt_client.py
│   ├── requirements.txt
│   └── telemetry_handler.py
├── docs/
│   ├── ARCHITECTURE.md
│   ├── FIREBASE_STRUCTURE.md
│   ├── INSTALLATION.md
│   ├── MQTT_PROTOCOL.md
│   └── WIRING.md
├── tests/
│   ├── test_irrigation_controller.py
│   ├── test_safety_manager.py
│   ├── test_soil_sensor.py
│   └── test_telemetry.py
├── .gitignore
└── README.md
```

## 7. Quick Start

Full step-by-step setup (flashing MicroPython, HiveMQ Cloud, Firebase, running the backend) is documented in [INSTALLATION.md](docs/INSTALLATION.md).

### Run the Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # Fill in HiveMQ & Firebase credentials
python main.py
```

### Run Unit Tests

```bash
pytest -v
```

Unit tests mock all hardware and run without an ESP32, HiveMQ broker, or Firebase connection.

## 8. Documentation Index

- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — Module responsibilities, data flow, and state machine.
- [WIRING.md](docs/WIRING.md) — GPIO mapping, sensor calibration, power & relay safety warnings.
- [MQTT_PROTOCOL.md](docs/MQTT_PROTOCOL.md) — Topics, QoS, retained flags, JSON payloads, and Flutter contract.
- [FIREBASE_STRUCTURE.md](docs/FIREBASE_STRUCTURE.md) — Database schema, security rules, and Flutter integration.
- [INSTALLATION.md](docs/INSTALLATION.md) — ESP32 MicroPython, HiveMQ Cloud, Firebase, and troubleshooting.

## 9. Troubleshooting

| Problem | Likely Cause & Fix |
| --- | --- |
| Pump turns ON at boot | Relay trigger polarity is inverted — toggle `PUMP_RELAY_ACTIVE_LOW` in `firmware/config.py`. |
| Soil moisture always 0% or 100% | Recalibrate `SOIL_DRY_VALUE` and `SOIL_WET_VALUE` using dry and wet soil readings. |
| `WATER_SENSOR_ERROR` or `NO_WATER` | Verify `WATER_LEVEL_MODE` (`ANALOG`, `DIGITAL`, or `FLOAT_SWITCH`) matches your red module. |
| LCD stays blank | Check SDA (`GPIO 21`), SCL (`GPIO 22`), 5V/3.3V power, and contrast potentiometer on the I2C backpack. |
| MQTT TLS connection fails | Verify HiveMQ Cloud hostname, port `8883`, username/password, and ensure MicroPython firmware includes `ssl`/`umqtt.simple`. |
| Backend exits immediately | Check `backend/.env` exists and all required variables are set. |
