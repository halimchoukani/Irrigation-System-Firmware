"""
logger.py - Lightweight MicroPython-compatible logger.

Provides level filtering and consistent log formatting without requiring
CPython's full `logging` module.
"""

_LEVELS = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
}

_current_level = _LEVELS["INFO"]


def set_level(level_name):
    """Set the minimum log level ('DEBUG', 'INFO', 'WARNING', or 'ERROR')."""
    global _current_level
    name = str(level_name).upper()
    if name in _LEVELS:
        _current_level = _LEVELS[name]


def _log(level_name, tag, message):
    if _LEVELS[level_name] >= _current_level:
        print("[{}] [{}] {}".format(level_name, tag, message))


def debug(tag, message):
    """Log a debug message."""
    _log("DEBUG", tag, message)


def info(tag, message):
    """Log an informational message."""
    _log("INFO", tag, message)


def warning(tag, message):
    """Log a warning message."""
    _log("WARNING", tag, message)


def error(tag, message):
    """Log an error message."""
    _log("ERROR", tag, message)
