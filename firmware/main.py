"""
main.py - ESP32 Smart Irrigation firmware entry point.

Wires together the hardware drivers, safety manager, irrigation state machine,
LCD display, Wi-Fi manager, and HiveMQ Cloud MQTT client inside a non-blocking
main loop.

Key safety guarantees:
- Both relays initialize OFF before any network activity begins.
- Autonomous local irrigation continues even when Wi-Fi or MQTT disconnects.
- Any unrecoverable exception shuts down the pump safely.
"""

import time

import config
from communication.ble_provisioning import BLEProvisioningManager
from communication.mqtt_manager import MQTTManager
from communication.wifi_credentials import WiFiCredentialStore
from communication.wifi_manager import WiFiManager
from core.irrigation_controller import IrrigationController
from core.safety_manager import SafetyManager
from core.system_manager import SystemManager
from hardware.fan_controller import FanController
from hardware.lcd_controller import LCDController
from hardware.pump_controller import PumpController
from hardware.relay_controller import RelayController
from hardware.soil_sensor import SoilSensor
from hardware.water_level_sensor import WaterLevelSensor
from utils.helpers import elapsed_s, now_ms
from utils.logger import error, info, set_level, warning


def _create_watchdog():
    """Enable the ESP32 hardware watchdog timer if configured and supported."""
    if not config.ENABLE_WATCHDOG:
        return None
    try:
        from machine import WDT  # type: ignore

        wdt = WDT(timeout=config.WATCHDOG_TIMEOUT_MS)
        info("WDT", "Hardware watchdog enabled ({} ms).".format(config.WATCHDOG_TIMEOUT_MS))
        return wdt
    except Exception as exc:
        warning("WDT", "Watchdog not enabled: {}".format(exc))
        return None


def build_system():
    """Instantiate and connect all hardware, core logic, and network modules."""
    # 1. Initialize relays FIRST so actuators are guaranteed OFF at startup.
    pump_relay = RelayController(
        pin=config.PIN_PUMP_RELAY,
        active_low=config.PUMP_RELAY_ACTIVE_LOW,
        name="pump_relay",
    )
    fan_relay = RelayController(
        pin=config.PIN_FAN_RELAY,
        active_low=config.FAN_RELAY_ACTIVE_LOW,
        name="fan_relay",
    )

    pump = PumpController(pump_relay)
    fan = FanController(fan_relay)

    # 2. Initialize sensors and optional I2C LCD display.
    soil_sensor = SoilSensor(
        pin=config.PIN_SOIL_ADC,
        dry_value=config.SOIL_DRY_VALUE,
        wet_value=config.SOIL_WET_VALUE,
        samples=config.SOIL_SAMPLES,
        min_valid_raw=config.SOIL_MIN_VALID_RAW,
        max_valid_raw=config.SOIL_MAX_VALID_RAW,
    )
    water_sensor = WaterLevelSensor(
        pin=config.PIN_WATER_LEVEL,
        mode=config.WATER_LEVEL_MODE,
        min_raw=config.WATER_LEVEL_MIN_RAW,
        samples=config.WATER_LEVEL_SAMPLES,
        min_valid_raw=config.WATER_LEVEL_MIN_VALID_RAW,
        max_valid_raw=config.WATER_LEVEL_MAX_VALID_RAW,
        active_high=config.WATER_LEVEL_ACTIVE_HIGH,
        pull=config.WATER_LEVEL_PULL,
    )
    lcd = LCDController(
        sda_pin=config.PIN_I2C_SDA,
        scl_pin=config.PIN_I2C_SCL,
        i2c_addr=config.LCD_I2C_ADDR,
        freq=config.LCD_I2C_FREQ,
        rows=config.LCD_ROWS,
        cols=config.LCD_COLS,
    )

    # 3. Initialize core safety and irrigation state machine.
    safety = SafetyManager(
        max_pump_duration_s=config.MAX_PUMP_DURATION_S,
        max_daily_watering_s=config.MAX_DAILY_WATERING_S,
        max_sensor_errors=config.MAX_SENSOR_ERRORS,
    )
    irrigation = IrrigationController(
        pump=pump,
        safety_manager=safety,
        start_threshold=config.MOISTURE_START_THRESHOLD,
        stop_threshold=config.MOISTURE_STOP_THRESHOLD,
        cooldown_s=config.COOLDOWN_DURATION_S,
    )

    system = SystemManager(
        device_id=config.DEVICE_ID,
        soil_sensor=soil_sensor,
        water_sensor=water_sensor,
        pump=pump,
        fan=fan,
        irrigation_controller=irrigation,
        lcd=lcd,
    )

    # 4. Initialize network communication and BLE Wi-Fi provisioning.
    cred_store = WiFiCredentialStore(filepath=config.WIFI_CREDENTIALS_FILE)
    wifi = WiFiManager(
        connect_timeout_s=config.WIFI_CONNECT_TIMEOUT_S,
        retry_interval_s=config.WIFI_RETRY_INTERVAL_S,
        credential_store=cred_store,
    )
    ble = BLEProvisioningManager(
        wifi_manager=wifi,
        device_name=config.BLE_DEVICE_NAME,
        connect_timeout_s=config.BLE_CONNECT_TIMEOUT_S,
        stop_on_connect=config.BLE_STOP_ON_CONNECT,
    )
    mqtt = MQTTManager(
        device_id=config.DEVICE_ID,
        broker=config.MQTT_BROKER,
        port=config.MQTT_PORT,
        username=config.MQTT_USERNAME,
        password=config.MQTT_PASSWORD,
        client_id=config.MQTT_CLIENT_ID,
        topic_telemetry=config.TOPIC_TELEMETRY,
        topic_commands=config.TOPIC_COMMANDS,
        topic_status=config.TOPIC_STATUS,
        topic_command_result=config.TOPIC_COMMAND_RESULT,
        topic_settings=config.TOPIC_SETTINGS,
        keepalive=config.MQTT_KEEPALIVE_S,
        use_tls=config.MQTT_USE_TLS,
        retry_min_s=config.MQTT_RETRY_MIN_S,
        retry_max_s=config.MQTT_RETRY_MAX_S,
        on_command=system.handle_command,
        on_settings=system.handle_settings_update,
    )

    return system, wifi, mqtt, ble


