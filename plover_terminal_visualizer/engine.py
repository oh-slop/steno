"""Preview engine: a second Plover translator that writes to a terminal.

Run as its own process by the Georgi Incremental machine for each
connection to its preview socket:

    python3 -m plover_georgi_incremental.preview_engine [PLOVER_CFG] SOCKET_FD

It reads one JSON object per line on stdin, one per Georgi packet:
{"keys": [steno keys], "final": bool}. Partial chords are translated
provisionally and replaced as the chord changes; Plover's formatter works
out the shortest change, so only the changed end of the text is erased
(with terminal backspaces) and retyped.

It is kept apart from the main engine: its own translator, formatter and
copies of the dictionaries, in its own process. Key combinations and
Plover commands are not run: they are shown as their raw dictionary text,
such as {#Return} or {PLOVER:SUSPEND}. Nothing is logged to Plover's log, and the
configuration is only read, never written. It reloads the system and
dictionaries when plover.cfg or a dictionary file changes, and exits when
the connection closes or stdin ends.
"""

import json
import os
import select
import socket
import sys

from wcwidth import wcswidth

# Visual line width: longer lines are wrapped here, so that backspacing
# never has to cross a line wrapped by the terminal itself, which it can't.
# The terminal can send its size as a line, e.g. `stty size` output
# ("ROWS COLS") or just "COLS"; this default suits narrow terminals.
WRAP = 60
MIN_WRAP = 10
# Visual lines remembered for backspacing across line breaks.
KEEP_LINES = 50


def text_width(text):
    width = wcswidth(text)
    return len(text) if width < 0 else width


class TerminalOutput:
    """Plover output to a terminal: text, backspaces, nothing else.

    Tracks the visual lines written, to erase across line breaks: a
    backspace at the start of a line moves up and redraws the line above.
    A line break is one character of Plover's text if it came from a
    newline, and none if it was added here to wrap a long line.
    """

    def __init__(self, write, wrap=WRAP):
        self._write = write
        self._wrap = wrap
        self._lines = [""]
        # For each line after the first: did a newline (not a wrap) start it?
        self._newline_before = []

    def send_backspaces(self, count):
        out = []
        while count > 0:
            line = self._lines[-1]
            if line:
                n = min(count, len(line))
                width = text_width(line[-n:])
                self._lines[-1] = line[:-n]
                out.append("\b" * width + " " * width + "\b" * width)
                count -= n
            elif len(self._lines) > 1:
                # Erase the line break: go up and redraw the line above.
                self._lines.pop()
                if self._newline_before.pop():
                    count -= 1
                out.append("\x1b[A\r\x1b[K" + self._lines[-1])
            else:
                break
        # A wrapped line left empty goes too: back to the end of the line above.
        while len(self._lines) > 1 and not self._lines[-1] and not self._newline_before[-1]:
            self._lines.pop()
            self._newline_before.pop()
            out.append("\x1b[A\r\x1b[K" + self._lines[-1])
        self._write("".join(out))

    def send_string(self, text):
        out = []
        for i, part in enumerate(text.split("\n")):
            if i:
                self._new_line(out, newline=True)
            for char in part:
                if text_width(self._lines[-1] + char) > self._wrap:
                    self._wrap_line(out)
                self._lines[-1] += char
                out.append(char)
        self._write("".join(out))

    def _wrap_line(self, out):
        """Start a wrapped line, taking along the word being typed, if any."""
        line = self._lines[-1]
        space = line.rfind(" ")
        word = line[space + 1:] if space >= 0 else ""
        if word and space > 0:
            width = text_width(word)
            out.append("\b" * width + " " * width + "\b" * width)
            self._lines[-1] = line[: space + 1]
        else:
            word = ""  # No space to break at: break inside the word.
        self._new_line(out, newline=False)
        self._lines[-1] = word
        out.append(word)

    def _new_line(self, out, newline):
        self._lines.append("")
        self._newline_before.append(newline)
        if len(self._lines) > KEEP_LINES:
            del self._lines[0]
            del self._newline_before[0]
        out.append("\r\n")

    def set_columns(self, columns):
        """Fit lines in a terminal `columns` wide.

        Wraps one column short of it: a full-width line leaves some
        terminals waiting to wrap, where a backspace misbehaves.
        """
        self._wrap = max(MIN_WRAP, columns - 1)

    def send_key_combination(self, combination):
        pass  # Shown as text instead: see show_commands_as_text.

    def send_engine_command(self, command):
        pass  # Shown as text instead: see show_commands_as_text.

    def reset(self):
        """Forget the lines written: backspacing stops at this point."""
        self._lines = [""]
        self._newline_before = []

    @property
    def at_line_start(self):
        return self._lines[-1] == ""


