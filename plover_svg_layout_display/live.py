"""Live preview of partial chords in open stroke display tools.

A machine plugin that knows which keys are down calls make_preview() and
feeds the result; see its docstring.

Partial chords never reach the engine, so the paper tape, the stroke log
and plugins listening to the engine's `stroked` signal see only final
strokes. Display tools listed in DISPLAY_TOOLS are instead called
directly with each partial chord, on the GUI thread.

When the chord is released, the SVG Layout Display keeps showing the
final stroke with its pressed keys dimmed: their outlines and letters
fade RELEASED_FADE of the way toward the look of unpressed keys, and the
key fill stays. The next partial chord brings back full colour, so bright
keys mean keys are down.

With hints turned on in the display's settings, the keys to press next and
wrongly pressed keys get colours of their own; see hints.py.
"""

import re
import sys
from concurrent.futures import Future

from plover import log

from plover_svg_layout_display import hints, options
from plover_svg_layout_display.hint_feed import feed
from plover_svg_layout_display.hint_server import HintServer

# Class name of each tool window to update, and the method taking a Stroke.
DISPLAY_TOOLS = {
    "SVGLayoutDisplayTool": "on_stroke",  # plover-svg-layout-display
}

# How far released keys' outlines and letters fade toward unpressed keys:
# 0 keeps them as pressed, 1 makes them as faint as unpressed outlines.
RELEASED_FADE = 0.75

# The same for hinted keys and for wrong keys, while pressed and once
# released. With unpressed outlines at 20%, 0.875 gives 30% opacity, 0.25
# gives 80% and 0.75 gives 40%.
HINT_FADE = 0.875
HINT_FILL_OPACITY = 0.25  # the other looks keep the pressed fill
ERR_FADE = 0.25
ERRED_FADE = RELEASED_FADE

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


def dim_group(pressed_svg, unpressed_svg, fade=RELEASED_FADE, fill_opacity=None):
    """Return a pressed key's SVG group with outline and letters faded.

    Outlines (strokes) and letters (anything filled with the outline
    colour) move `fade` of the way from their opacity to the unpressed
    outline's; other fills get `fill_opacity`, or are left alone if None.
    """
    import lxml.etree as ET

    pressed = ET.fromstring(pressed_svg)
    colour, target = _unpressed_look(ET.fromstring(unpressed_svg))
    if colour is None:
        return pressed_svg

    def faded(opacity):
        return "%.3g" % max(0, opacity + (target - opacity) * fade)

    for element in pressed.iter():
        if not isinstance(element.tag, str):
            continue  # comments
        stroke = _get(element, "stroke")
        if stroke and stroke != "none":
            _set(element, "stroke-opacity", faded(_opacity(element, "stroke-opacity")))
        fill = _get(element, "fill")
        if fill and fill.lower() == colour:
            _set(element, "fill-opacity", faded(_opacity(element, "fill-opacity")))
        elif fill and fill != "none" and fill_opacity is not None:
            _set(element, "fill-opacity", "%.3g" % fill_opacity)
    return ET.tostring(pressed).decode()


def recolour_group(svg, hue):
    """Return a key's SVG group with every colour turned to an OKLCH hue."""
    import lxml.etree as ET

    root = ET.fromstring(svg)
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue  # comments
        for name in ("fill", "stroke"):
            colour = _get(element, name)
            if colour:
                _set(element, name, hints.with_hue(colour, hue))
    return ET.tostring(root).decode()


# Looks of a key besides the layout's own: (fade, fill opacity or None to
# keep, OKLCH hue or None to keep).
LOOKS = {
    "released": (RELEASED_FADE, None, None),
    "again": (RELEASED_FADE, None, hints.AGAIN_HUE),  # released, and hinted
    "hint": (HINT_FADE, HINT_FILL_OPACITY, hints.HINT_HUE),
    "err": (ERR_FADE, None, hints.ERR_HUE),
    "erred": (ERRED_FADE, None, hints.ERR_HUE),
}


def styled_groups(group_svgs, look):
    """SVG in `look` of every key group that has an unpressed look."""
    fade, fill_opacity, hue = LOOKS[look]
    styled = {}
    for gid, svg in group_svgs.items():
        unpressed = group_svgs.get(gid + UNPRESSED_SUFFIX)
        if unpressed is None:
            continue
        try:
            svg = dim_group(svg, unpressed, fade, fill_opacity)
            styled[gid] = svg if hue is None else recolour_group(svg, hue)
        except Exception:
            log.debug("cannot draw SVG group %s as %s", gid, look, exc_info=True)
    return styled


# --- SVG Layout Display -------------------------------------------------------

