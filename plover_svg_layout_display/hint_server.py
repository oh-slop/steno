"""Local HTTP server that sets the training hint.

    POST /hint?TPAO     hint a chord, in steno order; write # as %23
    POST /hint?TPAO/-T  hint an outline, one stroke after another
    POST /hint          clear the hint

It listens on this computer only, while a stroke display is open.
"""

import concurrent.futures
import re
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from plover import log
from plover.steno import Stroke

PORT = 7537  # "PLFR" on a phone keypad
GUI_TIMEOUT = 2  # seconds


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
        self._server.shutdown()
        self._server.server_close()
