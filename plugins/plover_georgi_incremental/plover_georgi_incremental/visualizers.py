"""Feeds live chords to whichever visualizers are installed.

- plover-svg-visualizer: open stroke display windows
- plover-terminal-visualizer: terminals connected to its preview socket

Neither goes through Plover's engine, which sees final strokes only.
"""

from plover import log
from plover.steno import Stroke


class Visualizers:
    def __init__(self):
        self.display = None  # callable(stroke, released=False)
        self.server = None  # PreviewServer, while capturing
        try:
            from plover_svg_layout_display.live import make_preview
        except ImportError:
            log.info("no live SVG display: plover-svg-visualizer is not installed")
        else:
            self.display = make_preview()

    def start(self):
        if self.server is not None:
            return
        try:
            from plover_terminal_visualizer.server import PreviewServer
        except ImportError:
            log.info("no terminal preview: plover-terminal-visualizer is not installed")
            return
        server = PreviewServer()
        try:
            server.start()
        except OSError:
            log.warning("cannot open the preview socket", exc_info=True)
        else:
            self.server = server

    def stop(self):
        if self.server is not None:
            self.server.stop()
            self.server = None

    def cancel(self):
        """The chord shown so far was not steno: take it back."""
        if self.server is not None:
            self.server.send([], False)
        if self.display is not None:
            self.display(Stroke.from_keys([]))

    def show(self, actions, final):
        """Show a chord, as steno keys: a partial one, or the final one once released."""
        if self.server is not None:
            self.server.send(actions, final)
        if actions and self.display is not None:
            if final:  # dims the display and moves on to the next hint
                self.display(Stroke.from_keys(actions), released=True)
            else:
                self.display(Stroke.from_keys(actions))
