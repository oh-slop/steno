"""Tests for the Georgi Incremental machine and its preview engine.

Run with Plover's Python: python3 test_georgi_incremental.py
Packets are as captured from the Georgi with `cat /dev/cu.usbmodem02 | xxd -c 6`.
"""

import json
import os
import socket
import sys
import tempfile
import time

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.machine.keymap import Keymap
import site

from plover.registry import registry
from plover.steno_dictionary import StenoDictionary

from plover_georgi_incremental import GeorgiIncremental, decode_packet, split_final
from plover_georgi_incremental.hint_server import parse_hint
from plover_georgi_incremental.hints import (
    ERR_HUE,
    HINT_HUE,
    HintState,
    _to_oklch,
    with_hue,
)
from plover_georgi_incremental.options import add_options
from plover_georgi_incremental.preview_engine import (
    PreviewEngine,
    TerminalOutput,
    terminal_columns,
)
from plover_georgi_incremental.server import PreviewServer

# Plover's plugins, for the Lapwing system.
site.addsitedir(os.path.expanduser(
    "~/Library/Application Support/plover/plugins/mac/lib/python/site-packages"))
registry.update()
system.setup(DEFAULT_SYSTEM_NAME)

# Captured: press and release *.
ASTERISK = ["800008000000", "800008400000"]
# Captured: press S, press T, release one, release the other.
S_T_ROLL = ["804000000000", "805000000000", "805000000000", "805000400000"]

OPTIONS = {"undo_levels": 100, "space_placement": "Before Output",
           "start_attached": False, "start_capitalized": False}
WORDS = {("TEFT",): "test", ("TEFTS",): "tests", ("KAT",): "cat",
         ("KAT", "HROG"): "catalog", ("HROG",): "log"}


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
    machine._preview = lambda stroke, released=False: previews.append(
        (stroke.steno_keys, released))
    machine._server = server
    machine._ready = lambda: None
    machine._iter_packets = lambda size: iter(bytes.fromhex(p) for p in hex_packets)
    machine.run()
    return strokes, previews, server.sent


class Screen:
    """Just enough of a terminal to apply the preview engine's output."""

    def __init__(self):
        self.lines, self.row, self.col = [[]], 0, 0
        self.raw = ""

    def feed(self, text):
        self.raw += text
        i = 0
        while i < len(text):
            if text.startswith("\x1b[A", i):
                self.row = max(0, self.row - 1)
                i += 3
                continue
            if text.startswith("\x1b[K", i):
                del self.lines[self.row][self.col:]
                i += 3
                continue
            c = text[i]
            i += 1
            if c == "\b":
                self.col = max(0, self.col - 1)
            elif c == "\r":
                self.col = 0
            elif c == "\n":
                self.row += 1
                if self.row == len(self.lines):
                    self.lines.append([])
            else:
                line = self.lines[self.row]
                line.extend(" " * (self.col - len(line)))
                if self.col < len(line):
                    line[self.col] = c
                else:
                    line.append(c)
                self.col += 1

    @property
    def text(self):
        return "\n".join("".join(l).rstrip() for l in self.lines[: self.row + 1])


def make_engine(words=WORDS):
    screen = Screen()
    engine = PreviewEngine(screen.feed)
    d = StenoDictionary()
    d.update(words)
    engine.configure(DEFAULT_SYSTEM_NAME, [d], OPTIONS)
    return engine, screen


def delta(screen, step):
    before = len(screen.raw)
    step()
    return screen.raw[before:]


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


# --- training hints --------------------------------------------------------

def test_hint_state():
    state = HintState()
    state.release(["S-", "T-"])
    assert (state.expected, state.shown) == (None, None)
    state.set([["T-", "P-"]])
    assert (state.expected, state.shown) == (None, {"T-", "P-"})
    state.press()
    state.release(["T-", "P-"])  # stays until the next request
    assert (state.expected, state.shown) == ({"T-", "P-"}, {"T-", "P-"})
    state.set([["#"]])  # the released chord is still checked against the old hint
    assert (state.expected, state.shown) == ({"T-", "P-"}, {"#"})
    state.release(["#"])
    assert state.shown is None


