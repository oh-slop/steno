"""This plugin's options in the SVG Layout Display's settings dialog (Cmd+S).

The display builds its dialog, and loads and saves its settings, from tables
in its layout_config module; the options are added to those tables.
"""

from plover import log

SECTION = "Georgi Incremental"
SHOW_HINTS = "georgi_hints"
OPEN_ON_STARTUP = "georgi_open_on_startup"
LABELS = {SHOW_HINTS: "Show Hints", OPEN_ON_STARTUP: "Open on Startup"}


def add_options():
    """Add the options, all off by default.

    This must run before the display window is created, or it won't load
    their saved values.
    """
    try:
        from plover_svg_layout_display import layout_config as lc
    except ImportError:
        return
    try:
        # Look everything up first: another version of the display may lack
        # some of it, and must be left as it was, without the options.
        items, types, names, order, config = (
            lc.CONFIG_ITEMS, lc.CONFIG_TYPES, lc.CONFIG_NAMES,
            lc.CONFIG_ORDER, lc.LayoutConfig)
        if SHOW_HINTS in items:
            return
        order.append(SECTION)
        for option, label in LABELS.items():
            setattr(config, option, False)  # for configs that already exist
            types[option] = bool
            names[option] = label
            order.append(option)
            items[option] = False
    except Exception:
        log.warning("cannot add options to the SVG Layout Display", exc_info=True)


def enabled(tool, option):
    """Whether an open display window has the option on."""
    return bool(getattr(getattr(tool, "config", None), option, False))


def saved(tool_class, option):
    """Whether the option is on in the settings saved for a display."""
    from PySide6.QtCore import QSettings

    return QSettings().value("%s/%s" % (tool_class.ROLE, option), False, type=bool)
