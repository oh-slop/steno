#!/usr/bin/env python3
"""Show Plover's live preview in this terminal.

    python3 terminal_preview.py [SOCKET]

Connects to the preview socket and shows what it
writes. Turns off the terminal's echo and discards anything typed here, so
text the main Plover engine types into this window (when it has focus)
doesn't mix with the preview. Sends the terminal's size at the start and
when it changes, so lines wrap to fit. While Plover is not running, waits for
it and connects again. Press Ctrl-C to quit.

Needs only the standard library: any Python 3 will do.
"""

import os
import re
import select
import shutil
import signal
import socket
import sys
import termios

DEFAULT_SOCKET = os.path.expanduser(
    "~/Library/Application Support/plover/georgi-preview.sock")


RETRY_SECONDS = 0.5
# The line that names the system, which each preview engine starts with.
SYSTEM_LINE = re.compile(rb"^\[(?!cannot load )([^\]\r\n]+)\]\r\n", re.MULTILINE)


class StdinClosed(Exception):
    pass


class Preview:
    def __init__(self, path):
        self.path = path
        self.sock = None
        self.stdin = sys.stdin.fileno()
        self.out = sys.stdout.buffer
        self.at_line_start = True
        self.system = None  # as last shown
        self.line = b""  # the unfinished line, or what is held back of it
        self.greeting = False  # before the engine has named its system

    def write(self, data):
        self.out.write(data)
        self.out.flush()
        self.at_line_start = data.endswith(b"\n")

    def send_size(self, *_):
        if self.sock is None:
            return
        size = shutil.get_terminal_size()
        try:
            self.sock.sendall(f"{size.lines} {size.columns}\n".encode())
        except OSError:
            pass  # Closed: show() finds out by itself.

    def discard_typing(self):
        if not os.read(self.stdin, 4096):
            raise StdinClosed

    def connect(self):
        """Try to connect; False if nothing is listening."""
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(self.path)
        except OSError:
            sock.close()
            return False
        self.sock = sock
        return True

    def wait(self):
        """Connect again and again, with a status line until it works."""
        # Cut short, as a line that wraps could not be erased.
        status = "[waiting for Plover...]"[:shutil.get_terminal_size().columns - 1]
        self.write((b"" if self.at_line_start else b"\r\n") + status.encode())
        try:
            while True:
                if select.select([self.stdin], [], [], RETRY_SECONDS)[0]:
                    self.discard_typing()
                if self.connect():
                    return
        finally:
            self.write(b"\r\x1b[K")
            self.at_line_start = True

    def receive(self, data):
        """Write what the engine sent, but not a system name already shown."""
        self.line += data
        if self.greeting:
            if b"\n" not in self.line:
                return
            match = SYSTEM_LINE.search(self.line)
            data, known = self.line, self.system
            if match:
                self.greeting = False
                if match[1] == known:
                    data = data[:match.start()] + data[match.end():]
        for match in SYSTEM_LINE.finditer(self.line):
            self.system = match[1]
        self.line = self.line[self.line.rfind(b"\n") + 1:]
        if data:
            self.write(data)

    def show(self):
        """Show the preview until the connection closes."""
        self.line, self.greeting = b"", True
        self.send_size()
        while True:
            readable, _, _ = select.select([self.sock, self.stdin], [], [])
            if self.stdin in readable:
                self.discard_typing()
            if self.sock in readable:
                try:
                    data = self.sock.recv(65536)
                except ConnectionError:
                    data = b""
                if not data:
                    break
                self.receive(data)
        self.sock.close()
        self.sock = None

    def run(self):
        if not self.connect():
            self.wait()
        while True:
            self.show()
            self.wait()


def main():
    preview = Preview(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SOCKET)
    stdin = preview.stdin
    saved = termios.tcgetattr(stdin) if os.isatty(stdin) else None
    if saved is not None:
        quiet = termios.tcgetattr(stdin)
        quiet[3] &= ~(termios.ECHO | termios.ICANON)  # no echo; Ctrl-C still works
        termios.tcsetattr(stdin, termios.TCSANOW, quiet)
    signal.signal(signal.SIGWINCH, preview.send_size)
    try:
        preview.run()
    except StdinClosed:
        pass
    except KeyboardInterrupt:
        print("\r")
    finally:
        if saved is not None:
            termios.tcsetattr(stdin, termios.TCSANOW, saved)


if __name__ == "__main__":
    main()