def test_hint_outline():
    state = HintState()

    def after(*chords):
        """The hint after each chord, in an outline of A-, O- and -E."""
        state.set([["A-"], ["O-"], ["-E"]])
        shown = []
        for chord in chords:
            state.release([chord])
            shown.append("".join(state.shown or ["none"]))
        return shown

    assert after("A-", "O-", "-E", "A-") == ["O-", "-E", "A-", "O-"]
    assert after("S-", "*", "A-") == ["*", "A-", "O-"]  # wrong first stroke
    assert after("A-", "S-", "*", "O-") == ["O-", "*", "O-", "-E"]  # or second
    assert after("S-", "A-", "*", "*") == ["*", "*", "*", "A-"]
    assert after("A-", "O-", "*", "*", "*") == ["O-", "-E", "O-", "A-", "A-"]
    assert after("A-", "S-", "#", "A-") == ["O-", "*", "none", "none"]
    # Setting a hint starts afresh; a * in the outline is a stroke like others.
    state.set([["A-"]])
    state.release(["S-"])
    state.set([["*"], ["O-"]])
    assert state.shown == {"*"}
    state.release(["*"])
    assert state.shown == {"O-"}


def test_parse_hint():
    assert parse_hint("") is None
    assert parse_hint("TPAO") == [["T-", "P-", "A-", "O-"]]
    assert parse_hint("%23") == [["#"]]
    assert parse_hint("-T") == [["-T"]]
    for query in ("TPAO/-T", "TPAO%2F-T", "TPAO%20-T"):
        assert parse_hint(query) == [["T-", "P-", "A-", "O-"], ["-T"]], query
    for bad in ("hello", "EA", "-", "T=1", "/", "TPAO/", "TPAO//-T", "TPAO/hello"):
        try:
            outline = parse_hint(bad)
        except ValueError:
            continue
        raise AssertionError((bad, outline))


def test_display_without_settings_tables_is_left_alone():
    from types import ModuleType
    from unittest import mock

    package, layout_config = ModuleType("d"), ModuleType("d.layout_config")
    layout_config.CONFIG_ITEMS = {}
    package.layout_config = layout_config
    with mock.patch.dict(sys.modules, {
            "plover_svg_layout_display": package,
            "plover_svg_layout_display.layout_config": layout_config}):
        add_options()  # logs a warning, but doesn't fail
    assert layout_config.CONFIG_ITEMS == {}


def test_hues_keep_lightness_and_chroma():
    for purple in ("#7109aa", "#e9d9f2"):
        light, chroma, _ = _to_oklch(purple)
        for hue in (HINT_HUE, ERR_HUE):
            l2, c2, h2 = _to_oklch(with_hue(purple, hue))
            assert abs(l2 - light) < 0.01, (purple, hue)
            assert abs((h2 - hue + 180) % 360 - 180) < 3, (purple, hue, h2)
            assert c2 < chroma + 0.005, (purple, hue)
            # The outline's chroma is out of sRGB's reach at the err hue.
            if (purple, hue) != ("#7109aa", ERR_HUE):
                assert abs(c2 - chroma) < 0.005, (purple, hue)
    assert with_hue("none", HINT_HUE) == "none"


# --- preview engine --------------------------------------------------------

TEFT = ["T-", "-E", "-F", "-T"]


def test_preview_retypes_only_the_changed_suffix():
    engine, screen = make_engine()
    assert delta(screen, lambda: engine.packet(TEFT, False)) == " test"
    # Adding -S: "test" -> "tests" types just "s", no backspaces.
    assert delta(screen, lambda: engine.packet(TEFT + ["-S"], False)) == "s"
    # Final packet matching what is shown: nothing to change.
    assert delta(screen, lambda: engine.packet(TEFT + ["-S"], True)) == ""
    assert screen.text == " tests"


def test_preview_partial_joins_multistroke_entry():
    engine, screen = make_engine()
    engine.packet(["K-", "A-", "-T"], False)
    engine.packet(["K-", "A-", "-T"], True)
    # HROG after KAT makes "catalog": only "alog" is typed.
    out = delta(screen, lambda: engine.packet(["H-", "R-", "O-", "-G"], False))
    assert out == "alog", repr(out)
    assert screen.text == " catalog"


