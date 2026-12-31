"""Check training hints in the real SVG Layout Display window and its settings.

Needs a display and the SVG Layout Display plugin; run with Plover's
Python: python3 test/test_hints_qt.py [PICTURE_DIR]
"""
import json
import os
import re
import site
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

site.addsitedir(os.path.expanduser(
    "~/Library/Application Support/plover/plugins/mac/lib/python/site-packages"))

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QMainWindow

# Keep away from Plover's own settings.
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())
app = QApplication([])
app.setOrganizationName("georgi-test")
app.setApplicationName("georgi-test")

from plover import system
from plover.registry import registry
from plover.steno import Stroke

registry.update()
system.setup("Lapwing")

from plover_svg_layout_display.config_ui import ConfigUI
from plover_svg_layout_display.layout_ui import SVGLayoutDisplayTool

from plover_svg_layout_display.hints import AGAIN_HUE, ERR_HUE, HINT_HUE, with_hue
from plover_svg_layout_display.options import OPEN_ON_STARTUP, SHOW_HINTS
from plover_svg_layout_display.live import (
    make_preview, open_on_startup, set_hint_in_tools, show_in_tools)
from plover_svg_layout_display import hint_server, live

hint_server.PORT = 0  # any free one: Plover may be running

LAYOUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", "layouts", "lapwing", "lapwing_")
PURPLE = "#7109aa"
BLUE, RED = with_hue(PURPLE, HINT_HUE), with_hue(PURPLE, ERR_HUE)
AGAIN = with_hue(PURPLE, AGAIN_HUE)
NAMES = {(PURPLE, None): "pressed", (PURPLE, "0.4"): "released", (BLUE, "0.3"): "hint",
         (AGAIN, "0.4"): "again",
         (RED, "0.8"): "err", (RED, "0.4"): "erred"}

engine = SimpleNamespace(signal_connect=lambda *a: None,
                         lookup={("PHRO*F",): "{PLOVER:SUSPEND}"}.get,
                         translator_state=SimpleNamespace(prev=lambda: []))
tool = SVGLayoutDisplayTool(engine)
tool.config.system_map["Lapwing"] = {
    "system_svg": LAYOUT + "layout.svg", "system_py": LAYOUT + "convert.py"}
tool.reload_config()
loaded = []
load = tool.svg_widget.load
tool.svg_widget.load = lambda data: (loaded.append(bytes(data).decode()), load(data))
pictures = sys.argv[1] if len(sys.argv) > 1 else None


def looks():
    """{key group: look} on the display, leaving out unpressed keys."""
    found = {}
    parts = re.split(r'<g [^>]*?\bid="(\w+)"', loaded[-1])
    for gid, body in zip(parts[1::2], parts[2::2]):
        if not gid.endswith("_n"):
            opacity = re.search(r'stroke-opacity="([^"]+)"', body)
            fill = re.search(r'<path [^>]*?fill-opacity="([^"]+)"', body)
            found[gid] = NAMES[re.search(r'stroke="(#\w+)"', body).group(1),
                               opacity and opacity.group(1)]
            # Only hints fade the key's fill.
            assert (fill and fill.group(1)) == ("0.25" if found[gid] == "hint" else None)
    return found


def keys(steno):
    return Stroke.from_steno(steno)


def press(steno):
    show_in_tools(keys(steno), False, [tool])
    return looks()


def release(steno):
    tool.on_stroke(keys(steno))  # the engine's, on either side of the release
    show_in_tools(keys(steno), True, [tool])
    before = looks()
    tool.on_stroke(keys(steno))
    assert looks() == before
    return before


def set_hint(steno):
    return set_hint_in_tools(steno and [keys(s).steno_keys for s in steno.split("/")], [tool])


