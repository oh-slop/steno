"""Tells others about the training hint each time it is set or moves on.

An event is a dict:
    t        time.monotonic(), which on macOS and Linux all processes share
    hint     the chord hinted from then on, as steno keys; empty if none
    outline  the outline it is from, only when it was just set
"""

import queue
import threading
import time


class HintFeed:
    def __init__(self):
        self._lock = threading.Lock()
        self._queues = set()
        self._last = {"t": time.monotonic(), "hint": []}

    def publish(self, hint, outline=None):
        event = {"t": time.monotonic(), "hint": sorted(hint or ())}
        if outline is not None:
            event["outline"] = [sorted(keys) for keys in outline]
        with self._lock:
            self._last = event
            for q in self._queues:
                q.put(event)

    def subscribe(self):
        """A queue of events, starting with the latest."""
        q = queue.SimpleQueue()
        with self._lock:
            q.put(self._last)
            self._queues.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._queues.discard(q)


feed = HintFeed()
