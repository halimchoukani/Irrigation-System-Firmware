"""
config.py - Central configuration for the ESP32 Smart Irrigation firmware.

IMPORTANT:
- Hardware specifications marked with [ASSUMPTION] must be verified physically
  before connecting power or running the pump.
- Never commit real Wi-Fi or HiveMQ Cloud credentials to version control.
"""

# ---------------------------------------------------------------------------
# Device Identity
# ---------------------------------------------------------------------------
DEVICE_ID = "device01"

# ---------------------------------------------------------------------------
# Wi-Fi & BLE Provisioning Configuration
# Credentials are provisioned at runtime over BLE from the Flutter app and
# persisted in flash storage (never hardcoded in source files).
# ---------------------------------------------------------------------------
WIFI_CREDENTIALS_FILE = "wifi_credentials.json"
WIFI_CONNECT_TIMEOUT_S = 15
WIFI_RETRY_INTERVAL_S = 10

BLE_PROVISIONING_ENABLED = True
BLE_DEVICE_NAME = "SmartIrrigation-" + DEVICE_ID
BLE_CONNECT_TIMEOUT_S = 20
BLE_STOP_ON_CONNECT = True
BLE_FALLBACK_AFTER_ATTEMPTS = 3  # Re-enable BLE if saved Wi-Fi fails repeatedly

# ---------------------------------------------------------------------------
# HiveMQ Cloud MQTT Configuration (TLS on port 8883)
# ---------------------------------------------------------------------------
MQTT_BROKER = "YOUR_CLUSTER_ID.s1.eu.hivemq.cloud"
MQTT_PORT = 8883
MQTT_USERNAME = "YOUR_HIVEMQ_USERNAME"
MQTT_PASSWORD = "YOUR_HIVEMQ_PASSWORD"
MQTT_CLIENT_ID = "esp32-irrigation-" + DEVICE_ID
MQTT_KEEPALIVE_S = 60
MQTT_USE_TLS = True

# MQTT topic prefix matching docs/MQTT_PROTOCOL.md
MQTT_TOPIC_BASE = "irrigation/" + DEVICE_ID
TOPIC_TELEMETRY = MQTT_TOPIC_BASE + "/telemetry"
TOPIC_COMMANDS = MQTT_TOPIC_BASE + "/commands"
TOPIC_STATUS = MQTT_TOPIC_BASE + "/status"
TOPIC_COMMAND_RESULT = MQTT_TOPIC_BASE + "/command_result"
TOPIC_SETTINGS = MQTT_TOPIC_BASE + "/settings"  # Optional validated config updates

# Reconnection backoff bounds (seconds)
MQTT_RETRY_MIN_S = 2
MQTT_RETRY_MAX_S = 60

# ---------------------------------------------------------------------------
# GPIO Pin Mapping (ESP32)
# ADC1 pins (32, 33, 34, 35, 36, 39) are used for analog sensors because
# ADC2 conflicts with the ESP32 Wi-Fi driver.
# ---------------------------------------------------------------------------
PIN_SOIL_ADC = 34          # [ASSUMPTION] FC-28 AO pin connected to ADC1_CH6
PIN_WATER_LEVEL = 35       # [ASSUMPTION] Red water-level module (verify mode!)
PIN_PUMP_RELAY = 26        # [ASSUMPTION] 5V relay IN pin for water pump
PIN_FAN_RELAY = 27         # [ASSUMPTION] 3V relay IN pin for cooling/airflow fan
PIN_I2C_SDA = 21           # Standard ESP32 hardware I2C SDA
PIN_I2C_SCL = 22           # Standard ESP32 hardware I2C SCL

# ---------------------------------------------------------------------------
# Soil Moisture Sensor (FC-28, Analog Output)
# Formula: moisture = ((DRY_VALUE - raw) / (DRY_VALUE - WET_VALUE)) * 100
# Calibrate these values in dry soil and wet soil before field use.
# ---------------------------------------------------------------------------
SOIL_DRY_VALUE = 3200          # [ASSUMPTION] Raw 12-bit ADC value in dry soil
SOIL_WET_VALUE = 1200          # [ASSUMPTION] Raw 12-bit ADC value in wet soil
SOIL_SAMPLES = 10              # Number of readings averaged to reduce noise
SOIL_MIN_VALID_RAW = 50        # Readings below this suggest disconnected/shorted wire
SOIL_MAX_VALID_RAW = 4090      # Readings above this suggest open-circuit/saturated pin

