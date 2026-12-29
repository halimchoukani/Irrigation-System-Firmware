# Installation & Setup Guide

---

## 1. ESP32 MicroPython Setup

1. **Install Python tools** on your computer (`esptool` and `mpremote`, or use Thonny IDE).
2. **Download MicroPython firmware** for ESP32 from https://micropython.org/download/ESP32_GENERIC/
3. **Erase flash & flash MicroPython** (replace `COM3` with your serial port):
   ```bash
   esptool.py --chip esp32 --port COM3 erase_flash
   esptool.py --chip esp32 --port COM3 --baud 460800 write_flash -z 0x1000 ESP32_GENERIC-xxxx.bin
   ```
4. **Verify `umqtt.simple` is available.** On MicroPython REPL:
   ```python
   import umqtt.simple
   ```
   If missing, install it with:
   ```bash
   mpremote mip install umqtt.simple
   ```
5. **Configure `firmware/config.py`** locally with:
   - Your Wi-Fi `WIFI_SSID` and `WIFI_PASSWORD`
   - Your HiveMQ Cloud `MQTT_BROKER`, `MQTT_USERNAME`, and `MQTT_PASSWORD`
   - Verified hardware settings (`WATER_LEVEL_MODE`, `PUMP_RELAY_ACTIVE_LOW`, `FAN_RELAY_ACTIVE_LOW`, `SOIL_DRY_VALUE`, `SOIL_WET_VALUE`)
6. **Upload the `firmware/` contents to the root of the ESP32 filesystem** (preserving folders `core/`, `hardware/`, `communication/`, `utils/`):
   ```bash
   mpremote connect COM3 cp -r firmware/* :
   ```
   (Or use Thonny: open each file/folder and *Save to MicroPython device*.)
7. Reset the ESP32 and watch the serial logs to confirm relays start OFF, LCD initializes, sensors read cleanly, and MQTT connects.

---

## 2. HiveMQ Cloud Configuration

1. Create a free cluster at https://console.hivemq.cloud/
2. Copy your **Cluster URL** (e.g., `xxxx.s1.eu.hivemq.cloud`) and note port **8883** (TLS).
3. Go to **Access Management** and create credentials:
   - One account for the ESP32 (`publish` + `subscribe`).
   - One account for the Python backend (`subscribe`).
   - One account for your Flutter app (`publish` commands + `subscribe` telemetry/status/results).
4. Enter the credentials into `firmware/config.py` (ESP32) and `backend/.env` (backend). Never commit them to Git.

---

## 3. Firebase Realtime Database Configuration

1. Create a project in the [Firebase Console](https://console.firebase.google.com/).
2. Enable **Realtime Database** and copy the database URL (e.g., `https://your-project-default-rtdb.firebaseio.com/`).
3. Apply the security rules from [FIREBASE_STRUCTURE.md](FIREBASE_STRUCTURE.md).
4. Go to **Project Settings → Service accounts → Generate new private key** and save the JSON as `backend/serviceAccountKey.json` (this filename is ignored by `.gitignore`).

---

## 4. Running the Python Backend

```bash
cd smart-irrigation/backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Linux/macOS: cp .env.example .env
```

Edit `.env` with your HiveMQ Cloud and Firebase settings, then run:

```bash
python main.py
```

---

## 5. Testing Strategy

| Type | Command / Method | Hardware Required? |
| --- | --- | --- |
| **Unit tests** | `pytest -v` (from `smart-irrigation/`) | No (all hardware mocked) |
| **Integration test (MQTT ↔ Backend ↔ Firebase)** | Publish sample JSON to `irrigation/device01/telemetry` via HiveMQ Web Client and verify Firebase updates | No ESP32 required |
| **Physical hardware test** | Run on real ESP32 with sensors, relays, LCD, and water tank (test dry-run cutoff first!) | Yes |
