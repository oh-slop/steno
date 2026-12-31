"""Recording in Plover's window: a record sign, a disc in a ring, on the tray
icon, and a checkable item in the Tools menu."""

from pathlib import Path

from plover import log

_updater = None

MENU_TEXT = "Record Strokes"
MENU_NAME = "georgi_record_strokes"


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
        if tray is None or not (active or hasattr(tray, "_georgi_icons")):
            continue
        # Plover has no way to ask for this.
        if not hasattr(tray, "_georgi_icons"):
            tray._georgi_icons = {False: tray._state_icons, True: recording_icons()}
        tray._state_icons = tray._georgi_icons[active]
        tray._update_state()


def _menu_clicked():
    from plover_georgi_incremental import recorder
    recorder.recorder.toggle()
    # Even if nothing changed: Qt has already flipped the check mark.
    recorder.recorder._changed()


def update_menu(widgets, active, available):
    """Check or uncheck the Tools menu item, adding it the first time.

    False if the main window is not among `widgets`. The tray icon's menu
    includes the same Tools menu.
    """
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu

    for widget in widgets:
        if not hasattr(widget, "_trayicon"):
            continue
        menu = widget.findChild(QMenu, "menu_Tools")
        if menu is None:
            continue
        action = menu.findChild(QAction, MENU_NAME)
        if action is None:
            menu.addSeparator()
            action = QAction(MENU_TEXT, menu)
            action.setObjectName(MENU_NAME)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False: _menu_clicked())
            menu.addAction(action)
        action.setChecked(active)
        action.setEnabled(active or available)
        return True
    return False


def show_recording(active, available):
    """Update the sign and the menu, from any thread; does nothing without a GUI."""
    global _updater
    try:
        from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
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
                self.state = event.state
                self.update()
                return True

            def update(self, tries=20):
                widgets = QApplication.topLevelWidgets()
                try:
                    set_recording(widgets, self.state[0])
                    if not update_menu(widgets, *self.state) and tries:
                        # The main window may not be up yet.
                        QTimer.singleShot(500, lambda: self.update(tries - 1))
                except Exception:
                    log.error("cannot show the recording state", exc_info=True)

        _updater = Updater()
        _updater.moveToThread(app.thread())
    event = QEvent(_updater.type)
    event.state = active, available
    QCoreApplication.postEvent(_updater, event)