class KeyLooks:
    """Draws an SVG Layout Display's released, hinted and wrong keys.

    Wraps the layout widget's update_groups, so the final stroke the engine
    sends after the release is drawn the same way, whichever arrives first.
    """

    def __init__(self, tool):
        self._tool = tool
        self._widget = tool.svg_widget
        self._update_groups = self._widget.update_groups
        self._groups = None
        self._styled = (None, {})
        self.released = False
        self.hints = hints.HintState()
        self._widget.update_groups = self.update_groups

    @classmethod
    def of(cls, tool):
        looks = getattr(tool.svg_widget, "_georgi_key_looks", None)
        if looks is None:
            looks = tool.svg_widget._georgi_key_looks = cls(tool)
        return looks

    def press(self):
        """A partial chord is about to be drawn."""
        self.released = False
        self.hints.press()

    def release(self, stroke):
        """The chord `stroke` was released."""
        self.released = True
        if options.enabled(self._tool, options.SHOW_HINTS):
            before = self.hints.shown
            self.hints.release(stroke.steno_keys, before and hints.is_command(
                self._tool._engine.lookup((stroke.rtfcre,))))
            if self.hints.shown != before:
                feed.publish(self.hints.shown)
        if self._groups is not None:
            self.update_groups(self._groups)

    def set_hint(self, outline):
        """Hint an outline, a list of chords, or nothing if None.

        False if hints are off.
        """
        if not options.enabled(self._tool, options.SHOW_HINTS):
            return False
        self.hints.set(outline)
        feed.publish(self.hints.shown, outline or [])
        if self._groups is None:
            self._tool.on_stroke(())  # nothing pressed since the window opened
        else:
            self.update_groups(self._groups)
        return True

    def _pressed_groups(self, keys):
        """The groups the layout draws as pressed for a chord."""
        convert = getattr(self._tool, "convert_stroke", None)
        if not keys or convert is None:
            return set()
        return {i for i in convert(tuple(sorted(keys)), "")
                if not i.endswith(UNPRESSED_SUFFIX)}

    def _choose_looks(self, group_ids):
        """[(group id, look or None for the layout's own)] to draw."""
        hinted = self._pressed_groups(self.hints.shown)
        expected = self._pressed_groups(self.hints.expected)
        pressed = {i for i in group_ids if not i.endswith(UNPRESSED_SUFFIX)}
        # No hint, no mistakes; and # alone, which clears the hint, is fine.
        check = expected and pressed != self._pressed_groups(hints.CLEAR)
        chosen = []
        for gid in group_ids:
            if gid.endswith(UNPRESSED_SUFFIX):
                key = gid[:-len(UNPRESSED_SUFFIX)]
                chosen.append((key, "hint") if key in hinted else (gid, None))
            elif self.released and gid in hinted:
                chosen.append((gid, "again"))  # even if it was wrong before
            elif check and gid not in expected:
                chosen.append((gid, "erred" if self.released else "err"))
            else:
                chosen.append((gid, "released" if self.released else None))
        return chosen

    def update_groups(self, group_ids):
        self._groups = list(group_ids)
        widget = self._widget
        if not options.enabled(self._tool, options.SHOW_HINTS):
            if self.hints.shown:
                feed.publish(None)
            self.hints.clear()
        chosen = None if widget.is_invalid else self._choose_looks(self._groups)
        if not chosen or all(look is None for _, look in chosen):
            return self._update_groups(group_ids)
        from PySide6.QtCore import QByteArray
        from plover_svg_layout_display.svg_parser import SVG_TEMPLATE

        parser = widget.svg_parser
        groups = parser.group_svgs
        if self._styled[0] is not groups:  # A new layout was loaded.
            self._styled = (groups, {look: styled_groups(groups, look) for look in LOOKS})
        styled = self._styled[1]
        content = "\n".join(
            styled[look].get(gid, groups[gid]) if look else groups[gid]
            for gid, look in chosen if gid in groups)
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


def open_on_startup(main_window, names):
    """Open the display tools among `names` whose settings ask for it."""
    for name in names:
        if name in main_window._active_dialogs:
            continue
        if options.saved(main_window._dialog_class[name], options.OPEN_ON_STARTUP):
            main_window._activate_dialog(name)


def find_main_window(widgets):
    for widget in widgets:
        if hasattr(widget, "_activate_dialog") and hasattr(widget, "_dialog_class"):
            return widget
    return None


def is_display_tool(widget):
    return type(widget).__name__ in DISPLAY_TOOLS


