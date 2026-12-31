"""Plover HID, with live chords for the visualizers.

A Plover HID keyboard reports its keys on every press and release. Stock
Plover's machine keeps that to itself until the stroke is complete; this
one also shows the chord so far to the visualizers.

A key released while others are held stays in the chord, so keys needn't
go up together. But once no key has moved for `release_idle_ms`, released
keys are dropped: to fix a wrong key, let go of it and pause. 0 turns this
off. It doesn't apply when chords are sent on the first key release.

The Georgi's `plover_hid` keymap holds the button X26 in chords that are
for the keyboard's own layers (those with FN or PWR), because it may have
reported other keys before it could tell. Such chords are dropped.
"""

import time
from queue import Empty

from plover import log
from plover.machine.plover_hid import STENO_KEY_CHART, InvalidReport, PloverHid

from plover_georgi_incremental.recorder import recorder
from plover_georgi_incremental.visualizers import Visualizers


NOT_STENO = 1 << (63 - STENO_KEY_CHART.index("X26"))


class PloverHidLive(PloverHid):
    # Use the system's Plover HID keymap, so no keymap setup is needed.
    KEYMAP_MACHINE_TYPE = "Plover HID"

    def __init__(self, params):
        super().__init__(params)
        self._visualizers = Visualizers()
        self._capturing = False

    @classmethod
    def get_option_info(cls):
        return {**super().get_option_info(), "release_idle_ms": (500, int)}

    def set_keymap(self, keymap):
        super().set_keymap(keymap)
        if self._capturing:  # the system was switched
            self._tell_recorder()

    def _tell_recorder(self):
        buttons = {button: key for button, key in self.keymap.get_bindings().items()
                   if key != "no-op"}
        recorder.machine_started(self._params["release_idle_ms"], buttons)

    def start_capture(self):
        self._visualizers.start()
        self._capturing = True
        self._tell_recorder()
        super().start_capture()

    def stop_capture(self):
        super().stop_capture()
        self._capturing = False
        recorder.machine_stopped()
        self._visualizers.stop()

    def _actions(self, key_state):
        return self.keymap.keys_to_actions(
            [key for i, key in enumerate(STENO_KEY_CHART) if key_state >> (63 - i) & 1])

    def _show(self, key_state):
        """Show the chord so far."""
        if not key_state & NOT_STENO:
            self._visualizers.show(self._actions(key_state), False)

    def _send(self, key_state):
        """Send a complete stroke."""
        if key_state & NOT_STENO:
            return
        super()._send(key_state)
        self._visualizers.show(self._actions(key_state), True)

    def run(self):
        """Overrides base class run method. Do not call directly.

        The same as the base class's, plus the visualizers and release on idle.
        """
        first_up = self._params["first_up_chord_send"]
        repeat = self._params["double_tap_repeat"]
        repeat_delay = self._params["repeat_delay_ms"] / 1000
        interval = self._params["repeat_interval_ms"] / 1000
        idle = self._params["release_idle_ms"] / 1000

        down = 0  # keys held now
        chord = 0  # keys in the stroke so far
        last_sent = 0
        sent_first_up = False
        last_change = time.monotonic()
        while not self.finished.is_set():
            try:
                report = self._report_queue.get(timeout=interval)
            except Empty:
                held = time.monotonic() - last_change
                if idle > 0 and held >= idle and not first_up and chord != down:
                    chord = down
                    self._show(chord)
                if repeat and 0 != down == last_sent and held > repeat_delay:
                    self._send(down)
                    # Don't send it once more when it is released.
                    sent_first_up = True
                continue

            try:
                current = self._parse(report)
            except InvalidReport:
                log.error("invalid report")
                continue

            pressed = current & ~down
            released = down & ~current
            if pressed or released:
                last_change = time.monotonic()
                recorder.keys(current)
            if first_up:
                if released and not sent_first_up:
                    self._send(down)
                    last_sent = down
                    sent_first_up = True
                if pressed:
                    sent_first_up = False
                chord = current
            else:
                chord |= current
            down = current

            if pressed & NOT_STENO:
                self._visualizers.cancel()
            elif pressed:
                self._show(chord)

            if not down and chord:  # never in first-up mode
                self._send(chord)
                last_sent = chord
                chord = 0