def test_preview_released_key_is_taken_back():
    engine, screen = make_engine()
    engine.packet(TEFT + ["-S"], False)
    assert screen.text == " tests"
    # Paused, firmware trims the chord to TEFT: one backspace.
    out = delta(screen, lambda: engine.packet(TEFT, False))
    assert out == "\b \b", repr(out)
    engine.packet(TEFT, True)
    assert screen.text == " test"


def test_preview_partial_undo_waits_for_final():
    engine, screen = make_engine()
    engine.packet(TEFT, False)
    engine.packet(TEFT, True)
    # A partial * is not undone yet...
    assert delta(screen, lambda: engine.packet(["*"], False)) == ""
    assert screen.text == " test"
    # ...the final one is.
    engine.packet(["*"], True)
    assert screen.text == ""


def test_preview_shows_commands_and_key_combos_as_text():
    engine, screen = make_engine({("PHRO*F",): "{PLOVER:SUSPEND}",
                                  ("R-R",): "{#Return}", ("KAT",): "cat",
                                  ("SP",): "{^ ^}", ("TK-LS",): "{#}"})
    for keys in (["P-", "H-", "R-", "O-", "*", "-F"], ["R-", "-R"], ["K-", "A-", "-T"]):
        engine.packet(keys, True)
    assert screen.text == " {PLOVER:SUSPEND} {#Return} cat", repr(screen.text)
    # Other metas still format as usual; an empty {#} shows nothing.
    engine.packet(["S-", "P-"], True)
    engine.packet(["T-", "K-", "-L", "-S"], True)
    engine.packet(["K-", "A-", "-T"], True)
    assert screen.text.endswith(" cat cat"), repr(screen.text)


def test_preview_command_shown_in_a_partial_is_taken_back():
    engine, screen = make_engine({("R-R",): "{#Return}", ("R-RS",): "rrs"})
    engine.packet(["R-", "-R"], False)
    assert screen.text == " {#Return}"
    engine.packet(["R-", "-R", "-S"], False)
    assert screen.text == " rrs", repr(screen.text)


def test_preview_take_back_does_not_use_the_undo_stroke():
    """In Lapwing `*` is a word delete, not undo: taking back must not type it."""
    if "Lapwing" not in [p.name for p in registry.list_plugins("system")]:
        print("skipped: Lapwing system not installed")
        return
    screen = Screen()
    engine = PreviewEngine(screen.feed)
    d = StenoDictionary()
    d.update({("*",): "{#Alt_L(BackSpace)}{^}", ("SKWH",): "{^}  {^}",
              ("SKWH*",): "{^}  {^}{-|}", ("KAT",): "cat"})
    try:
        engine.configure("Lapwing", [d], OPTIONS)
        engine.packet(["K-", "A-", "-T"], True)
        skwh = ["S-", "K-", "W-", "H-"]
        for _ in range(4):
            engine.packet(skwh, False)
            engine.packet(skwh + ["*"], False)
        engine.packet(skwh, False)
        assert screen.text == " cat", repr(screen.text)
        assert [t.english for t in engine.translator.get_state().translations] == [
            "cat", "{^}  {^}"]
        # Releasing everything without a final takes the chord back too.
        engine.packet([], False)
        assert [t.english for t in engine.translator.get_state().translations] == ["cat"]
    finally:
        system.setup(DEFAULT_SYSTEM_NAME)


def test_preview_take_back_restores_replaced_translations():
    engine, screen = make_engine()
    engine.packet(["K-", "A-", "-T"], True)
    for _ in range(3):  # HROG joins KAT into "catalog", then is taken back
        engine.packet(["H-", "R-", "O-", "-G"], False)
        engine.packet(["H-", "R-", "O-"], False)
    assert [t.english for t in engine.translator.get_state().translations][0] == "cat"
    engine.packet([], False)
    assert screen.text == " cat", repr(screen.text)
    assert [t.english for t in engine.translator.get_state().translations] == ["cat"]


