"""Tests for the preview engine and its socket.

Run with Plover's Python: PYTHONPATH=. python3 test/test_terminal.py
"""

import json
import os
import pty
import select
import signal
import site
import socket
import subprocess
import sys
import tempfile
import termios
import time

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.registry import registry
from plover.steno_dictionary import StenoDictionary

from plover_terminal_visualizer.engine import (
    PreviewEngine,
    TerminalOutput,
    terminal_columns,
)
from plover_terminal_visualizer.server import PreviewServer

# Plover's plugins, for the Lapwing system.
site.addsitedir(os.path.expanduser(
    "~/Library/Application Support/plover/plugins/mac/lib/python/site-packages"))
registry.update()
system.setup(DEFAULT_SYSTEM_NAME)

OPTIONS = {"undo_levels": 100, "space_placement": "Before Output",
           "start_attached": False, "start_capitalized": False}
WORDS = {("TEFT",): "test", ("TEFTS",): "tests", ("KAT",): "cat",
         ("KAT", "HROG"): "catalog", ("HROG",): "log"}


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

def make_server():
    tmp = tempfile.mkdtemp(prefix="georgi")
    words = os.path.join(tmp, "words.json")
    with open(words, "w") as f:
        json.dump({"TEFT": "test", "TEFTS": "tests"}, f)
    cfg = os.path.join(tmp, "plover.cfg")
    with open(cfg, "w") as f:
        f.write("[System]\nname = English Stenotype\n\n[System: English Stenotype]\n"
                "dictionaries = " + json.dumps([{"enabled": True, "path": words}]) + "\n")
    path = os.path.join(tmp, "p.sock")
    return path, PreviewServer(
        path, [sys.executable, "-m", "plover_terminal_visualizer.engine", cfg])


def test_socket_end_to_end():
    path, server = make_server()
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


def test_client_waits_and_reconnects():
    path, server = make_server()
    client = os.path.join(os.path.dirname(__file__), "..", "terminal_preview.py")
    master, slave = pty.openpty()
    before = termios.tcgetattr(slave)
    process = subprocess.Popen([sys.executable, client, path],
                               stdin=slave, stdout=slave, start_new_session=True)
    screen = Screen()

    def read_until(condition):
        deadline = time.time() + 10
        while not condition(screen.text):
            assert time.time() < deadline, repr(screen.raw)
            if select.select([master], [], [], 0.2)[0]:
                screen.feed(os.read(master, 4096).decode())

    def waiting(text):
        return text.endswith("[waiting for Plover...]")

    try:
        read_until(waiting)  # Started before Plover.
        for restart in range(2):
            server.start()
            read_until(lambda text: "waiting" not in text)
            if restart == 0:
                read_until(lambda text: "[English Stenotype]" in text)
            while not server.engine_count:
                time.sleep(0.01)
            server.send(TEFT, False)
            read_until(lambda text: text.count("test") == restart + 1)
            # The system is named once, as it stays the same.
            assert screen.text.count("[English Stenotype]") == 1, repr(screen.text)
            server.stop()
            read_until(waiting)
            # On its own line, and what was there stays.
            assert screen.text.splitlines()[-2].endswith("test"), repr(screen.text)
        with open(os.path.join(os.path.dirname(path), "plover.cfg"), "w") as f:
            f.write("[System]\nname = Lapwing\n\n[System: Lapwing]\ndictionaries = []\n")
        server.start()
        read_until(lambda text: text.endswith("[Lapwing]\n"))
        assert process.poll() is None
        process.send_signal(signal.SIGINT)
        assert process.wait(5) == 0
        after = termios.tcgetattr(slave)
        after[3] &= ~termios.PENDIN  # macOS sets it when ICANON comes back.
        assert after == before
    finally:
        process.kill()
        process.wait()
        server.stop()
        os.close(master)
        os.close(slave)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