# ---------------------------------------------------------------------------
# Water-Level Sensor (Red module - exact hardware variant unverified)
# Supported modes: "ANALOG", "DIGITAL", "FLOAT_SWITCH"
# ---------------------------------------------------------------------------
WATER_LEVEL_MODE = "ANALOG"          # [ASSUMPTION] Verify module type before use
WATER_LEVEL_MIN_RAW = 500            # [ASSUMPTION] Below this => tank considered EMPTY
WATER_LEVEL_SAMPLES = 5              # Averaging count in ANALOG mode
WATER_LEVEL_MIN_VALID_RAW = 0        # Lower sanity bound for analog sensor
WATER_LEVEL_MAX_VALID_RAW = 4095     # Upper sanity bound for analog sensor
WATER_LEVEL_ACTIVE_HIGH = True       # [ASSUMPTION] For DIGITAL/FLOAT_SWITCH: True if HIGH = water present
WATER_LEVEL_PULL = "PULL_UP"         # "PULL_UP", "PULL_DOWN", or None (for DIGITAL/FLOAT_SWITCH)

# ---------------------------------------------------------------------------
# Relay Modules (Verify active-HIGH vs active-LOW on the actual modules!)
# ---------------------------------------------------------------------------
PUMP_RELAY_ACTIVE_LOW = True   # [ASSUMPTION] Most relay boards energize on LOW
FAN_RELAY_ACTIVE_LOW = True    # [ASSUMPTION] Verify on the 3V relay module

# ---------------------------------------------------------------------------
# I2C LCD Configuration
# Set LCD_I2C_ADDR = None to auto-detect via I2C scan (e.g. 0x27 or 0x3F).
# ---------------------------------------------------------------------------
LCD_I2C_ADDR = None            # [ASSUMPTION] Auto-detected dynamically if None
LCD_I2C_FREQ = 100000          # 100 kHz standard I2C clock
LCD_ROWS = 2                   # [ASSUMPTION] 16x2 character LCD
LCD_COLS = 16

# ---------------------------------------------------------------------------
# Irrigation Control Thresholds (Hysteresis)
# ---------------------------------------------------------------------------
MOISTURE_START_THRESHOLD = 30  # Start automatic watering when moisture < 30%
MOISTURE_STOP_THRESHOLD = 50   # Stop automatic watering when moisture >= 50%

# ---------------------------------------------------------------------------
# Safety Limits (Enforced in both AUTO and MANUAL modes)
# ---------------------------------------------------------------------------
MAX_PUMP_DURATION_S = 15       # Max continuous pump run time per cycle (seconds)
COOLDOWN_DURATION_S = 60       # Minimum wait time after watering cycle (seconds)
MAX_DAILY_WATERING_S = 120     # Max cumulative pump runtime per 24h window (seconds)
MAX_SENSOR_ERRORS = 3          # Consecutive invalid reads before SENSOR_ERROR stop
ENABLE_WATCHDOG = True         # Enable ESP32 hardware WDT where supported
WATCHDOG_TIMEOUT_MS = 15000    # Hardware watchdog timeout (must exceed loop step)

# ---------------------------------------------------------------------------
# Timing Intervals (Non-blocking main loop)
# ---------------------------------------------------------------------------
LOOP_SLEEP_MS = 200            # Small yield inside main loop (never long blocking sleep)
SENSOR_READ_INTERVAL_S = 2     # How often sensors & control logic update
TELEMETRY_INTERVAL_S = 10      # How often MQTT telemetry is published
LCD_UPDATE_INTERVAL_S = 1      # How often LCD display refreshes

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOG_LEVEL = "INFO"             # "DEBUG", "INFO", "WARNING", "ERROR"
