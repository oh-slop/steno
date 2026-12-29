"""Live preview of partial chords in open stroke display tools.

Partial chords never reach the engine, so the paper tape, the stroke log
and plugins listening to the engine's `stroked` signal see only final
strokes. Display tools listed in DISPLAY_TOOLS are instead called
directly with each partial chord, on the GUI thread.

When the chord is released, the SVG Layout Display keeps showing the
final stroke with its pressed keys dimmed: their outlines and letters
fade RELEASED_FADE of the way toward the look of unpressed keys, and the
key fill stays. The next partial chord brings back full colour, so bright
keys mean keys are down.
"""

import re
import sys

from plover import log

# Class name of each tool window to update, and the method taking a Stroke.
DISPLAY_TOOLS = {
    "SVGLayoutDisplayTool": "on_stroke",  # plover-svg-layout-display
}

# How far released keys' outlines and letters fade toward unpressed keys:
# 0 keeps them as pressed, 1 makes them as faint as unpressed outlines.
RELEASED_FADE = 0.75

UNPRESSED_SUFFIX = "_n"  # SVG Layout Display's id for a key's unpressed look


# --- dimming SVG key groups -------------------------------------------------

def _get(element, name):
    """An SVG presentation property, from the attribute or the style."""
    style = element.get("style")
    if style:
        m = re.search(r"(?:^|;)\s*%s\s*:\s*([^;]+)" % re.escape(name), style)
        if m:
            return m.group(1).strip()
    return element.get(name)


def _set(element, name, value):
    style = element.get("style")
    if style and re.search(r"(?:^|;)\s*%s\s*:" % re.escape(name), style):
        style = re.sub(r"((?:^|;)\s*%s\s*:)\s*[^;]+" % re.escape(name),
                       lambda m: m.group(1) + value, style)
        element.set("style", style)
    else:
        element.set(name, value)


def _opacity(element, name):
    try:
        return float(_get(element, name) or 1)
    except ValueError:
        return 1.0


def _unpressed_look(unpressed):
    """(outline colour, outline opacity) of an unpressed key's SVG group."""
    for element in unpressed.iter():
        stroke = _get(element, "stroke")
        if stroke and stroke != "none":
            return stroke.lower(), _opacity(element, "stroke-opacity")
    return None, 1.0


def dim_group(pressed_svg, unpressed_svg, fade=RELEASED_FADE):
    """Return a pressed key's SVG group with outline and letters faded.

    Outlines (strokes) and letters (anything filled with the outline
    colour) move `fade` of the way from their opacity to the unpressed
    outline's; other fills are left alone.
    """
    import lxml.etree as ET

    pressed = ET.fromstring(pressed_svg)
    colour, target = _unpressed_look(ET.fromstring(unpressed_svg))
    if colour is None:
        return pressed_svg

    def faded(opacity):
        return "%.3g" % (opacity + (target - opacity) * fade)

    for element in pressed.iter():
        if not isinstance(element.tag, str):
            continue  # comments
        stroke = _get(element, "stroke")
        if stroke and stroke != "none":
            _set(element, "stroke-opacity", faded(_opacity(element, "stroke-opacity")))
        fill = _get(element, "fill")
        if fill and fill.lower() == colour:
            _set(element, "fill-opacity", faded(_opacity(element, "fill-opacity")))
    return ET.tostring(pressed).decode()


def dimmed_groups(group_svgs):
    """Dimmed SVG of every key group in `group_svgs` that has an unpressed look."""
    dimmed = {}
    for gid, svg in group_svgs.items():
        unpressed = group_svgs.get(gid + UNPRESSED_SUFFIX)
        if unpressed is None:
            continue
        try:
            dimmed[gid] = dim_group(svg, unpressed)
        except Exception:
            log.debug("cannot dim SVG group %s", gid, exc_info=True)
    return dimmed


# --- SVG Layout Display -------------------------------------------------------

class ReleasedLook:
    """Draws an SVG Layout Display's keys dimmed while the chord is released.

    Wraps the layout widget's update_groups, so the final stroke the engine
    sends after the release is drawn dimmed too, whichever arrives first.
    """

    def __init__(self, svg_widget):
        self._widget = svg_widget
        self._update_groups = svg_widget.update_groups
        self._groups = None
        self._dimmed = (None, {})
        self.released = False
        svg_widget.update_groups = self.update_groups

    @classmethod
    def of(cls, tool):
        svg_widget = tool.svg_widget
        look = getattr(svg_widget, "_georgi_released_look", None)
        if look is None:
            look = svg_widget._georgi_released_look = cls(svg_widget)
        return look

    def set_released(self, released):
        if released == self.released:
            return
        self.released = released
        if self._groups is not None:
            self.update_groups(self._groups)

    def update_groups(self, group_ids):
        self._groups = list(group_ids)
        widget = self._widget
        if not self.released or widget.is_invalid:
            return self._update_groups(group_ids)
        from PySide6.QtCore import QByteArray
        from plover_svg_layout_display.svg_parser import SVG_TEMPLATE

        parser = widget.svg_parser
        groups = parser.group_svgs
        if self._dimmed[0] is not groups:  # A new layout was loaded.
            self._dimmed = (groups, dimmed_groups(groups))
        dimmed = self._dimmed[1]
        content = "\n".join(dimmed.get(i, groups[i]) for i in group_ids if i in groups)
        svg = SVG_TEMPLATE.format(header=parser.svg_attribs, content=content)
        widget.load(QByteArray(svg.encode("utf-8")))
        widget.update()


