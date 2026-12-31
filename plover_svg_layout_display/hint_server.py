"""Local HTTP server that sets the training hint.

    POST /hint?TPAO     hint a chord, in steno order; write # as %23
    POST /hint?TPAO/-T  hint an outline, one stroke after another
    POST /hint          clear the hint
    GET /hints          follow the hint: a line of JSON for now, then one each
                        time it is set or moves on (see hint_feed.py); blank
                        lines in between only keep the connection alive
    GET /typey-type-hints.user.js  the userscript, to install or update it
    GET /lapwing-practice.zip      Lapwing for Beginners' practice lessons

It listens on this computer only, while a stroke display is open.
"""

import concurrent.futures
import io
import json
import queue
import re
import socketserver
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from plover import log
from plover.steno import Stroke

from plover_svg_layout_display.hint_feed import feed

PORT = 7537  # "PLFR" on a phone keypad
GUI_TIMEOUT = 2  # seconds
KEEP_ALIVE = 1  # seconds
CHECKOUT = Path(__file__).parent.parent
USERSCRIPT = CHECKOUT / "typey-type-hints.user.js"
LESSONS = CHECKOUT / "lapwing-for-beginners" / "src" / "practice"  # a submodule


def parse_hint(query):
    """The outline in a query string as a list of chords, or None if empty.

    The query is URL-decoded; / or white space separates strokes. Raises
    ValueError if one isn't a chord in the current system.
    """
    steno = unquote(query).strip()
    if not steno:
        return None
    outline = [Stroke.from_steno(s).steno_keys for s in re.split(r"/|\s+", steno)]
    if not all(outline):
        raise ValueError("empty stroke in %r" % steno)
    return outline


def zip_lessons(folder=None):
    """The lessons (*.txt) in a folder as the bytes of a zip, or None if there are none."""
    paths = sorted((folder or LESSONS).glob("*.txt"))
    if not paths:
        return None
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, path.name)
    return file.getvalue()


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer's own looks up the host's name, which can take seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class HintServer:
    """Serves until stopped.

    `set_hint(outline or None)` is called on a server thread and returns a
    Future of whether a display is showing hints.
    """

    def __init__(self, set_hint, port=None):
        self._stopped = stopped = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # drop clients that connect and send nothing

            def do_POST(self):
                url = urlsplit(self.path)
                if url.path != "/hint":
                    return self.reply(404, "not found: try /hint?TPAO")
                try:
                    outline = parse_hint(url.query)
                except ValueError as e:
                    return self.reply(400, "not an outline: %s" % e)
                try:
                    shown = set_hint(outline).result(GUI_TIMEOUT)
                except concurrent.futures.TimeoutError:
                    return self.reply(503, "Plover is busy")
                if not shown:
                    return self.reply(409, "Show Hints is off in the display's settings")
                self.reply(204)

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == "/" + USERSCRIPT.name:
                    return self.send_userscript()
                if path == "/lapwing-practice.zip":
                    return self.send_lessons()
                if path != "/hints":
                    return self.reply(404, "not found: try /hints")
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                events = feed.subscribe()
                try:
                    while not stopped.is_set():
                        try:
                            line = json.dumps(events.get(timeout=KEEP_ALIVE))
                        except queue.Empty:
                            line = ""
                        self.wfile.write(line.encode() + b"\n")
                except OSError:
                    pass  # the client left
                finally:
                    feed.unsubscribe(events)

            def send_userscript(self):
                try:
                    body = USERSCRIPT.read_bytes()
                except OSError:
                    return self.reply(404, "the userscript is only in a checkout")
                self.send_file("text/javascript; charset=utf-8", body)

            def send_lessons(self):
                body = zip_lessons()
                if body is None:
                    return self.reply(404, "no lessons: run git submodule update --init")
                self.send_file("application/zip", body)

            def send_file(self, content_type, body):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def reply(self, status, message=""):
                body = (message + "\n").encode() if message else b""
                self.send_response(status)
                if body:
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                log.debug("hint server: " + format, *args)

        self._server = _Server(("127.0.0.1", PORT if port is None else port), Handler)
        self.port = self._server.server_port
        threading.Thread(target=self._server.serve_forever, args=(0.05,),
                         name="georgi-hints", daemon=True).start()

    def stop(self):
        self._stopped.set()
        self._server.shutdown()
        self._server.server_close()