def show_commands_as_text():
    """Make the formatter show key combos and commands as their raw text.

    An atom such as {#Return} or {PLOVER:SUSPEND} is formatted as the
    literal text "{#Return}" instead of an action, so it is never run, and
    it is erased like any other text when its stroke is undone. This
    changes Plover's formatter for this whole process: only for the
    preview engine's own process.
    """
    from plover import formatting

    original = formatting._atom_to_action
    if getattr(original, "shows_commands_as_text", False):
        return

    def atom_to_action(atom, ctx):
        action = original(atom, ctx)
        if action.combo or action.command:
            literal = atom.strip().replace("{", "\\{").replace("}", "\\}")
            action = original(literal, ctx)
        return action

    atom_to_action.shows_commands_as_text = True
    formatting._atom_to_action = atom_to_action


class PreviewEngine:
    """Translates Georgi packets incrementally into a TerminalOutput."""

    def __init__(self, write):
        from plover.formatting import Formatter
        from plover.translation import Translator

        show_commands_as_text()
        self.output = TerminalOutput(write)
        self.formatter = Formatter()
        self.formatter.set_output(self.output)
        self.translator = Translator()
        self.translator.add_listener(self.formatter.format)
        # Actions of the partial chord currently translated, if any, and
        # the translator's history from before it was.
        self._shown = None
        self._before = None

    def configure(self, system_name, dictionaries, config):
        """Use `system_name` and `dictionaries`; `config` maps Plover options."""
        from plover import system

        system.setup(system_name)
        self.translator.get_dictionary().set_dicts(dictionaries)
        self.translator.set_min_undo_length(config["undo_levels"])
        self.formatter.set_space_placement(config["space_placement"])
        self.formatter.start_attached = config["start_attached"]
        self.formatter.start_capitalized = config["start_capitalized"]

    def restart(self):
        """Start afresh, after a system change: nothing to undo or erase."""
        self.translator.clear_state()
        self.output.reset()
        self._shown = None
        self._before = None

    def packet(self, keys, final):
        """Show the chord `keys`; `final` when all keys are released."""
        from plover.steno import Stroke

        if keys != self._shown:
            self._take_back()
            if keys and final:
                self.translator.translate_stroke(Stroke.from_keys(keys))
            # A partial undo stroke would undo real text: wait for the final.
            elif keys and not Stroke.from_keys(keys).is_correction:
                self._before = list(self.translator.get_state().translations)
                self.translator.translate_stroke(Stroke.from_keys(keys))
                self._shown = keys
        if final:
            # What is shown is now the real stroke: keep it.
            self._shown = None
            self._before = None
        # One flush per packet: the formatter sees the take-back and the new
        # chord together, and only retypes what changed.
        self.translator.flush()

    def _take_back(self):
        """Put the translator back as it was before the partial chord.

        Undoes the translations the chord added and redoes the ones it
        replaced, as Plover's own undo does. Unlike translating the undo
        stroke, this works whatever the system's undo stroke is (in Lapwing,
        `*` is a word delete), and for chords that ran a macro.
        """
        if self._before is None:
            return
        before, self._before, self._shown = self._before, None, None
        now = self.translator.get_state().translations
        # The translator may have trimmed old history from the start since:
        # line the two up at the first old translation still there. If none
        # is, the chord replaced them all (the history is far longer than
        # the chord can reach, so nothing was trimmed).
        kept = {id(t) for t in now}
        start = next((i for i, t in enumerate(before) if id(t) in kept), 0)
        before = before[start:]
        common = 0
        while common < min(len(before), len(now)) and before[common] is now[common]:
            common += 1
        self.translator._undo(*now[common:])
        self.translator._do(*before[common:])


