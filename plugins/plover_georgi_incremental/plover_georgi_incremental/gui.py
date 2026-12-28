"""Machine options for Georgi Incremental: Plover's serial options plus a mode."""

from PySide6.QtWidgets import QComboBox, QLabel

from plover.gui_qt.machine_options import SerialOption

from plover_georgi_incremental import FINAL_ONLY, MODES

MODE_LABELS = {
    "final only": "Final only (translate when all keys are up)",
    "full incremental": "Full incremental (retranslate as keys change)",
}


class GeorgiIncrementalOption(SerialOption):
    def __init__(self):
        super().__init__()
        self.mode = QComboBox()
        for mode in MODES:
            self.mode.addItem(MODE_LABELS[mode], mode)
        self.formLayout_2.addRow(QLabel("Mode:"), self.mode)
        self.mode.currentIndexChanged.connect(self._mode_changed)

    def setValue(self, value):
        super().setValue(value)
        index = self.mode.findData(value.get("mode", FINAL_ONLY))
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(max(index, 0))
        self.mode.blockSignals(False)

    def _mode_changed(self, index):
        self._update("mode", self.mode.itemData(index))