def picture(name):
    if pictures:
        r = QSvgRenderer(QByteArray(loaded[-1].encode()))
        img = QImage(r.defaultSize() * 2, QImage.Format_ARGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        r.render(p)
        p.end()
        img.save(os.path.join(pictures, name + ".png"))


def set_option(on, option=SHOW_HINTS):
    """Tick the box in the display's settings dialog and accept it."""
    dialog = ConfigUI(tool.config.copy(), "Lapwing", tool)
    assert dialog.fields[option].isChecked() != on
    dialog.fields[option].setChecked(on)
    dialog.save_settings()
    tool.config = dialog.temp_config
    tool.reload_config()


# Off by default: only the released look.
assert press("TAL") == dict.fromkeys(["lt", "la", "rl"], "pressed")
assert release("TAL") == dict.fromkeys(["lt", "la", "rl"], "released")

set_option(True)
assert press("KAT") == dict.fromkeys(["lk", "la", "rt"], "pressed")  # no hint yet
release("KAT")
assert set_hint("PUG")
assert looks() == {**dict.fromkeys(["lk", "la", "rt"], "released"),
                   **dict.fromkeys(["lp", "ru", "rg"], "hint")}
picture("1-hint-after-KAT")
assert press("PU") == {"lp": "pressed", "ru": "pressed", "rg": "hint"}
assert press("PUGS") == {"lp": "pressed", "ru": "pressed", "rg": "pressed", "rs": "err"}
assert press("PUS") == {"lp": "pressed", "ru": "pressed", "rg": "hint", "rs": "err"}
picture("2-pressing-PUS")
# Undoing the wrong chord is due before the right one.
def star(look):
    return dict.fromkeys(system_star, look)


system_star = [i for i in tool.convert_stroke(("*",), "") if not i.endswith("_n")]
assert system_star
assert release("PUS") == {"lp": "released", "ru": "released", "rs": "erred", **star("hint")}
picture("3-released-PUS")
assert press("*") == star("pressed")
assert release("*") == {**star("released"), **dict.fromkeys(["lp", "ru", "rg"], "hint")}
press("PUS")
release("PUS")
set_hint("TAL")  # the wrong S stays marked
assert looks() == {"lp": "released", "ru": "released", "rs": "erred",
                   **dict.fromkeys(["lt", "la", "rl"], "hint")}
press("TAL")
# Just released, and due again.
assert release("TAL") == dict.fromkeys(["lt", "la", "rl"], "again")
set_hint("TAPG")
assert looks() == {"lt": "again", "la": "again", "rl": "released", "rp": "hint", "rg": "hint"}
picture("4-again")
press("P*U")
assert release("P*U") == {"lp": "erred", "ru": "erred", **star("again")}  # undo is due
set_hint("TAL")
assert press("PU") == {**dict.fromkeys(["lp", "ru"], "err"),
                       **dict.fromkeys(["lt", "la", "rl"], "hint")}
release("PU")
# A command to Plover isn't a mistake once released, and needs no undoing.
set_hint("TAL")
assert "err" in press("PHRO*F").values()  # could still become another chord
found = release("PHRO*F")
assert set(found.values()) == {"released", "hint"}
assert {i for i in found if found[i] != "released"} == {"lt", "la", "rl"}
set_hint("TAL/PUG")  # one stroke after another
press("TAL")
assert release("TAL") == {**dict.fromkeys(["lt", "la", "rl"], "released"),
                          **dict.fromkeys(["lp", "ru", "rg"], "hint")}
assert press("PUG") == dict.fromkeys(["lp", "ru", "rg"], "pressed")
assert press("#")["num"] == "pressed"
assert release("#") == {"num": "released"}
assert press("KAT") == dict.fromkeys(["lk", "la", "rt"], "pressed")
release("KAT")
set_hint("TAL")
set_hint(None)
assert looks() == dict.fromkeys(["lk", "la", "rt"], "released")

# The option is saved with the display's settings, and loaded again.
tool.save_state()
again = SVGLayoutDisplayTool(engine)
assert getattr(again.config, SHOW_HINTS) is True

# Turning it off drops the hint.
set_hint("TAL")
set_option(False)
assert looks() == {}
assert not set_hint("TAL")
assert release("TAL") == dict.fromkeys(["lt", "la", "rl"], "released")


class MainWindow(QMainWindow):
    """Opens tools as Plover's main window does."""

    def __init__(self):
        super().__init__()
        self._active_dialogs = {}
        self._dialog_class = {"svgld": SVGLayoutDisplayTool}
        self.menu = self.menuBar().addMenu("Tools")
        self.action = self.menu.addAction(SVGLayoutDisplayTool.TITLE)
        self.action.triggered.connect(lambda: self._activate_dialog("svgld"))

    def _activate_dialog(self, name):
        dialog = self._active_dialogs[name] = self._dialog_class[name](engine)
        dialog.finished.connect(lambda: self._active_dialogs.pop(name))
        dialog.showNormal()


# Open on startup: off by default, then on once ticked and saved by closing.
main_window = MainWindow()
open_on_startup(main_window, ["svgld"])
assert not main_window._active_dialogs
set_option(True, OPEN_ON_STARTUP)
tool.close()
again.close()  # an older window: must not matter below
tool.save_state()
assert make_preview() is not None  # what the machine calls when Plover starts
deadline = time.time() + 5
while not main_window._active_dialogs and time.time() < deadline:
    app.processEvents()
opened = main_window._active_dialogs["svgld"]
assert opened.isVisible()
assert getattr(opened.config, OPEN_ON_STARTUP) is True
assert opened.svg_widget.is_invalid is False  # the Lapwing layout is loaded


def wait_for(condition):
    deadline = time.time() + 5
    while not condition():
        assert time.time() < deadline
        app.processEvents()


def post(path, port):
    """The HTTP status of a POST, sent from another thread as clients do."""
    status = []

    def send():
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method="POST")
        try:
            status.append(urllib.request.urlopen(request, timeout=5).status)
        except urllib.error.HTTPError as e:
            status.append(e.code)
        except urllib.error.URLError as e:
            status.append(type(e.reason).__name__)

    threading.Thread(target=send).start()
    wait_for(lambda: status)
    return status[0]


