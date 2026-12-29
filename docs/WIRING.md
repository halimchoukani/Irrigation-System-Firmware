# Hardware Wiring & Safety Guide

> **IMPORTANT:** Several hardware specifications are not yet physically verified. Every item marked **`[ASSUMPTION]`** below MUST be checked with a multimeter or datasheet before powering the water pump or connecting the battery.

---

## 1. Default GPIO Mapping (ESP32)

| Component | Signal / Pin | ESP32 GPIO | Status | Notes |
| --- | --- | --- | --- | --- |
| FC-28 Soil Moisture Sensor | `AO` (Analog Out) | **GPIO 34** | `[ASSUMPTION]` | ADC1_CH6 (input-only; safe to use with Wi-Fi) |
| Red Water-Level Module | `S` / `AO` / `DO` | **GPIO 35** | `[ASSUMPTION]` | ADC1_CH7 (verify analog vs digital vs float switch) |
| 5V Relay (Water Pump) | `IN` | **GPIO 26** | `[ASSUMPTION]` | Verify active-LOW vs active-HIGH & 3.3V trigger compatibility |
| 3V Relay #1 (Small Fan) | `IN` | **GPIO 27** | `[ASSUMPTION]` | Verify trigger polarity & coil current |
| 3V Relay #2 | Spare | — | Reserved | Not assigned yet |
| I2C LCD Display | `SDA` | **GPIO 21** | Standard | Hardware I2C0 SDA |
| I2C LCD Display | `SCL` | **GPIO 22** | Standard | Hardware I2C0 SCL |

> **Why GPIO 34 & 35 for analog sensors?** On the ESP32, **ADC2** shares hardware with Wi-Fi and stops working reliably when Wi-Fi is active. Always use **ADC1** pins (`32, 33, 34, 35, 36, 39`) for analog sensors.

---

## 2. Pre-Wiring Hardware Verification Checklist

Before connecting power:

1. **FC-28 Soil Moisture Sensor**
   - Powering at **3.3V** guarantees the `AO` output never exceeds ESP32's 3.3V ADC limit.
   - If powered at **5V**, add a voltage divider on `AO` so the voltage reaching GPIO 34 stays ≤ 3.3V.
   - Confirm you are using the **`AO`** pin (analog), NOT `DO`.

2. **Water-Level Sensor (Red Module)**
   - Inspect the PCB labels (`S`, `+`, `-` usually indicates an **analog** resistive sensor; `DO` indicates a **digital** comparator module; two wires without PCB usually indicate a **float switch**).
   - Set `WATER_LEVEL_MODE` in `firmware/config.py` to `"ANALOG"`, `"DIGITAL"`, or `"FLOAT_SWITCH"`.
   - Measure output voltage in air and in water to set `WATER_LEVEL_MIN_RAW` or `WATER_LEVEL_ACTIVE_HIGH`.

3. **5V Relay Module (Pump) & 3V Relay Modules (Fan)**
   - Check whether the relay energizes when `IN` is connected to **GND (active-LOW)** or **3.3V (active-HIGH)**.
   - Set `PUMP_RELAY_ACTIVE_LOW` and `FAN_RELAY_ACTIVE_LOW` in `firmware/config.py`.
   - Do not assume a 5V optocoupler relay board can be driven reliably by a 3.3V ESP32 GPIO without testing. Some boards require a transistor/MOSFET driver or jumper configuration (`JD-VCC`).

4. **Water Pump & Fan Power Supply**
   - Never power the water pump or fan from the ESP32's 3.3V or 5V pin.
   - Use a separate power supply sized for the pump's voltage and stall current, routed through the relay's `COM` and `NO` (Normally Open) contacts.
   - Using `NO` ensures the pump stays **OFF** if the relay loses power or the ESP32 reboots.

5. **Blue Lithium Battery**
   - Check its printed label / measure with a multimeter to determine exact nominal voltage (e.g., 3.7V 1S vs 7.4V 2S vs 11.1V 3S), capacity, and whether it has a built-in protection board (BMS).
   - Use an appropriate buck/boost regulator (e.g., 5V output for ESP32 VIN) and proper charging circuit. Never connect an unverified battery directly to the ESP32.

6. **I2C LCD Display**
   - Most PCF8574 LCD backpacks work best on 5V for contrast, which can pull SDA/SCL up toward 5V. Verify whether your backpack has pull-up resistors to 5V (a bidirectional I2C level shifter is recommended for ESP32 3.3V safety).
   - The firmware automatically scans the I2C bus and detects `0x27` or `0x3F`.

---

## 3. Common Ground Requirement

When using separate supplies for the ESP32 and relay logic, connect **GND together** (except on optically isolated relay inputs where the datasheet specifies otherwise).

---

## 4. FC-28 Soil Sensor Calibration Procedure

1. Upload the firmware and open the serial console (Thonny / `mpremote`).
2. Place the FC-28 probe in **completely dry soil** (or open air for a baseline). Wait for the reading to stabilize and record the raw ADC value as `SOIL_DRY_VALUE`.
3. Place the probe in **thoroughly wet soil** (watered pot). Wait for stabilization and record the raw ADC value as `SOIL_WET_VALUE`.
4. Update both values in `firmware/config.py`.

The firmware computes:

```text
moisture = ((DRY_VALUE - raw_value) / (DRY_VALUE - WET_VALUE)) * 100
```

Values are clamped to `[0, 100]`.

> **Note:** FC-28 resistive sensors corrode over time if powered continuously in wet soil, and this linear scaling is an **estimated percentage**, not scientifically calibrated volumetric water content.

---

## 5. Known Hardware Safety Limitations

- Resistive water-level sensors can give false readings due to mineral deposits, condensation, or corrosion.
- Mechanical relay contacts can stick closed if overloaded by inductive pump kickback (consider a flyback diode or RC snubber across the pump terminals).
- Always test the pump safety cutoff physically with an empty tank before leaving the system unattended.
