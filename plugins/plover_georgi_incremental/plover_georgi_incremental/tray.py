"""A record sign, a disc in a ring, on Plover's tray icon."""

from pathlib import Path

from plover import log

_updater = None


def recording_icons():
    """Plover's tray icons by state, with a record sign."""
    from PySide6.QtGui import QIcon

    icons = {}
    for state in ("disconnected", "disabled", "enabled"):
        icon = QIcon(str(Path(__file__).parent / "icons" / ("recording-%s.svg" % state)))
        icon.setIsMask(True)
        icons[state] = icon
    return icons


def set_recording(widgets, active):
    """Show or hide the sign on the tray icon of the main window among `widgets`."""
    for widget in widgets:
        tray = getattr(widget, "_trayicon", None)
        if tray is None:
            continue
        # Plover has no way to ask for this.
        if not hasattr(tray, "_georgi_icons"):
            tray._georgi_icons = {False: tray._state_icons, True: recording_icons()}
        tray._state_icons = tray._georgi_icons[active]
        tray._update_state()


def show_recording(active):
    """Show or hide the sign, from any thread; does nothing without a GUI."""
    global _updater
    try:
        from PySide6.QtCore import QCoreApplication, QEvent, QObject
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QCoreApplication.instance()
    if not isinstance(app, QApplication):
        return
    if _updater is None:
        class Updater(QObject):
            type = QEvent.Type(QEvent.registerEventType())

            def event(self, event):
                if event.type() != self.type:
                    return super().event(event)
                try:
                    set_recording(QApplication.topLevelWidgets(), event.active)
                except Exception:
                    log.error("cannot change the tray icon", exc_info=True)
                return True

        _updater = Updater()
        _updater.moveToThread(app.thread())
    event = QEvent(_updater.type)
    event.active = active
    QCoreApplication.postEvent(_updater, event)
