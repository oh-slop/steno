"""Preview socket: each connection gets its own preview engine process.

Connect a terminal with, for example:

    nc -U ~/Library/Application\\ Support/plover/georgi-preview.sock

The machine sends every Georgi packet, partial or final, to each preview
engine as a JSON line on its stdin; the engine writes text straight to
the connection. Engines are separate processes, so they cannot disturb
the main engine's state, logs or windows.
"""

import json
import os
import socket
import subprocess
import sys
import threading

from plover import log

SOCKET_NAME = "georgi-preview.sock"


def default_socket_path():
    from plover.oslayer.config import CONFIG_DIR

    return os.path.join(CONFIG_DIR, SOCKET_NAME)


def python_executable():
    """The Python interpreter running Plover.

    In the macOS app sys.executable is the Plover launcher, which can't run
    `-m module`; the interpreter is in the framework's bin directory.
    """
    if os.path.basename(sys.executable).startswith("python"):
        return sys.executable
    framework_python = os.path.normpath(
        os.path.join(os.path.dirname(os.__file__), "..", "..", "bin", "python3")
    )
    if os.path.exists(framework_python):
        return framework_python
    return sys.executable


class PreviewServer:
    def __init__(self, path=None, engine_command=None):
        self.path = path or default_socket_path()
        self._engine_command = engine_command or [
            python_executable(), "-m", "plover_georgi_incremental.preview_engine",
        ]
        self._sock = None
        self._engines = []
        self._lock = threading.Lock()
        self._thread = None

    def start(self):
        if os.path.exists(self.path):
            os.unlink(self.path)  # Left over from a previous run.
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(self.path)
        os.chmod(self.path, 0o600)
        sock.listen()
        self._sock = sock
        self._thread = threading.Thread(target=self._accept, name="georgi-preview", daemon=True)
        self._thread.start()

    def _accept(self):
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return  # Server closed.
            try:
                self._spawn(conn)
            except Exception:
                log.error("cannot start a Georgi preview engine", exc_info=True)
            finally:
                conn.close()  # The engine has its own copy.

    def _spawn(self, conn):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
        engine = subprocess.Popen(
            self._engine_command + [str(conn.fileno())],
            stdin=subprocess.PIPE,
            pass_fds=[conn.fileno()],
            env=env,
            close_fds=True,
        )
        with self._lock:
            self._engines.append(engine)

    def send(self, keys, final):
        """Send a packet's steno keys to every preview engine."""
        if not self._engines:
            return
        line = (json.dumps({"keys": list(keys), "final": bool(final)}) + "\n").encode()
        with self._lock:
            for engine in list(self._engines):
                try:
                    engine.stdin.write(line)
                    engine.stdin.flush()
                except (BrokenPipeError, OSError, ValueError):
                    self._engines.remove(engine)
                    self._reap(engine)

    @staticmethod
    def _reap(engine, timeout=1):
        try:
            engine.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass
        try:
            engine.wait(timeout)
        except subprocess.TimeoutExpired:
            engine.kill()
            engine.wait()

    def stop(self):
        if self._sock is not None:
            # Closing alone does not wake a blocked accept() on macOS.
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._sock.close()
            self._sock = None
        if self._thread is not None:
            self._thread.join(2)
            self._thread = None
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        with self._lock:
            engines, self._engines = self._engines, []
        for engine in engines:
            self._reap(engine)  # Closing stdin makes the engine exit.

    @property
    def engine_count(self):
        with self._lock:
            self._engines = [e for e in self._engines if e.poll() is None]
            return len(self._engines)
