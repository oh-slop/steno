"""Plover machine for a Georgi running the incremental-steno firmware.

The georginc firmware (github.com/ohAitch/qmk_firmware, branch georginc)
sends a Gemini PR packet on every steno key press and release, carrying
the chord so far. The packet sent when the last key is released has the
PWR bit set (byte 3, 0x40) to mark the stroke as final. After 500 ms with
no key changes it also sends a partial packet trimmed to the keys still
held.

Stock Plover translates every packet, so one chord gives several
translations. This machine sends Plover only the final packet, with PWR
removed. Partial chords go instead to:

- open stroke display tools, live (see preview.py), and
- terminals connected to the preview socket, each served by its own
  preview engine process that translates incrementally (see server.py
  and preview_engine.py).
"""

import binascii

from plover import log
from plover.machine.gemini_pr import BYTES_PER_STROKE, STENO_KEY_CHART, GeminiPr
from plover.steno import Stroke

from plover_georgi_incremental.options import add_options

# Plover imports machine plugins before it opens any window, so the display
# finds the options when it loads its settings.
add_options()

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
        # Shows partial chords in stroke display tools, bypassing the engine.
        from plover_georgi_incremental.preview import make_preview

        self._preview = make_preview()
        self._server = None

    def start_capture(self):
        from plover_georgi_incremental.server import PreviewServer

        if self._server is None:
            self._server = PreviewServer()
            try:
                self._server.start()
            except OSError:
                log.warning("cannot open the Georgi preview socket", exc_info=True)
                self._server = None
        super().start_capture()

    def stop_capture(self):
        super().stop_capture()
        if self._server is not None:
            self._server.stop()
            self._server = None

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
            if self._server is not None:
                self._server.send(actions, is_final)
            if not actions:
                continue
            if is_final:
                self._notify(actions)
                if self._preview is not None:
                    # Dims the display and moves on to the next hint.
                    self._preview(Stroke.from_keys(actions), released=True)
            elif self._preview is not None:
                self._preview(Stroke.from_keys(actions))