# Hints over HTTP while the window is open.
tool = opened
setup = live._gui_setup
wait_for(lambda: setup.hint_server is not None)
load = tool.svg_widget.load
tool.svg_widget.load = lambda data: (loaded.append(bytes(data).decode()), load(data))
port = setup.hint_server.port
assert post("/hint?TPAO", port) == 409  # hints are off
set_option(True)
assert post("/hint?TPAO", port) == 204
assert looks() == dict.fromkeys(["lt", "lp", "la", "lo"], "hint")
assert post("/hint?hello", port) == 400
assert post("/nothing", port) == 404
assert looks() == dict.fromkeys(["lt", "lp", "la", "lo"], "hint")
assert post("/hint?%23", port) == 204
assert looks() == {"num": "hint"}
assert post("/hint?PUG%2FTAL", port) == 204
assert looks() == dict.fromkeys(["lp", "ru", "rg"], "hint")
assert post("/hint", port) == 204
assert looks() == {}

# Following the hint: the one now, then each change.
assert post("/hint?TAL", port) == 204
events = []


def follow():
    with urllib.request.urlopen("http://127.0.0.1:%d/hints" % port, timeout=5) as lines:
        for line in lines:
            if line.strip():
                events.append(json.loads(line))
    events.append("closed")


threading.Thread(target=follow, daemon=True).start()
wait_for(lambda: len(events) == 1)
assert post("/hint?PUG%2FTAL", port) == 204
press("PUG")
release("PUG")
press("KAT")
release("KAT")  # wrong: * is due
assert post("/hint", port) == 204
wait_for(lambda: len(events) == 5)
assert [sorted(e["hint"]) for e in events] == [
    sorted(keys(s).steno_keys) if s else [] for s in ("TAL", "PUG", "TAL", "*", "")]
assert ["outline" in e for e in events] == [True, True, False, False, True]
assert len(events[1]["outline"]) == 2
assert [e["t"] for e in events] == sorted(e["t"] for e in events)

main_window.action.trigger()  # the menu item still closes it
assert not main_window._active_dialogs
wait_for(lambda: setup.hint_server is None)
wait_for(lambda: events[-1] == "closed")
assert post("/hint?TPAO", port) == "ConnectionRefusedError"
main_window.action.trigger()  # and opening it again listens again
wait_for(lambda: setup.hint_server is not None)
assert post("/hint?TPAO", setup.hint_server.port) == 204

print("ok qt hints", BLUE, RED, with_hue("#e9d9f2", HINT_HUE), with_hue("#e9d9f2", ERR_HUE))
