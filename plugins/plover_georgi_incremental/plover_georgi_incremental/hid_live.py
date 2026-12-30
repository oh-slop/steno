"""Plover HID, with live chords for the visualizers.

A Plover HID keyboard reports its keys on every press and release. Stock
Plover's machine keeps that to itself until the stroke is complete; this
one also shows the chord so far to the visualizers.

The Georgi's `plover_hid` keymap holds the button X26 in chords that are
for the keyboard's own layers (those with FN or PWR), because it may have
reported other keys before it could tell. Such chords are dropped.
"""

from plover.machine.plover_hid import STENO_KEY_CHART, PloverHid

from plover_georgi_incremental.visualizers import Visualizers


NOT_STENO = 1 << (63 - STENO_KEY_CHART.index("X26"))


class PloverHidLive(PloverHid):
    # Use the system's Plover HID keymap, so no keymap setup is needed.
    KEYMAP_MACHINE_TYPE = "Plover HID"

    def __init__(self, params):
        super().__init__(params)
        self._visualizers = Visualizers()
        self._down = 0  # keys in the last report
        self._chord = 0  # keys in the stroke so far

    def start_capture(self):
        self._down = self._chord = 0
        self._visualizers.start()
        super().start_capture()

    def stop_capture(self):
        super().stop_capture()
        self._visualizers.stop()

    def _actions(self, key_state):
        return self.keymap.keys_to_actions(
            [key for i, key in enumerate(STENO_KEY_CHART) if key_state >> (63 - i) & 1])

    def _parse(self, report):
        """Called by run() for each report."""
        down = super()._parse(report)
        pressed = down & ~self._down
        self._down = down
        if self._params["first_up_chord_send"]:
            self._chord = down
        else:
            self._chord |= down
        if self._chord & NOT_STENO:
            if pressed & NOT_STENO:
                self._visualizers.cancel()
        elif pressed:
            self._visualizers.show(self._actions(self._chord), False)
        if not down:
            self._chord = 0
        return down

    def _send(self, key_state):
        """Called by run() with each complete stroke."""
        if key_state & NOT_STENO:
            return
        super()._send(key_state)
        self._visualizers.show(self._actions(key_state), True)
