# Georgi with Plover HID

The default layout, with steno sent over Plover HID (Plover 5.1 or later).
There is no serial port to choose.

Keys are reported as they are pressed. Chords with FN or PWR are not steno;
they also hold the button X26, so that a key reported just before FN or PWR
can be discarded. Plover's own Plover HID machine ignores X26 but not the keys
reported with it; the "Plover HID Live" machine drops the whole chord.