def show_in_tools(stroke, released, widgets):
    """Update each visible display tool among `widgets`.

    `stroke` is a partial chord to show or, if `released`, the final one:
    the tool then keeps the stroke the engine sends it, dimmed.
    """
    for widget in widgets:
        method = DISPLAY_TOOLS.get(type(widget).__name__)
        if method is None or not widget.isVisible():
            continue
        try:
            if widget.windowOpacity() != 1.0:
                widget.setWindowOpacity(1.0)  # dimmed by an earlier version
            looks = KeyLooks.of(widget)
            if released:
                looks.release(stroke)
            else:
                looks.press()
                getattr(widget, method)(stroke)
        except Exception:
            log.error("live preview failed in %s", type(widget).__name__, exc_info=True)


def open_display_tools(widgets):
    return [w for w in widgets if is_display_tool(w) and w.isVisible()]


def set_hint_in_tools(outline, widgets):
    """Hint an outline in the open display tools. False if none shows hints."""
    return any([KeyLooks.of(tool).set_hint(outline) for tool in open_display_tools(widgets)])


_gui_setup = None


def make_preview():
    """Return a callable updating display tools, or None without a GUI.

    Call it with a Stroke to show a partial chord, or with the final Stroke
    and released=True when the chord is released. It may be used from any thread: it posts a Qt event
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
        def __init__(self, stroke, released):
            super().__init__(event_type)
            self.stroke = stroke
            self.released = released

    class LivePreview(QObject):
        def event(self, event):
            if event.type() == event_type:
                show_in_tools(event.stroke, event.released,
                              QApplication.topLevelWidgets())
                return True
            return super().event(event)

    class GuiSetup(QObject):
        """Once per Plover run, on the GUI thread: make the display tools'
        menu items toggle them, open those set to open on startup, and (on macOS) remove the display windows'
        drop shadow as soon as they show. While one is open, run the hint
        server."""

        hint_server = None

        def event(self, event):
            if event.type() == install_type:
                self.setup_toggle()
                app.installEventFilter(self)
                for widget in open_display_tools(QApplication.topLevelWidgets()):
                    self.shown(widget)
                return True
            if event.type() == hint_type:
                try:
                    event.done.set_result(
                        set_hint_in_tools(event.outline, QApplication.topLevelWidgets()))
                except Exception as e:
                    log.error("cannot show the hint", exc_info=True)
                    event.done.set_exception(e)
                return True
            return super().event(event)

        def setup_toggle(self, tries=20):
            main_window = find_main_window(QApplication.topLevelWidgets())
            if main_window is None:
                if tries:  # The main window may not be up yet.
                    QTimer.singleShot(500, lambda: self.setup_toggle(tries - 1))
                return
            try:
                names = make_display_tools_toggle(main_window)
            except Exception:
                log.error("cannot make the display tools toggle", exc_info=True)
                return
            try:
                open_on_startup(main_window, names)
            except Exception:
                log.error("cannot open the display tools", exc_info=True)

        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.Show and is_display_tool(watched):
                self.shown(watched)
            elif event.type() == QEvent.Type.Hide and is_display_tool(watched):
                QTimer.singleShot(0, self.update_hint_server)
            return False

        def shown(self, widget):
            if sys.platform == "darwin":
                self.remove_later(widget)
            QTimer.singleShot(0, self.update_hint_server)

        def update_hint_server(self):
            """Run the hint server if, and only if, a display is open.

            Called after the event: removing the shadow hides the window for
            a moment, which shouldn't restart the server.
            """
            tools = open_display_tools(QApplication.topLevelWidgets())
            for tool in tools:
                KeyLooks.of(tool)  # follow its strokes from now on
            if tools and self.hint_server is None:
                try:
                    self.hint_server = HintServer(post_hint)
                except OSError:
                    log.error("cannot start the hint server", exc_info=True)
            elif not tools and self.hint_server is not None:
                self.hint_server.stop()
                self.hint_server = None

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

    class HintEvent(QEvent):
        def __init__(self, outline):
            super().__init__(hint_type)
            self.outline = outline
            self.done = Future()

    def post_hint(outline):
        event = HintEvent(outline)
        done = event.done
        QCoreApplication.postEvent(_gui_setup, event)
        return done

    receiver = LivePreview()
    receiver.moveToThread(app.thread())
    global _gui_setup
    if _gui_setup is None:
        # One per Plover run, however many times the machine is recreated.
        install_type = QEvent.Type(QEvent.registerEventType())
        hint_type = QEvent.Type(QEvent.registerEventType())
        _gui_setup = GuiSetup()
        _gui_setup.moveToThread(app.thread())
        QCoreApplication.postEvent(_gui_setup, QEvent(install_type))

    def show(stroke, released=False):
        QCoreApplication.postEvent(receiver, StrokeEvent(stroke, released))

    return show
