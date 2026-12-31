"""Records when each key goes down and up, for bin/stroke-timing.

    {PLOVER:RECORD_START}   start recording
    {PLOVER:RECORD_STOP}    stop
    {PLOVER:RECORD_TOGGLE}  either

So does Record Strokes in the Tools menu. It stops by itself after a day, or
when Plover quits. Meanwhile Plover's tray icon has a record sign (see
tray.py). Everything written on the steno
machine is recorded, even while Plover's output is off. Only Plover HID Live
can be recorded.

A recording is a file of JSON lines, slightly out of order:
    {"t": seconds, "keys": [keys held from then on]}
    {"t": seconds, "hint": [keys of the stroke due from then on]}, with
        "outline" when the hint was just set; from the SVG display
    {"t": seconds, "idle": ms, "buttons": {button: steno key}}, the machine's
        release_idle_ms and keymap from then on
"""

import json
import queue
import threading
import time
from pathlib import Path

from plover import log
from plover.machine.plover_hid import STENO_KEY_CHART
from plover.oslayer.config import CONFIG_DIR

MAX_HOURS = 24
WAKE = 1  # seconds


def recordings_dir():
    """recordings/ in the checkout this runs from, else in Plover's folder."""
    checkout = Path(__file__).resolve().parents[3]
    root = checkout if (checkout / "bin" / "stroke-timing").exists() else Path(CONFIG_DIR)
    return root / "recordings"


class Recorder:
    def __init__(self, on_change=lambda active, available: None, folder=None, max_hours=MAX_HOURS):
        self._on_change = on_change  # called on any thread, locked
        self._folder = folder
        self._max_seconds = max_hours * 3600
        self._lock = threading.RLock()
        self._file = None
        self._machine = None  # its event; None while none can be recorded

    @property
    def active(self):
        return self._file is not None

    def _changed(self):
        self._on_change(self.active, self._machine is not None)

    # --- from the machine ---

    def machine_started(self, idle, buttons):
        """Also called again when the keymap changes."""
        with self._lock:
            self._machine = {"idle": idle, "buttons": buttons}
            self._write(self._machine)
            self._changed()

    def machine_stopped(self):
        with self._lock:
            self._write({"keys": []})
            self._machine = None
            self._changed()

    def keys(self, key_state):
        if self.active:
            self._write({"keys": [
                key for i, key in enumerate(STENO_KEY_CHART) if key_state >> (63 - i) & 1]})

    # --- on and off ---

    def start(self):
        with self._lock:
            if self.active:
                return
            if self._machine is None:
                log.warning("cannot record strokes: the machine is not Plover HID Live")
                return
            try:
                folder = self._folder or recordings_dir()
                folder.mkdir(parents=True, exist_ok=True)
                file = open(folder / time.strftime("%Y%m%d-%H%M%S.jsonl"), "a")
            except OSError:
                log.error("cannot record strokes", exc_info=True)
                return
            self._file = file
            self._write(self._machine)
            threading.Thread(target=self._follow, args=(file,), name="georgi-recorder",
                             daemon=True).start()
            log.info("recording strokes to %s", file.name)
            self._changed()

    def stop(self):
        with self._lock:
            file, self._file = self._file, None
            if file is None:
                return
            try:
                file.close()
            except OSError:
                pass
            log.info("stopped recording strokes")
            self._changed()

    def toggle(self):
        self.stop() if self.active else self.start()

    def _write(self, event):
        with self._lock:
            if self._file is None:
                return
            event = {"t": time.monotonic(), **event}
            event["t"] = round(event["t"], 4)
            try:
                self._file.write(json.dumps(event) + "\n")
                self._file.flush()
            except OSError:
                log.error("cannot go on recording strokes", exc_info=True)
                self.stop()

    def _follow(self, file):
        """Record hints, and stop after a day, for as long as `file` is in use."""
        # By the clock, which goes on while the computer sleeps.
        deadline = time.time() + self._max_seconds
        try:
            from plover_svg_layout_display.hint_feed import feed
        except ImportError:
            feed, hints = None, queue.SimpleQueue()
        else:
            hints = feed.subscribe()
        try:
            while self._file is file:
                try:
                    event = hints.get(timeout=WAKE)
                except queue.Empty:
                    event = None
                with self._lock:
                    if self._file is not file:
                        break
                    if event:
                        self._write(event)
                    if time.time() >= deadline:
                        self.stop()
        finally:
            if feed is not None:
                feed.unsubscribe(hints)


def _show(active, available):
    from plover_georgi_incremental.tray import show_recording
    show_recording(active, available)


recorder = Recorder(_show)


# Plover commands.

def record_start(engine, argument):
    recorder.start()


def record_stop(engine, argument):
    recorder.stop()


def record_toggle(engine, argument):
    recorder.toggle()
