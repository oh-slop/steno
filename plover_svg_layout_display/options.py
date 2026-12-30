"""The live display's options: see layout_config.py, where they are declared."""

# The names under which they are saved; from when a machine plugin added them.
SHOW_HINTS = "georgi_hints"
OPEN_ON_STARTUP = "georgi_open_on_startup"


def enabled(tool, option):
    """Whether an open display window has the option on."""
    return bool(getattr(getattr(tool, "config", None), option, False))


def saved(tool_class, option):
    """Whether the option is on in the settings saved for a display."""
    from PySide6.QtCore import QSettings

    return QSettings().value("%s/%s" % (tool_class.ROLE, option), False, type=bool)
