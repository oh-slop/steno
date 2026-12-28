"""Check the live preview reaches a display window on the GUI thread.

Needs a display; run with Plover's Python: python3 test_preview_qt.py
"""
import threading
from PySide6.QtCore import QTimer, QThread
from PySide6.QtWidgets import QApplication, QDialog
from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.registry import registry
registry.update(); system.setup(DEFAULT_SYSTEM_NAME)
from plover.steno import Stroke
from plover_georgi_incremental.preview import make_preview

app = QApplication([])
calls = []

class SVGLayoutDisplayTool(QDialog):
    def on_stroke(self, stroke):
        calls.append((stroke.steno_keys, QThread.currentThread() == app.thread()))

class OtherTool(QDialog):
    def on_stroke(self, stroke):
        calls.append(("wrong tool", None))

tool = SVGLayoutDisplayTool(); tool.show()
other = OtherTool(); other.show()
hidden = SVGLayoutDisplayTool()  # never shown: should not be called

# Created in a worker thread, like the engine creating the machine.
holder = {}
t = threading.Thread(target=lambda: holder.update(p=make_preview())); t.start(); t.join()
preview = holder["p"]
w = threading.Thread(target=lambda: [preview(Stroke.from_keys(k)) for k in (["S-"], ["S-", "T-"])])
w.start(); w.join()
QTimer.singleShot(300, app.quit); app.exec()
print(calls)
assert calls == [(["S-"], True), (["S-", "T-"], True)], calls
print("ok qt preview")
