"""Tests for the live machines.

Run with Plover's Python: python3 test_georgi_incremental.py
Gemini packets are as captured from the Georgi with
`cat /dev/cu.usbmodem02 | xxd -c 6`.
"""

import json
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.machine.keymap import Keymap
from plover.machine.plover_hid import STENO_KEY_CHART
from plover.registry import registry

from plover_georgi_incremental import GeorgiIncremental, decode_packet, split_final
from plover_georgi_incremental import hid_live
from plover_georgi_incremental.hid_live import PloverHidLive
from plover_georgi_incremental.recorder import Recorder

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
    """(strokes to Plover, previews) for reports with these keys down.

    A number instead of keys is a pause, in seconds."""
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
    thread = threading.Thread(target=machine.run)
    thread.start()
    for keys in chords:
        if isinstance(keys, float):
            time.sleep(keys)
            continue
        state = sum(1 << (63 - STENO_KEY_CHART.index(k)) for k in keys)
        machine._report_queue.put(b"\x50" + state.to_bytes(8, "big"))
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


def test_hid_drops_released_keys_after_a_pause():
    strokes, previews = run_hid(["T-", "K-"], ["T-"], 0.3, ["T-", "-P"], [],
                                release_idle_ms=100)
    assert strokes == ["T--P"]
    assert previews == [("T-K-", False), ("T-", False), ("T--P", False), ("T--P", True)]


def test_hid_pause_restarts_with_each_change():
    # 0.25 s after K is released, but never 0.4 s without a change.
    strokes, _ = run_hid(["T-", "K-", "W-"], ["T-", "W-"], 0.15, ["T-"], 0.1, [],
                         release_idle_ms=400)
    assert strokes == ["T-K-W-"]


def test_hid_pause_with_all_keys_held_or_none_changes_nothing():
    strokes, previews = run_hid(["T-", "K-"], 0.2, [], 0.2, release_idle_ms=50)
    assert strokes == ["T-K-"]
    assert previews == [("T-K-", False), ("T-K-", True)]


def test_hid_release_on_idle_can_be_turned_off():
    strokes, _ = run_hid(["T-", "K-"], ["T-"], 0.2, [], release_idle_ms=0)
    assert strokes == ["T-K-"]


def test_hid_layer_chord_stays_dropped_after_a_pause():
    strokes, _ = run_hid(["T-", "X26"], ["X26"], 0.2, ["X26", "K-"], [],
                         release_idle_ms=50)
    assert strokes == []


def test_hid_double_tap_repeat():
    strokes, _ = run_hid(["T-"], [], ["T-"], 0.2, [], double_tap_repeat=True,
                         repeat_delay_ms=50, repeat_interval_ms=20)
    assert len(strokes) > 3 and set(strokes) == {"T-"}


def test_hid_idle_option():
    assert PloverHidLive.get_option_info()["release_idle_ms"][0] == 500
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    options = {f"{c.__module__}:{c.__name__}" for c in PloverHidLive.mro()}
    plugins = {p.name: p.obj for p in registry.list_plugins("gui.qt.machine_option")
               if p.name in options}
    widget = plugins["plover_georgi_incremental.hid_live:PloverHidLive"]()
    changes = []
    widget.valueChanged.connect(lambda v: changes.append(dict(v)))
    widget.setValue({k: v[0] for k, v in PloverHidLive.get_option_info().items()})
    assert widget.release_idle_ms.text() == "500"
    widget.release_idle_ms.textEdited.emit("250")  # as if typed
    assert changes[-1]["release_idle_ms"] == 250
    assert changes[-1]["repeat_delay_ms"] == 200


def test_hid_first_up():
    strokes, previews = run_hid(["S1-", "T-"], ["T-"], ["T-", "-E"], [],
                                first_up_chord_send=True)
    assert strokes == ["S-T-", "T--E"]
    assert previews == [("S-T-", False), ("S-T-", True), ("T--E", False), ("T--E", True)]


# --- recording ---------------------------------------------------------------

def make_recorder(**options):
    """A recorder in a new folder, and the list of its changes."""
    changes = []
    folder = Path(tempfile.mkdtemp()) / "recordings"

    def on_change(active, available):
        if active != (changes[-1] if changes else False):
            changes.append(active)

    return Recorder(on_change, folder=folder, **options), changes


def recorded(recorder):
    files = list(recorder._folder.glob("*.jsonl"))
    assert len(files) == 1, files
    return [json.loads(line) for line in files[0].read_text().splitlines()]


def test_recording_a_stroke():
    recorder, changes = make_recorder()
    recorder.machine_started(240, {})
    recorder.start()
    recorder.start()  # nothing more
    original, hid_live.recorder = hid_live.recorder, recorder
    try:
        run_hid(["S1-"], ["S1-", "T-"], [])
    finally:
        hid_live.recorder = original
    recorder.machine_started(300, {})
    recorder.stop()
    recorder.stop()
    recorder.keys(1)  # not recorded any more
    assert changes == [True, False]
    events = [e for e in recorded(recorder) if "hint" not in e]
    assert [e.get("idle", e.get("keys")) for e in events] == [240, ["S1-"], ["S1-", "T-"], [], 300]
    times = [e["t"] for e in events]
    assert times == sorted(times) and abs(times[-1] - time.monotonic()) < 5