def remove_drop_shadow(widget):
    """Turn off the macOS drop shadow of a see-through tool window.

    macOS draws a window's shadow under its translucent pixels too, which
    greys out the display's faint unpressed keys (a 20% lavender fill
    comes out as if over a background about 13% darker). Changing window
    flags recreates the native window, so it is shown again where it was.
    """
    from PySide6.QtCore import Qt

    flag = Qt.WindowType.NoDropShadowWindowHint
    if widget.windowFlags() & flag:
        return
    geometry = widget.geometry()
    widget.setWindowFlag(flag, True)
    widget.setGeometry(geometry)
    widget.show()


def toggle_dialog(main_window, name):
    """Close Plover's tool `name` if it is showing, else open it."""
    dialog = main_window._active_dialogs.get(name)
    if dialog is not None and dialog.isVisible():
        dialog.close()  # Saves its state; Plover then forgets the window.
    else:
        main_window._activate_dialog(name)


def make_display_tools_toggle(main_window):
    """Make the display tools' menu items (and toolbar buttons) toggle them.

    Plover's tool actions only open or raise a tool window; a frameless
    display has no other way to close. Returns the tool names rewired.
    """
    from PySide6.QtWidgets import QMenu

    rewired = []
    for name, tool in getattr(main_window, "_dialog_class", {}).items():
        if not isinstance(tool, type) or tool.__name__ not in DISPLAY_TOOLS:
            continue
        # The Tools menu item; its toolbar button just triggers it. The
        # toolbar's show/hide menu has same-named checkable items: skip those.
        actions = [
            action
            for menu in main_window.findChildren(QMenu)
            for action in menu.actions()
            if action.text() == tool.TITLE and not action.isCheckable()
        ]
        for action in actions:
            action.triggered.disconnect()
            action.triggered.connect(
                lambda checked=False, name=name: toggle_dialog(main_window, name))
        if actions:
            rewired.append(name)
    return rewired


def find_main_window(widgets):
    for widget in widgets:
        if hasattr(widget, "_activate_dialog") and hasattr(widget, "_dialog_class"):
            return widget
    return None


def is_display_tool(widget):
    return type(widget).__name__ in DISPLAY_TOOLS


def show_in_tools(stroke, widgets):
    """Update each visible display tool among `widgets`.

    `stroke` is a Stroke to show, or None when the chord was released: the
    tool then keeps the final stroke the engine sends it, dimmed.
    """
    for widget in widgets:
        method = DISPLAY_TOOLS.get(type(widget).__name__)
        if method is None or not widget.isVisible():
            continue
        try:
            if widget.windowOpacity() != 1.0:
                widget.setWindowOpacity(1.0)  # dimmed by an earlier version
            look = ReleasedLook.of(widget)
            look.set_released(stroke is None)
            if stroke is not None:
                getattr(widget, method)(stroke)
        except Exception:
            log.error("live preview failed in %s", type(widget).__name__, exc_info=True)


_gui_setup = None


def make_preview():
    """Return a callable updating display tools, or None without a GUI.

    Call it with a Stroke to show a partial chord, or with None when the
    chord is released. It may be used from any thread: it posts a Qt event
    to an object living on the GUI thread, which then updates the tools.
    """
    try:
        from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return None
    app = QCoreApplication.instance()
    if not isinstance(app, QApplication):
        return None

    event_type = QEvent.Type(QEvent.registerEventType())

    class StrokeEvent(QEvent):
        def __init__(self, stroke):
            super().__init__(event_type)
            self.stroke = stroke

    class LivePreview(QObject):
        def event(self, event):
            if event.type() == event_type:
                show_in_tools(event.stroke, QApplication.topLevelWidgets())
                return True
            return super().event(event)

    class GuiSetup(QObject):
        """Once per Plover run, on the GUI thread: make the display tools'
        menu items toggle them, and (on macOS) remove the display windows'
        drop shadow as soon as they show."""

        def event(self, event):
            if event.type() == install_type:
                self.setup_toggle()
                if sys.platform == "darwin":
                    app.installEventFilter(self)
                    for widget in QApplication.topLevelWidgets():
                        if is_display_tool(widget) and widget.isVisible():
                            self.remove_later(widget)
                return True
            return super().event(event)

        def setup_toggle(self, tries=20):
            main_window = find_main_window(QApplication.topLevelWidgets())
            if main_window is None:
                if tries:  # The main window may not be up yet.
                    QTimer.singleShot(500, lambda: self.setup_toggle(tries - 1))
                return
            try:
                make_display_tools_toggle(main_window)
            except Exception:
                log.error("cannot make the display tools toggle", exc_info=True)

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Show and is_display_tool(watched):
                self.remove_later(watched)
            return False

        def remove_later(self, widget):
            # Not from inside the Show event: recreating the window there
            # would show it again recursively.
            def remove():
                try:
                    remove_drop_shadow(widget)
                except Exception:
                    log.error("cannot remove the shadow of %s", type(widget).__name__,
                              exc_info=True)

            QTimer.singleShot(0, remove)

    receiver = LivePreview()
    receiver.moveToThread(app.thread())
    global _gui_setup
    if _gui_setup is None:
        # One per Plover run, however many times the machine is recreated.
        install_type = QEvent.Type(QEvent.registerEventType())
        _gui_setup = GuiSetup()
        _gui_setup.moveToThread(app.thread())
        QCoreApplication.postEvent(_gui_setup, QEvent(install_type))

    def show(stroke):
        QCoreApplication.postEvent(receiver, StrokeEvent(stroke))

    return show
