"""Plover machine for a Georgi running the incremental-steno firmware.

The georginc firmware (github.com/ohAitch/qmk_firmware, branch georginc)
sends a Gemini PR packet on every steno key press and release, carrying
the chord so far. The packet sent when the last key is released has the
PWR bit set (byte 3, 0x40) to mark the stroke as final. After 500 ms with
no key changes it also sends a partial packet trimmed to the keys still
held.

Stock Plover translates every packet, so one chord gives several
translations. This machine has two modes:

- final only: translate only the final packet, with PWR removed.
- full incremental: translate each partial chord as it changes, taking
  back the previous partial translation with Plover's undo stroke first,
  so the output always shows the chord currently held.
"""

import binascii

from plover import log
from plover.machine.gemini_pr import BYTES_PER_STROKE, STENO_KEY_CHART, GeminiPr
from plover.steno import Stroke

FINAL_KEY = "pwr"

FINAL_ONLY = "final only"
FULL_INCREMENTAL = "full incremental"
MODES = (FINAL_ONLY, FULL_INCREMENTAL)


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
    """Gemini PR for the Georgi's incremental firmware, with a mode switch."""

    # Use the system's Gemini PR keymap, so no keymap setup is needed.
    KEYMAP_MACHINE_TYPE = "Gemini PR"

    def __init__(self, params):
        params = dict(params)
        mode = params.pop("mode", FINAL_ONLY)
        super().__init__(params)
        self._mode = mode if mode in MODES else FINAL_ONLY
        # Actions of the partial stroke currently in the output, if any.
        self._shown = None
        # Shows partial chords in stroke display tools, bypassing the engine.
        from plover_georgi_incremental.preview import make_preview

        self._preview = make_preview()

    @classmethod
    def get_option_info(cls):
        info = super().get_option_info()
        info["mode"] = (FINAL_ONLY, str)
        return info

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
            if self._mode == FULL_INCREMENTAL:
                self._incremental(actions, is_final)
            elif not actions:
                continue
            elif is_final:
                self._notify(actions)
                if self._preview is not None:
                    self._preview(None)  # released: dim the display
            elif self._preview is not None:
                self._preview(Stroke.from_keys(actions))

    def _incremental(self, actions, is_final):
        if is_final:
            if actions and actions != self._shown:
                self._replace_shown(actions)
            self._shown = None
            return
        if not actions or actions == self._shown:
            return
        if Stroke.from_keys(actions).is_correction:
            # An undo stroke can't itself be taken back: take back what is
            # shown and wait for the final packet before undoing anything.
            if self._shown is not None:
                self._notify(self._undo_actions())
                self._shown = None
            return
        self._replace_shown(actions)
        self._shown = actions

    def _replace_shown(self, actions):
        if self._shown is not None:
            self._notify(self._undo_actions())
        self._notify(actions)

    @staticmethod
    def _undo_actions():
        return list(Stroke.UNDO_STROKE.keys())
