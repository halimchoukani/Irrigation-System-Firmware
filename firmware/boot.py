"""
boot.py - ESP32 MicroPython startup script.

Runs automatically before main.py on every boot or reset.
Keeps startup lightweight and puts the system in a clean state.
"""

import gc


# Free any unused memory early on resource-constrained ESP32 hardware.
gc.collect()

# Disable verbose vendor OS debug logs if supported by the MicroPython build.
try:
    import esp  # type: ignore
    esp.osdebug(None)
except ImportError:
    pass
