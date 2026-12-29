#!/usr/bin/env python3
"""Show Plover's Georgi preview in this terminal.

    python3 georgi_preview.py [SOCKET]

Connects to the Georgi Incremental preview socket and shows what it
writes. Turns off the terminal's echo and discards anything typed here, so
text the main Plover engine types into this window (when it has focus)
doesn't mix with the preview. Sends the terminal's size at the start and
when it changes, so lines wrap to fit. Press Ctrl-C to quit.

Needs only the standard library: any Python 3 will do.
"""

import os
import select
import shutil
import signal
import socket
import sys
import termios

DEFAULT_SOCKET = os.path.expanduser(
    "~/Library/Application Support/plover/georgi-preview.sock")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SOCKET
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(path)
    except OSError as e:
        sys.exit(f"cannot connect to {path}: {e}\n"
                 "Is Plover running with the Georgi Incremental machine?")

    def send_size(*_):
        size = shutil.get_terminal_size()
        sock.sendall(f"{size.lines} {size.columns}\n".encode())

    stdin = sys.stdin.fileno()
    saved = termios.tcgetattr(stdin) if os.isatty(stdin) else None
    if saved is not None:
        quiet = termios.tcgetattr(stdin)
        quiet[3] &= ~(termios.ECHO | termios.ICANON)  # no echo; Ctrl-C still works
        termios.tcsetattr(stdin, termios.TCSANOW, quiet)
    signal.signal(signal.SIGWINCH, send_size)
    out = sys.stdout.buffer
    try:
        send_size()
        while True:
            try:
                readable, _, _ = select.select([sock, stdin], [], [])
            except InterruptedError:
                continue
            if stdin in readable:
                if not os.read(stdin, 4096):
                    break  # stdin closed
            if sock in readable:
                data = sock.recv(65536)
                if not data:
                    print("\r\n[preview closed]")
                    break
                out.write(data)
                out.flush()
    except KeyboardInterrupt:
        print("\r")
    finally:
        if saved is not None:
            termios.tcsetattr(stdin, termios.TCSANOW, saved)
        sock.close()


if __name__ == "__main__":
    main()
