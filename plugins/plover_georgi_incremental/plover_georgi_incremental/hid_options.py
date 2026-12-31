"""Plover HID Live's options in Configure: Plover HID's, plus release on idle."""

from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QLabel, QLineEdit

from plover.gui_qt.machine_options import PloverHidOption


class PloverHidLiveOption(PloverHidOption):
    def __init__(self):
        super().__init__()
        self.release_idle_ms = QLineEdit()
        self.release_idle_ms.setValidator(QIntValidator(0, 10000, self))
        self.release_idle_ms.setToolTip(
            "Released keys are dropped from the chord once no key has moved\n"
            "for this long while others are held. 0 keeps them.")
        label = QLabel("Drop released keys after (ms)")
        label.setBuddy(self.release_idle_ms)
        row = self.layout().rowCount()
        self.layout().addWidget(label, row, 0)
        self.layout().addWidget(self.release_idle_ms, row, 1)
        self.release_idle_ms.textEdited.connect(self.update_release_idle_ms)

    def setValue(self, value):
        super().setValue(value)
        self.release_idle_ms.setText(str(value["release_idle_ms"]))

    def update_release_idle_ms(self, text):
        if text.isdigit():
            self._value["release_idle_ms"] = int(text)
            self.valueChanged.emit(self._value)
