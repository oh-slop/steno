"""Live preview of partial chords in open stroke display tools.

Partial chords never reach the engine, so the paper tape, the stroke log
and plugins listening to the engine's `stroked` signal see only final
strokes. Display tools listed in DISPLAY_TOOLS are instead called
directly with each partial chord, on the GUI thread.
"""

from plover import log

# Class name of each tool window to update, and the method taking a Stroke.
DISPLAY_TOOLS = {
    "SVGLayoutDisplayTool": "on_stroke",  # plover-svg-layout-display
}


def show_in_tools(stroke, widgets):
    """Call each visible display tool among `widgets` with `stroke`."""
    for widget in widgets:
        method = DISPLAY_TOOLS.get(type(widget).__name__)
        if method is None or not widget.isVisible():
            continue
        try:
            getattr(widget, method)(stroke)
        except Exception:
            log.error("live preview failed in %s", type(widget).__name__, exc_info=True)


def make_preview():
    """Return a callable that shows a Stroke in display tools, or None without a GUI.

    The callable may be used from any thread: it posts a Qt event to an
    object living on the GUI thread, which then updates the tools.
    """
    try:
        from PySide6.QtCore import QCoreApplication, QEvent, QObject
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

    receiver = LivePreview()
    receiver.moveToThread(app.thread())

    def show(stroke):
        QCoreApplication.postEvent(receiver, StrokeEvent(stroke))

    return show
