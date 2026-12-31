"""
lcd_controller.py - Minimal I2C LCD (PCF8574 HD44780) driver for MicroPython.

Features:
- Automatic I2C address discovery (commonly 0x27 or 0x3F).
- Flicker-free updates by only rewriting lines whose content changed.
- Graceful fallback when no LCD is connected so irrigation continues safely.
"""

import time

from utils.logger import info, warning


# HD44780 command constants
_LCD_CLR = 0x01
_LCD_ENTRY_MODE = 0x04
_LCD_ENTRY_INC = 0x02
_LCD_ON_CTRL = 0x08
_LCD_ON_DISPLAY = 0x04
_LCD_FUNCTION = 0x20
_LCD_FUNCTION_2LINES = 0x08
_LCD_SET_DDRAM = 0x80

# PCF8574 bit mapping (standard I2C backpack wiring)
_MASK_RS = 0x01
_MASK_RW = 0x02
_MASK_E = 0x04
_BACKLIGHT = 0x08


class LCDController:
    """Manages status display on an I2C character LCD (e.g., 16x2)."""

    def __init__(self, sda_pin=21, scl_pin=22, i2c_addr=None, freq=100000, rows=2, cols=16):
        """
        Initialize the I2C bus and LCD controller.

        If no LCD is found on the bus, the controller stays disabled and
        subsequent update calls become harmless no-ops.
        """
        self.rows = rows
        self.cols = cols
        self.address = i2c_addr
        self._i2c = None
        self._available = False
        self._last_lines = [""] * rows

        try:
            from machine import I2C, Pin  # type: ignore

            self._i2c = I2C(0, scl=Pin(scl_pin), sda=Pin(sda_pin), freq=freq)
            devices = self._i2c.scan()
            if not devices:
                warning("LCD", "No I2C devices found on SDA={}, SCL={}.".format(sda_pin, scl_pin))
                return

            if self.address is None:
                # Prefer common LCD backpack addresses if multiple I2C devices exist.
                for candidate in (0x27, 0x3F):
                    if candidate in devices:
                        self.address = candidate
                        break
                if self.address is None:
                    self.address = devices[0]
            elif self.address not in devices:
                warning(
                    "LCD",
                    "Configured address {} not found (scanned: {}).".format(
                        hex(self.address), [hex(d) for d in devices]
                    ),
                )
                return

            self._init_display()
            self._available = True
            info("LCD", "Initialized LCD ({}x{}) at I2C address {}.".format(cols, rows, hex(self.address)))
        except Exception as exc:
            warning("LCD", "LCD initialization failed, continuing without display: {}".format(exc))
            self._available = False

    def is_available(self):
        """Return True if an I2C LCD was detected and initialized."""
        return self._available

    def _write_nibble(self, nibble, mode=0):
        byte = (nibble & 0xF0) | mode | _BACKLIGHT
        self._i2c.writeto(self.address, bytes([byte | _MASK_E]))
        self._sleep_us(1)
        self._i2c.writeto(self.address, bytes([byte & ~_MASK_E]))
        self._sleep_us(50)

    def _send_byte(self, data, mode=0):
        self._write_nibble(data & 0xF0, mode)
        self._write_nibble((data << 4) & 0xF0, mode)

    def _send_command(self, cmd):
        self._send_byte(cmd, 0)

    def _send_char(self, char_code):
        self._send_byte(char_code, _MASK_RS)

    @staticmethod
    def _sleep_us(us):
        if hasattr(time, "sleep_us"):
            time.sleep_us(us)
        else:
            time.sleep(us / 1000000.0)

    def _init_display(self):
        """Standard HD44780 4-bit initialization sequence."""
        time.sleep(0.05)
        self._write_nibble(0x30)
        time.sleep(0.005)
        self._write_nibble(0x30)
        self._sleep_us(150)
        self._write_nibble(0x30)
        self._write_nibble(0x20)  # Switch to 4-bit mode

        self._send_command(_LCD_FUNCTION | _LCD_FUNCTION_2LINES)
        self._send_command(_LCD_ON_CTRL | _LCD_ON_DISPLAY)
        self._send_command(_LCD_CLR)
        time.sleep(0.002)
        self._send_command(_LCD_ENTRY_MODE | _LCD_ENTRY_INC)

    def _set_cursor(self, row, col):
        row_offsets = (0x00, 0x40, 0x14, 0x54)
        if row >= len(row_offsets):
            row = 0
        self._send_command(_LCD_SET_DDRAM | (col + row_offsets[row]))

    def write_line(self, row, text):
        """
        Write a padded/truncated string to a single LCD row only if changed.

        This avoids full-screen clears and eliminates flicker.
        """
        if not self._available or row < 0 or row >= self.rows:
            return

        formatted = str(text)[: self.cols]
        if len(formatted) < self.cols:
            formatted = formatted + (" " * (self.cols - len(formatted)))

        if self._last_lines[row] == formatted:
            return

        try:
            self._set_cursor(row, 0)
            for ch in formatted:
                self._send_char(ord(ch))
            self._last_lines[row] = formatted
        except Exception as exc:
            warning("LCD", "Write error on row {}: {}".format(row, exc))

    def update_status(self, moisture, water_available, pump_running, mode):
        """
        Display the compact irrigation status on a 16x2 LCD.

        Example output:
            M:25%  W:OK
            P:OFF  MOD:AUTO
        """
        if not self._available:
            return

        moisture_str = "--" if moisture is None else "{}%".format(int(round(moisture)))
        water_str = "OK" if water_available else "NO"
        pump_str = "ON" if pump_running else "OFF"
        mode_str = str(mode)[:4].upper()

        line0 = "M:{:<4} W:{}".format(moisture_str, water_str)
        line1 = "P:{:<3} MOD:{}".format(pump_str, mode_str)

        self.write_line(0, line0)
        if self.rows > 1:
            self.write_line(1, line1)