def test_terminal_backspace_across_line_break():
    screen = Screen()
    out = TerminalOutput(screen.feed, wrap=10)
    out.send_string("one\ntwo")
    out.send_backspaces(4)  # "two" and the line break
    assert screen.text == "one"
    out.send_string(" more")
    assert screen.text == "one more"


def test_terminal_wraps_long_lines():
    screen = Screen()
    out = TerminalOutput(screen.feed, wrap=5)
    out.send_string("abcdefgh")
    assert screen.text == "abcde\nfgh"
    # The wrap is not part of the text: 4 backspaces leave "abcd".
    out.send_backspaces(4)
    assert screen.text == "abcd"
    out.send_string("XY\nZ")
    assert screen.text == "abcdX\nY\nZ"
    out.send_backspaces(3)  # Z, the newline, Y; the wrap is free
    assert screen.text == "abcdX"


def test_terminal_columns_from_the_terminal():
    assert terminal_columns("24 79") == 79  # stty size
    assert terminal_columns("100") == 100
    assert terminal_columns("hello") is None
    assert terminal_columns("") is None
    screen = Screen()
    out = TerminalOutput(screen.feed)
    out.set_columns(12)  # wraps one short: 11 per line
    out.send_string("abcdefghijklmn")
    assert screen.text == "abcdefghijk\nlmn"  # no space: breaks in the word


def test_terminal_wraps_between_words():
    screen = Screen()
    out = TerminalOutput(screen.feed, wrap=12)
    out.send_string(" one two three")
    assert screen.text == " one two\nthree"
    # The wrap costs no backspace: 6 erase "three" and the space before it.
    out.send_backspaces(6)
    assert screen.text == " one two"
    out.send_string(" four")
    assert screen.text == " one two\nfour" or screen.text == " one two four"


# --- socket, with a real preview engine process ----------------------------

def test_socket_end_to_end():
    tmp = tempfile.mkdtemp(prefix="georgi")
    words = os.path.join(tmp, "words.json")
    with open(words, "w") as f:
        json.dump({"TEFT": "test", "TEFTS": "tests"}, f)
    cfg = os.path.join(tmp, "plover.cfg")
    with open(cfg, "w") as f:
        f.write("[System]\nname = English Stenotype\n\n[System: English Stenotype]\n"
                "dictionaries = " + json.dumps([{"enabled": True, "path": words}]) + "\n")
    path = os.path.join(tmp, "p.sock")
    server = PreviewServer(path, [sys.executable, "-m",
                                  "plover_georgi_incremental.preview_engine", cfg])
    server.start()
    try:
        client = socket.socket(socket.AF_UNIX)
        client.connect(path)
        client.settimeout(0.2)
        screen = Screen()

        def read_until(text):
            deadline = time.time() + 10
            while text not in screen.text:
                assert time.time() < deadline, repr(screen.raw)
                try:
                    screen.feed(client.recv(4096).decode())
                except socket.timeout:
                    pass

        read_until("[English Stenotype]")
        for keys, final in ((TEFT, False), (TEFT + ["-S"], False), (TEFT + ["-S"], True)):
            server.send(keys, final)
        read_until("tests")
        assert screen.text.endswith(" tests"), repr(screen.text)
        # The terminal sends its size, as `stty size` would: 20 columns.
        client.sendall(b"24 20\n")
        time.sleep(0.3)
        for _ in range(6):
            server.send(TEFT, True)
        deadline = time.time() + 10
        while screen.text.count("test") < 7:
            assert time.time() < deadline, repr(screen.raw)
            try:
                screen.feed(client.recv(4096).decode())
            except socket.timeout:
                pass
        lines = screen.text.splitlines()[1:]
        assert all(len(line) <= 19 for line in lines), lines
        assert len(lines) > 1, lines
        # Wrapped between words, not inside one.
        assert all(w in ("test", "tests") for line in lines for w in line.split()), lines
        # Disconnecting ends the engine process.
        client.close()
        deadline = time.time() + 10
        while server.engine_count:
            assert time.time() < deadline, "engine did not exit"
            time.sleep(0.05)
    finally:
        server.stop()
    assert not os.path.exists(path)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
