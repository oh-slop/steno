"""Tests for the live machines.

Run with Plover's Python: python3 test_georgi_incremental.py
Gemini packets are as captured from the Georgi with
`cat /dev/cu.usbmodem02 | xxd -c 6`.
"""

import threading
import time

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.machine.keymap import Keymap
from plover.machine.plover_hid import STENO_KEY_CHART
from plover.registry import registry

from plover_georgi_incremental import GeorgiIncremental, decode_packet, split_final
from plover_georgi_incremental.hid_live import PloverHidLive

registry.update()
system.setup(DEFAULT_SYSTEM_NAME)

# Captured: press and release *.
ASTERISK = ["800008000000", "800008400000"]
# Captured: press S, press T, release one, release the other.
S_T_ROLL = ["804000000000", "805000000000", "805000000000", "805000400000"]

class FakeServer:
    def __init__(self):
        self.sent = []

    def send(self, keys, final):
        self.sent.append((list(keys), final))


def run_machine(hex_packets):
    """Returns (strokes to Plover, previews, packets to the socket server)."""
    machine = GeorgiIncremental({"port": None, "mode": "final only"})
    keymap = Keymap(GeorgiIncremental.get_keys(),
                    system.KEYS + GeorgiIncremental.get_actions())
    keymap.set_mappings(system.KEYMAPS["Gemini PR"])
    machine.set_keymap(keymap)
    strokes, previews, server = [], [], FakeServer()
    machine.add_stroke_callback(strokes.append)
    machine._visualizers.display = lambda stroke, released=False: previews.append(
        (stroke.steno_keys, released))
    machine._visualizers.server = server
    machine._ready = lambda: None
    machine._iter_packets = lambda size: iter(bytes.fromhex(p) for p in hex_packets)
    machine.run()
    return strokes, previews, server.sent


# --- machine ---------------------------------------------------------------

def test_decode():
    assert decode_packet(bytes.fromhex("800008000000")) == ["*1"]
    assert decode_packet(bytes.fromhex("805000400000")) == ["S1-", "T-", "pwr"]
    assert decode_packet(bytes.fromhex("000008000000")) is None  # no start bit
    assert decode_packet(bytes.fromhex("8000")) is None


def test_split_final():
    assert split_final(["S1-", "T-"]) == (False, ["S1-", "T-"])
    assert split_final(["S1-", "T-", "pwr"]) == (True, ["S1-", "T-"])


def test_plover_gets_final_strokes_only():
    assert run_machine(ASTERISK)[0] == [["*"]]
    assert run_machine(S_T_ROLL)[0] == [["S-", "T-"]]
    assert run_machine(ASTERISK + S_T_ROLL)[0] == [["*"], ["S-", "T-"]]


def test_display_gets_partials_then_release():
    _, previews, _ = run_machine(S_T_ROLL)
    assert previews == [(["S-"], False), (["S-", "T-"], False),
                        (["S-", "T-"], False), (["S-", "T-"], True)]


def test_socket_gets_every_packet():
    _, _, sent = run_machine(S_T_ROLL)
    assert sent == [(["S-"], False), (["S-", "T-"], False),
                    (["S-", "T-"], False), (["S-", "T-"], True)]


def test_old_mode_option_is_ignored():
    machine = GeorgiIncremental({"port": None, "mode": "full incremental"})
    assert "mode" not in machine.serial_params


def test_invalid_packet_is_skipped():
    assert run_machine(["000008400000"] + ASTERISK)[0] == [["*"]]


# --- Plover HID ------------------------------------------------------------

def run_hid(*chords, **params):
    """(strokes to Plover, previews) for reports with these keys down."""
    options = {k: v[0] for k, v in PloverHidLive.get_option_info().items()}
    machine = PloverHidLive({**options, "repeat_interval_ms": 5, **params})
    keymap = Keymap(PloverHidLive.get_keys(), system.KEYS + PloverHidLive.get_actions())
    keymap.set_mappings(system.KEYMAPS["Plover HID"])
    machine.set_keymap(keymap)
    strokes, previews, server = [], [], FakeServer()
    machine.add_stroke_callback(strokes.append)
    machine._visualizers.display = lambda stroke, released=False: previews.append(
        ("".join(stroke.steno_keys), released))
    machine._visualizers.server = server
    for keys in chords:
        state = sum(1 << (63 - STENO_KEY_CHART.index(k)) for k in keys)
        machine._report_queue.put(b"\x50" + state.to_bytes(8, "big"))
    thread = threading.Thread(target=machine.run)
    thread.start()
    while not machine._report_queue.empty():
        time.sleep(0.005)
    time.sleep(0.03)
    machine.finished.set()
    thread.join()
    assert [final for _, final in server.sent] == [final for _, final in previews]
    return ["".join(s) for s in strokes], previews


def test_hid_shows_each_press_then_the_release():
    strokes, previews = run_hid(["S1-"], ["S1-", "T-"], ["T-"], [])
    assert strokes == ["S-T-"]
    assert previews == [("S-", False), ("S-T-", False), ("S-T-", True)]


def test_hid_keeps_released_keys_in_the_chord():
    strokes, previews = run_hid(["S1-"], ["S1-", "T-"], ["T-"], ["T-", "-E"], [])
    assert strokes == ["S-T--E"]
    assert previews[-2:] == [("S-T--E", False), ("S-T--E", True)]


def test_hid_strokes_are_separate():
    strokes, previews = run_hid(["T-"], [], ["K-"], [])
    assert strokes == ["T-", "K-"]
    assert previews == [("T-", False), ("T-", True), ("K-", False), ("K-", True)]


def test_hid_drops_chords_for_the_keyboards_own_layers():
    strokes, previews = run_hid(["T-"], ["T-", "X26"], ["X26"], [], ["K-"], [])
    assert strokes == ["K-"]
    assert previews == [("T-", False), ("", False), ("K-", False), ("K-", True)]


def test_hid_first_up():
    strokes, previews = run_hid(["S1-", "T-"], ["T-"], ["T-", "-E"], [],
                                first_up_chord_send=True)
    assert strokes == ["S-T-", "T--E"]
    assert previews == [("S-T-", False), ("S-T-", True), ("T--E", False), ("T--E", True)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
