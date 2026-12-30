"""Plover machine for a Georgi running the incremental-steno firmware.

The georginc firmware (github.com/ohAitch/qmk_firmware, branch georginc)
sends a Gemini PR packet on every steno key press and release, carrying
the chord so far. The packet sent when the last key is released has the
PWR bit set (byte 3, 0x40) to mark the stroke as final. After 500 ms with
no key changes it also sends a partial packet trimmed to the keys still
held.

Stock Plover translates every packet, so one chord gives several
translations. This machine sends Plover only the final packet, with PWR
removed. Partial chords go to the visualizers instead; see visualizers.py.

Firmware that speaks Plover HID needs none of this: see hid_live.py.
"""

import binascii

from plover import log
from plover.machine.gemini_pr import BYTES_PER_STROKE, STENO_KEY_CHART, GeminiPr

from plover_georgi_incremental.visualizers import Visualizers

FINAL_KEY = "pwr"


def decode_packet(packet):
    """Return the Gemini PR keys in a 6-byte packet, or None if it is invalid."""
    if len(packet) != BYTES_PER_STROKE:
        return None
    if not (packet[0] & 0x80) or any(b & 0x80 for b in packet[1:]):
        return None
    keys = []
    for i, b in enumerate(packet):
        for j in range(1, 8):
            if b & (0x80 >> j):
                keys.append(STENO_KEY_CHART[i * 7 + j - 1])
    return keys


def split_final(keys):
    """Return (is_final, keys without the PWR marker)."""
    return FINAL_KEY in keys, [k for k in keys if k != FINAL_KEY]


class GeorgiIncremental(GeminiPr):
    """Gemini PR for the Georgi's incremental firmware.

    Plover gets final strokes only; partial chords go to the live display
    and to preview terminals.
    """

    # Use the system's Gemini PR keymap, so no keymap setup is needed.
    KEYMAP_MACHINE_TYPE = "Gemini PR"

    def __init__(self, params):
        params = dict(params)
        params.pop("mode", None)  # Option of earlier versions.
        super().__init__(params)
        self._visualizers = Visualizers()

    def start_capture(self):
        self._visualizers.start()
        super().start_capture()

    def stop_capture(self):
        super().stop_capture()
        self._visualizers.stop()

    def run(self):
        """Overrides base class run method. Do not call directly."""
        self._ready()
        for packet in self._iter_packets(BYTES_PER_STROKE):
            keys = decode_packet(packet)
            if keys is None:
                log.error("discarding invalid packet: %s", binascii.hexlify(packet))
                continue
            is_final, keys = split_final(keys)
            actions = self.keymap.keys_to_actions(keys)
            if is_final and actions:
                self._notify(actions)
            self._visualizers.show(actions, is_final)
