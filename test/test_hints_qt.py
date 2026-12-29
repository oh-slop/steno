"""Check training hints in the real SVG Layout Display window and its settings.

Needs a display and the SVG Layout Display plugin; run with Plover's
Python: python3 test_hints_qt.py [PICTURE_DIR]
"""
import os
import re
import site
import sys
import tempfile
from types import SimpleNamespace

site.addsitedir(os.path.expanduser(
    "~/Library/Application Support/plover/plugins/mac/lib/python/site-packages"))

import plover_georgi_incremental  # adds the option, as when Plover starts

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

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

from plover_georgi_incremental.hints import ERR_HUE, HINT_HUE, OPTION, with_hue
from plover_georgi_incremental.preview import show_in_tools

LAYOUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "..", "svg_layouts", "lapwing", "lapwing_")
PURPLE = "#7109aa"
BLUE, RED = with_hue(PURPLE, HINT_HUE), with_hue(PURPLE, ERR_HUE)
NAMES = {(PURPLE, None): "pressed", (PURPLE, "0.4"): "released", (BLUE, "0.3"): "hint",
         (RED, "0.8"): "err", (RED, "0.4"): "erred"}

engine = SimpleNamespace(signal_connect=lambda *a: None,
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


def picture(name):
    if pictures:
        r = QSvgRenderer(QByteArray(loaded[-1].encode()))
        img = QImage(r.defaultSize() * 2, QImage.Format_ARGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        r.render(p)
        p.end()
        img.save(os.path.join(pictures, name + ".png"))


def set_option(on):
    """Tick the box in the display's settings dialog and accept it."""
    dialog = ConfigUI(tool.config.copy(), "Lapwing", tool)
    assert dialog.fields[OPTION].isChecked() != on
    dialog.fields[OPTION].setChecked(on)
    dialog.save_settings()
    tool.config = dialog.temp_config
    tool.reload_config()


# Off by default: only the released look.
assert press("TAL") == dict.fromkeys(["lt", "la", "rl"], "pressed")
assert release("TAL") == dict.fromkeys(["lt", "la", "rl"], "released")

set_option(True)
assert press("KAT") == dict.fromkeys(["lk", "la", "rt"], "pressed")  # no hint yet
release("KAT")
press("TAL")
TAL_THEN_PUG = {**dict.fromkeys(["lt", "la", "rl"], "released"),
                **dict.fromkeys(["lp", "ru", "rg"], "hint")}
assert release("TAL") == TAL_THEN_PUG
picture("1-released-TAL")
assert press("PU") == {"lp": "pressed", "ru": "pressed", "rg": "hint"}
assert press("PUGS") == {"lp": "pressed", "ru": "pressed", "rg": "pressed", "rs": "err"}
assert press("PUS") == {"lp": "pressed", "ru": "pressed", "rg": "hint", "rs": "err"}
picture("2-pressing-PUS")
# Keys hinted again but just released look released.
assert release("PUS") == {"lp": "released", "ru": "released", "rg": "hint", "rs": "erred"}
picture("3-released-PUS")
press("PUG")
assert release("PUG") == {**dict.fromkeys(["lp", "ru", "rg"], "released"),
                          **dict.fromkeys(["lt", "la", "rl"], "hint")}
assert press("#")["num"] == "pressed"
assert release("#") == {"num": "released"}
assert press("KAT") == dict.fromkeys(["lk", "la", "rt"], "pressed")

press("*")
assert release("*") == {"star": "released", "num": "hint"}
assert press("#") == {"num": "pressed"}
assert release("#") == {"num": "released"}

# The option is saved with the display's settings, and loaded again.
tool.save_state()
again = SVGLayoutDisplayTool(engine)
assert getattr(again.config, OPTION) is True

# Turning it off drops the hint.
release("TAL")
set_option(False)
assert looks() == {}
assert release("TAL") == dict.fromkeys(["lt", "la", "rl"], "released")
print("ok qt hints", BLUE, RED, with_hue("#e9d9f2", HINT_HUE), with_hue("#e9d9f2", ERR_HUE))