def test_recording_notes_the_keymap_and_its_changes():
    recorder, _ = make_recorder()
    machine = PloverHidLive({k: v[0] for k, v in PloverHidLive.get_option_info().items()})
    actions = system.KEYS + PloverHidLive.get_actions()

    def keymap(mappings):
        made = Keymap(PloverHidLive.get_keys(), actions)
        made.set_mappings(mappings)
        return made

    original, hid_live.recorder = hid_live.recorder, recorder
    base = hid_live.PloverHid
    real = base.start_capture, base.stop_capture
    base.start_capture = base.stop_capture = lambda self: None  # no keyboard
    machine._visualizers = SimpleNamespace(start=lambda: None, stop=lambda: None)
    try:
        machine.set_keymap(keymap({"S-": ("S1-", "S2-"), "no-op": ("X1",)}))
        machine.start_capture()
        recorder.start()
        machine.set_keymap(keymap({"#": ("S1-",), "S-": ("S2-",)}))
        machine.stop_capture()
        recorder.stop()
    finally:
        base.start_capture, base.stop_capture = real
        hid_live.recorder = original
    assert [e["buttons"] for e in recorded(recorder) if "buttons" in e] == [
        {"S1-": "S-", "S2-": "S-"}, {"S1-": "#", "S2-": "S-"}]


def test_recording_hints():
    from plover_svg_layout_display.hint_feed import HintFeed
    from plover_svg_layout_display import hint_feed
    original, hint_feed.feed = hint_feed.feed, HintFeed()
    try:
        recorder, _ = make_recorder()
        recorder.machine_started(240, {})
        recorder.start()
        time.sleep(0.05)
        hint_feed.feed.publish(["T-"], [["T-"], ["K-"]])
        time.sleep(0.1)
        recorder.stop()
    finally:
        hint_feed.feed = original
    assert [e["hint"] for e in recorded(recorder) if "hint" in e] == [[], ["T-"]]


def test_recording_stops_by_itself():
    recorder, changes = make_recorder(max_hours=0.5 / 3600)
    recorder.machine_started(240, {})
    recorder.start()
    assert recorder.active
    time.sleep(2.5)
    assert not recorder.active and changes == [True, False]


def test_recording_needs_plover_hid_live():
    recorder, changes = make_recorder()
    recorder.start()
    recorder.machine_started(240, {})
    recorder.machine_stopped()
    recorder.start()
    assert not recorder.active and changes == []


def test_record_commands():
    from plover_georgi_incremental import recorder as module
    commands = {c: registry.get_plugin("command", c).obj
                for c in ("record_start", "record_stop", "record_toggle")}
    original = module.recorder
    module.recorder, changes = make_recorder()
    try:
        module.recorder.machine_started(240, {})
        for name in ("start", "stop", "toggle", "toggle"):
            commands["record_" + name](None, "")
    finally:
        module.recorder = original
    assert changes == [True, False, True, False]


def test_record_sign_on_tray_icon():
    from PySide6.QtWidgets import QApplication
    from plover.gui_qt.trayicon import TrayIcon
    from plover_georgi_incremental import tray
    app = QApplication.instance() or QApplication([])
    icon = TrayIcon()
    shown = []
    icon._enabled = True  # without putting it in the menu bar
    icon._trayicon = SimpleNamespace(setIcon=shown.append, setToolTip=lambda text: None)
    window = SimpleNamespace(_trayicon=icon)
    plain = dict(icon._state_icons)
    icon.update_machine_state("Plover HID Live", "connected")
    tray.set_recording([SimpleNamespace(), window], True)
    signs = icon._state_icons
    assert set(signs) == set(plain)
    assert all(i.isMask() and not i.pixmap(22, 22).isNull() for i in signs.values())
    icon.update_output(True)
    tray.set_recording([window], False)
    assert [i.cacheKey() for i in shown] == [i.cacheKey() for i in (
        plain["disabled"], signs["disabled"], signs["enabled"], plain["enabled"])]
    # From another thread, through the event loop.
    calls = []
    original, tray.set_recording = tray.set_recording, lambda widgets, on: calls.append(
        (on, threading.current_thread() is threading.main_thread()))
    try:
        thread = threading.Thread(target=tray.show_recording, args=(True, True))
        thread.start()
        thread.join()
        app.processEvents()
    finally:
        tray.set_recording = original
    assert calls == [(True, True)]


def test_record_menu_item():
    from PySide6.QtWidgets import QApplication, QMainWindow, QMenu
    from plover_georgi_incremental import recorder as module, tray
    app = QApplication.instance() or QApplication([])
    window = QMainWindow()
    window._trayicon = None
    menu = QMenu(window)
    menu.setObjectName("menu_Tools")
    menu.addAction("Lookup")
    assert not tray.update_menu([SimpleNamespace()], False, True)  # no main window yet
    recorder, changes = make_recorder()
    recorder._on_change = tray.show_recording  # as in Plover
    original, module.recorder = module.recorder, recorder
    try:
        recorder.machine_started(240, {})
        app.processEvents()
        action = menu.actions()[-1]
        look = lambda: (action.isChecked(), action.isEnabled())
        assert action.text() == "Record Strokes" and action.isCheckable()
        assert look() == (False, True)
        action.trigger()
        app.processEvents()
        assert recorder.active and look() == (True, True)
        recorder.stop()  # by the stroke
        app.processEvents()
        assert look() == (False, True)
        recorder.start()
        app.processEvents()
        assert look() == (True, True)
        action.trigger()
        app.processEvents()
        assert not recorder.active and look() == (False, True)
        recorder._folder = Path(__file__) / "not a folder"
        action.trigger()  # cannot start, so not checked either
        app.processEvents()
        assert not recorder.active and look() == (False, True)
        recorder.machine_stopped()
        app.processEvents()
        assert look() == (False, False)
        assert len(menu.actions()) == 3  # added once, after a separator
    finally:
        module.recorder = original
        window.deleteLater()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