def main():
    """Start the non-blocking irrigation control loop."""
    set_level(config.LOG_LEVEL)
    info("MAIN", "Starting Smart Irrigation firmware ({})".format(config.DEVICE_ID))

    system, wifi, mqtt, ble = build_system()
    wdt = _create_watchdog()
    ntp_synced = False

    if config.BLE_PROVISIONING_ENABLED and not wifi.has_credentials():
        ble.start()

    last_sensor_ms = None
    last_telemetry_ms = None
    last_lcd_ms = None

    try:
        while True:
            current_ms = now_ms()

            # Feed hardware watchdog on every healthy loop iteration.
            if wdt is not None:
                wdt.feed()

            # 1. Read sensors and execute local irrigation logic on schedule.
            if last_sensor_ms is None or elapsed_s(last_sensor_ms, current_ms) >= config.SENSOR_READ_INTERVAL_S:
                last_sensor_ms = current_ms
                event = system.step_sensors_and_control()
                # Publish immediately when a notable irrigation event happens.
                if event and mqtt.is_connected():
                    mqtt.publish_telemetry(system.build_telemetry())

            # 2. Refresh LCD without flickering.
            if last_lcd_ms is None or elapsed_s(last_lcd_ms, current_ms) >= config.LCD_UPDATE_INTERVAL_S:
                last_lcd_ms = current_ms
                system.update_display()

            # 3. Maintain BLE provisioning, Wi-Fi, and MQTT without blocking local safety.
            if config.BLE_PROVISIONING_ENABLED:
                if (
                    not wifi.is_connected()
                    and not ble.is_active()
                    and (
                        not wifi.has_credentials()
                        or wifi.failed_attempts >= config.BLE_FALLBACK_AFTER_ATTEMPTS
                    )
                ):
                    ble.start()
                ble.step()

            if wifi.ensure_connected():
                if not ntp_synced:
                    ntp_synced = wifi.sync_time_ntp()
                if mqtt.connect():
                    mqtt.check_messages()

            # 4. Publish periodic telemetry when connected.
            if mqtt.is_connected() and (
                last_telemetry_ms is None
                or elapsed_s(last_telemetry_ms, current_ms) >= config.TELEMETRY_INTERVAL_S
            ):
                last_telemetry_ms = current_ms
                mqtt.publish_telemetry(system.build_telemetry())

            # Small yield keeps CPU responsive and avoids long blocking sleeps.
            if hasattr(time, "sleep_ms"):
                time.sleep_ms(config.LOOP_SLEEP_MS)
            else:
                time.sleep(config.LOOP_SLEEP_MS / 1000.0)

    except KeyboardInterrupt:
        info("MAIN", "Shutdown requested by user.")
    except Exception as exc:
        error("MAIN", "Unrecoverable system error: {}".format(exc))
    finally:
        system.shutdown_safe()
        ble.stop()
        mqtt.disconnect()


if __name__ == "__main__":
    main()
