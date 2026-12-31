"""Check the live preview reaches a display window on the GUI thread,
and dims released keys in the SVG Layout Display's real widget.

Needs a display and the SVG Layout Display plugin; run with Plover's
Python: python3 test/test_live_qt.py [PICTURE_DIR]
"""
import os
import site
import sys
import threading
import time

site.addsitedir(os.path.expanduser(
    "~/Library/Application Support/plover/plugins/mac/lib/python/site-packages"))

from PySide6.QtCore import QThread
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QDialog
from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.registry import registry

registry.update()
system.setup(DEFAULT_SYSTEM_NAME)
from plover.steno import Stroke

from plover_svg_layout_display.live import make_preview
from plover_svg_layout_display import hint_server

hint_server.PORT = 0  # any free one: Plover may be running

app = QApplication([])
from plover_svg_layout_display.svg_widget import LayoutWidget

LAYOUT = ":/svgld/resources/en_layout.svg"
KEY_GROUPS = {"S-": "ls", "T-": "lt", "K-": "lk"}
calls = []


class SVGLayoutDisplayTool(QDialog):
    """Like the plugin's tool: on_stroke picks groups for the layout widget."""

    def __init__(self):
        super().__init__()
        self.svg_widget = LayoutWidget(self)
        self.svg_widget.load_svg(LAYOUT, 100)
        self.svg_widget.update_groups(self.groups([]))
        self.loaded = []
        load = self.svg_widget.load
        self.svg_widget.load = lambda data: (self.loaded.append(bytes(data).decode()), load(data))

    def groups(self, keys):
        pressed = {KEY_GROUPS[k] for k in keys if k in KEY_GROUPS}
        ids = list(self.svg_widget.svg_parser.group_svgs)
        return [i for i in ids if not i.endswith("_n") and i in pressed] + \
               [i for i in ids if i.endswith("_n") and i[:-2] not in pressed]

    def on_stroke(self, stroke):
        calls.append((stroke.steno_keys, QThread.currentThread() == app.thread()))
        self.svg_widget.update_groups(self.groups(stroke.steno_keys))


class OtherTool(QDialog):
    def on_stroke(self, stroke):
        calls.append(("wrong tool", None))


tool = SVGLayoutDisplayTool()
tool.show()
other = OtherTool()
other.show()
hidden = SVGLayoutDisplayTool()  # never shown: should not be called

# Created in a worker thread, like the engine creating the machine.
holder = {}
t = threading.Thread(target=lambda: holder.update(p=make_preview()))
t.start()
t.join()
preview = holder["p"]


def step(stroke, released=False):
    w = threading.Thread(target=lambda: preview(Stroke.from_keys(stroke), released))
    w.start()
    w.join()
    deadline = time.time() + 0.3
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    return tool.loaded[-1]


def group(svg, gid):
    start = svg.index('id="%s"' % gid)
    return svg[start:svg.index("</g>", start)]


pictures = sys.argv[1] if len(sys.argv) > 1 else None


def picture(svg, name):
    if not pictures:
        return
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(svg.encode()))
    img = QImage(r.defaultSize() * 4, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    r.render(p)
    p.end()
    img.save(os.path.join(pictures, name + ".png"))


svg = step(["S-"])
assert "stroke-opacity" not in group(svg, "ls"), group(svg, "ls")
svg = step(["S-", "T-"])
picture(svg, "pressed")
assert 'stroke-opacity=".6"' not in svg

svg = step(["S-", "T-"], released=True)  # released: pressed keys dimmed, unpressed unchanged
picture(svg, "released")
assert 'stroke-opacity="0.4"' in group(svg, "ls"), group(svg, "ls")
assert 'fill-opacity="0.4"' in group(svg, "lt"), group(svg, "lt")  # the letter
assert group(svg, "lk_n").count("opacity=\".2\"") == 3  # unpressed: as before, touch marker too

# The engine's final stroke arrives after the release: still dimmed.
tool.on_stroke(Stroke.from_keys(["S-", "T-"]))
assert 'stroke-opacity="0.4"' in group(tool.loaded[-1], "ls")

svg = step(["K-"])  # next press: full again
assert 'opacity="0.4"' not in svg

print(calls)
assert calls == [
    (["S-"], True),
    (["S-", "T-"], True),
    (["S-", "T-"], True),  # the final stroke, from the engine
    (["K-"], True),
], calls
assert tool.windowOpacity() == 1.0
assert not hidden.loaded
print("ok qt preview")