class ConfigWatcher:
    """Loads Plover's system and dictionaries, and notices changes to them."""

    def __init__(self, config_file):
        self._config_file = config_file
        self._stamp = None
        self.system_name = None

    def _files(self, config):
        return [self._config_file] + [d.path for d in config["dictionaries"] if d.enabled]

    @staticmethod
    def _mtimes(paths):
        stamp = []
        for path in paths:
            try:
                stamp.append((path, os.stat(path).st_mtime_ns))
            except OSError:
                stamp.append((path, None))
        return tuple(stamp)

    def changed(self):
        return self._stamp is None or self._mtimes(p for p, _ in self._stamp) != self._stamp

    def load(self, engine, notice):
        """(Re)configure `engine`; call `notice(text)` to tell the user."""
        from plover import system
        from plover.config import Config
        from plover.dictionary.base import load_dictionary

        config = Config(self._config_file)
        config.load()
        system_name = config["system_name"]
        # Dictionaries parse steno with the system's keys: set it up first.
        system.setup(system_name)
        dictionaries = []
        for d in config["dictionaries"]:
            if not d.enabled:
                continue
            try:
                dictionaries.append(load_dictionary(d.path))
            except Exception as e:
                notice(f"[cannot load {os.path.basename(d.path)}: {e}]")
        engine.configure(system_name, dictionaries, config)
        if system_name != self.system_name:
            notice(f"[{system_name}]")
            # Nothing before the notice can be undone or erased.
            engine.restart()
        self.system_name = system_name
        self._stamp = self._mtimes(self._files(config))


def terminal_columns(line):
    """The column count in a line the terminal sent, or None.

    Accepts `stty size` output ("ROWS COLS") or a bare "COLS".
    """
    fields = line.split()
    if 1 <= len(fields) <= 2 and all(f.isdigit() for f in fields):
        return int(fields[-1])
    return None


def run(sock, stdin, config_file):
    def write(text):
        if text:
            sock.sendall(text.encode("utf-8"))

    def notice(text):
        write(("" if engine.output.at_line_start else "\r\n") + text + "\r\n")
        engine.output.reset()

    engine = PreviewEngine(write)
    watcher = ConfigWatcher(config_file)
    watcher.load(engine, notice)
    buffer = b""
    from_terminal = b""
    chord_started = False
    while True:
        readable, _, _ = select.select([stdin, sock], [], [])
        if sock in readable:
            data = sock.recv(4096)
            if not data:
                return  # The terminal disconnected.
            # Lines from the terminal may give its width; others are ignored.
            from_terminal += data
            *lines, from_terminal = from_terminal.split(b"\n")
            for line in lines:
                columns = terminal_columns(line.decode("utf-8", "replace"))
                if columns:
                    engine.output.set_columns(columns)
            continue
        data = os.read(stdin.fileno(), 65536)
        if not data:
            return  # Plover stopped the machine.
        buffer += data
        *lines, buffer = buffer.split(b"\n")
        for line in lines:
            message = json.loads(line)
            if not chord_started and watcher.changed():
                watcher.load(engine, notice)
            engine.packet(message["keys"], message["final"])
            chord_started = not message["final"]


def main():
    from plover.oslayer.config import CONFIG_FILE
    from plover.registry import registry

    registry.update()
    sock = socket.socket(fileno=int(sys.argv[-1]))
    # Optional config file before the socket fd, for tests.
    config_file = sys.argv[1] if len(sys.argv) > 2 else CONFIG_FILE
    try:
        run(sock, sys.stdin, config_file)
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        sock.close()


if __name__ == "__main__":
    main()
