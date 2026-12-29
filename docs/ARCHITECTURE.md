# Architecture Documentation

This project uses a simple, layered architecture focused on **separation of concerns**, **local safety**, and **easy testing**.

---

## 1. System Architecture Diagram

```mermaid
flowchart TB
    subgraph ESP32["ESP32 MicroPython Firmware"]
        Main["main.py<br/>(Non-blocking loop & WDT)"]
        Sys["core/system_manager.py<br/>(Orchestration & commands)"]
        Irr["core/irrigation_controller.py<br/>(State machine & hysteresis)"]
        Safe["core/safety_manager.py<br/>(Hard safety limits)"]

        subgraph HW["hardware/ (Physical I/O only)"]
            Soil["soil_sensor.py"]
            Water["water_level_sensor.py"]
            Pump["pump_controller.py"]
            Fan["fan_controller.py"]
            Relay["relay_controller.py"]
            LCD["lcd_controller.py"]
        end

        subgraph COM["communication/ (Network only)"]
            WiFi["wifi_manager.py"]
            MQTT_FW["mqtt_manager.py"]
        end

        Main --> Sys
        Main --> WiFi
        Main --> MQTT_FW
        Sys --> Irr
        Irr --> Safe
        Sys --> Soil
        Sys --> Water
        Sys --> Pump
        Sys --> Fan
        Sys --> LCD
        Pump --> Relay
        Fan --> Relay
        MQTT_FW -- "commands" --> Sys
    end

    MQTT_FW <-->|"TLS Port 8883"| Broker["HiveMQ Cloud Broker"]

    subgraph BE["Python Backend"]
        MQTT_BE["mqtt_client.py"]
        TH["telemetry_handler.py"]
        FB["firebase_service.py"]
        MQTT_BE --> TH
        MQTT_BE --> FB
    end

    Broker <--> MQTT_BE
    FB --> DB["Firebase Realtime DB"]
    DB --> Flutter["Existing Flutter App"]
    Flutter -->|"Commands"| Broker
```

---

## 2. Irrigation State Machine

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> WATERING : AUTO (moisture < start_threshold) or MANUAL PUMP_ON (safe)
    IDLE --> NO_WATER : water_available == false
    IDLE --> SENSOR_ERROR : invalid water sensor or 3+ soil errors

    WATERING --> COOLDOWN : AUTO moisture >= stop_threshold
    WATERING --> COOLDOWN : MAX_PUMP_DURATION exceeded
    WATERING --> IDLE : MANUAL PUMP_OFF
    WATERING --> NO_WATER : water_available == false
    WATERING --> SENSOR_ERROR : critical sensor error
    WATERING --> SAFETY_STOP : MAX_DAILY_WATERING or emergency latch

    COOLDOWN --> IDLE : cooldown_s elapsed
    NO_WATER --> IDLE : water restored (safe)
    SENSOR_ERROR --> IDLE : valid sensor readings restored
    SAFETY_STOP --> IDLE : manual reset / new 24h window
```

---

## 3. Firmware Module Responsibilities

| File | Responsibility |
| --- | --- |
| `firmware/boot.py` | Lightweight garbage collection and OS debug suppression on startup. |
| `firmware/config.py` | Single place for pins, calibration, thresholds, safety limits, and placeholder credentials. |
| `firmware/main.py` | Initializes hardware safely (relays OFF first), enables optional watchdog, runs non-blocking loop. |
| `firmware/hardware/soil_sensor.py` | Reads FC-28 AO via ADC1, averages samples, validates bounds, converts to 0–100%. |
| `firmware/hardware/water_level_sensor.py` | Supports `ANALOG`, `DIGITAL`, and `FLOAT_SWITCH` modes; fails safe (`water_available = False`). |
| `firmware/hardware/relay_controller.py` | Reusable active-LOW / active-HIGH relay driver with guaranteed OFF init. |
| `firmware/hardware/pump_controller.py` | Start, stop, state check, and emergency stop for the pump relay. |
| `firmware/hardware/fan_controller.py` | Independent ON/OFF control for the small fan. |
| `firmware/hardware/lcd_controller.py` | Auto-detecting I2C HD44780 LCD driver with line-level flicker-free updates. |
| `firmware/core/safety_manager.py` | Enforces tank check, sensor errors, max cycle runtime, max daily runtime, and emergency latch. |
| `firmware/core/irrigation_controller.py` | Non-blocking AUTO/MANUAL state machine with hysteresis and cooldown. |
| `firmware/core/system_manager.py` | Coordinates sensors, control logic, fan, LCD, telemetry formatting, and command execution. |
| `firmware/communication/wifi_manager.py` | Non-blocking Wi-Fi STA connection and optional NTP clock sync. |
| `firmware/communication/mqtt_manager.py` | HiveMQ Cloud TLS MQTT client with LWT, JSON validation, and exponential backoff. |
| `firmware/utils/logger.py` | Lightweight level-filtered logger for MicroPython. |
| `firmware/utils/helpers.py` | `clamp`, monotonic tick helpers (`ticks_ms`/`ticks_diff` safe), and timestamp helper. |

---

## 4. Backend Module Responsibilities

| File | Responsibility |
| --- | --- |
| `backend/config.py` | Loads environment variables via `python-dotenv` and validates required settings. |
| `backend/telemetry_handler.py` | Parses JSON, validates telemetry/status schemas, deduplicates, detects events, throttles history writes. |
| `backend/firebase_service.py` | Writes `latest`, `history`, `events`, `status`, and `last_command_result` via Firebase Admin SDK. |
| `backend/mqtt_client.py` | Connects to HiveMQ Cloud via Paho MQTT over TLS and routes incoming messages safely. |
| `backend/main.py` | Configures logging, validates config, initializes services, and starts the MQTT loop. |

---

## 5. Key Design Decisions for Academic Defense

1. **Hardware-Independent Core Logic:** `core/` never imports `machine` or `network`. This allows testing all irrigation and safety rules directly on a laptop using `pytest`.
2. **Fail-Safe Defaults:** Relays initialize OFF before Wi-Fi or MQTT starts, and invalid water-level readings report `water_available = False`.
3. **Autonomous Operation:** If the internet drops, the ESP32 continues local automatic irrigation safely.
4. **No Blocking Sleeps:** The main loop uses `elapsed_s()` with monotonic ticks and only yields for 200 ms per iteration, keeping MQTT polling and safety checks responsive.
5. **Single Source of Truth for Hardware State:** Flutter never writes `pump_running` directly to Firebase and assumes the pump started; the ESP32 confirms actual relay state via `command_result` and `telemetry`.
