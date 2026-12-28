"""Replays packets captured from the Georgi with `cat /dev/cu.usbmodem02 | xxd -c 6`."""

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.machine.keymap import Keymap
from plover.registry import registry

from plover_georgi_incremental import (
    FINAL_ONLY,
    FULL_INCREMENTAL,
    GeorgiIncremental,
    decode_packet,
    split_final,
)

registry.update()
system.setup(DEFAULT_SYSTEM_NAME)

# Captured: press and release *.
ASTERISK = ["800008000000", "800008400000"]
# Captured: press S, press T, release one, release the other.
S_T_ROLL = ["804000000000", "805000000000", "805000000000", "805000400000"]
# Constructed: press S, press *, release S, pause (firmware trims to *),
# release *.
S_THEN_ASTERISK = ["804000000000", "804008000000", "804008000000",
                   "800008000000", "800008400000"]
# Constructed: hold S T, release T, pause (firmware trims to S), release S.
TRIM_TO_S = ["804000000000", "805000000000", "805000000000",
             "804000000000", "804000400000"]

UNDO = ["*"]


def run_machine(hex_packets, mode, previews=None):
    machine = GeorgiIncremental({"port": None, "mode": mode})
    machine._preview = None if previews is None else previews.append
    keymap = Keymap(GeorgiIncremental.get_keys(),
                    system.KEYS + GeorgiIncremental.get_actions())
    keymap.set_mappings(system.KEYMAPS["Gemini PR"])
    machine.set_keymap(keymap)
    strokes = []
    machine.add_stroke_callback(strokes.append)
    machine._ready = lambda: None
    machine._iter_packets = lambda size: iter(bytes.fromhex(p) for p in hex_packets)
    machine.run()
    return strokes


def test_decode():
    assert decode_packet(bytes.fromhex("800008000000")) == ["*1"]
    assert decode_packet(bytes.fromhex("805000400000")) == ["S1-", "T-", "pwr"]
    assert decode_packet(bytes.fromhex("000008000000")) is None  # no start bit
    assert decode_packet(bytes.fromhex("8000")) is None


def test_split_final():
    assert split_final(["S1-", "T-"]) == (False, ["S1-", "T-"])
    assert split_final(["S1-", "T-", "pwr"]) == (True, ["S1-", "T-"])


def test_final_only():
    assert run_machine(ASTERISK, FINAL_ONLY) == [["*"]]
    assert run_machine(S_T_ROLL, FINAL_ONLY) == [["S-", "T-"]]
    assert run_machine(ASTERISK + S_T_ROLL, FINAL_ONLY) == [["*"], ["S-", "T-"]]


def test_final_only_previews_partials():
    previews = []
    assert run_machine(S_T_ROLL, FINAL_ONLY, previews) == [["S-", "T-"]]
    # Partial chords go only to the preview; the final one only to the engine.
    # Then None on release, to dim the display.
    assert [p and p.steno_keys for p in previews] == [["S-"], ["S-", "T-"], ["S-", "T-"], None]


def test_incremental_has_no_preview():
    previews = []
    run_machine(S_T_ROLL, FULL_INCREMENTAL, previews)
    assert previews == []


def test_default_mode_is_final_only():
    machine = GeorgiIncremental({"port": None})
    assert machine._mode == FINAL_ONLY
    assert "mode" not in machine.serial_params


def test_incremental_roll():
    # S shows, then is replaced by ST; the final packet matches, so no retype.
    assert run_machine(S_T_ROLL, FULL_INCREMENTAL) == [
        ["S-"], UNDO, ["S-", "T-"],
    ]


def test_incremental_trim():
    # ST shown, trimmed to S after a pause; the final S matches, so no retype.
    assert run_machine(TRIM_TO_S, FULL_INCREMENTAL) == [
        ["S-"], UNDO, ["S-", "T-"], UNDO, ["S-"],
    ]


def test_incremental_lone_undo_waits_for_final():
    # A partial * is not shown (it would undo a real stroke); the final * is.
    assert run_machine(ASTERISK, FULL_INCREMENTAL) == [["*"]]
    # S shown, S* shown in its place, trimmed to *: S* is taken back and
    # nothing shown; the final * then goes through as a real undo.
    assert run_machine(S_THEN_ASTERISK, FULL_INCREMENTAL) == [
        ["S-"], UNDO, ["S-", "*"], UNDO, ["*"],
    ]


def test_invalid_packet_is_skipped():
    assert run_machine(["000008400000"] + ASTERISK, FINAL_ONLY) == [["*"]]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
