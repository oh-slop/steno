# plover-georgi-incremental

Plover machines that show the chord you are still pressing in the
visualizers, [plover-svg-visualizer](../../plover-svg-visualizer) and
[plover-terminal-visualizer](../../plover-terminal-visualizer), if installed.
Plover's engine sees final strokes only, so the paper tape, stroke log,
suggestions and other plugins work as usual. Both machines use the system's
own keymaps, so no keymap setup is needed.

- **Plover HID Live**: for any keyboard that speaks Plover HID, such as a
  Georgi with the `plover_hid` keymap in `../../qmk`. There is no port to set.
  To take a wrong key back, let go of it and hold the rest still for half a
  second. The delay is "Drop released keys after" in the machine's options; 0
  turns it off. (The `georginc` firmware does the same by itself.)
- **Georgi Incremental**: for a Georgi with the older `georginc` firmware
  (`ohAitch/qmk_firmware`). It sends a Gemini PR packet on every key press and
  release, carrying the chord so far, and sets the PWR bit on the packet sent
  when the last key is released. Set the port to the Georgi's serial port
  (`/dev/cu.usbmodem…`).

## Recording

`{PLOVER:RECORD_START}`, `{PLOVER:RECORD_STOP}` and `{PLOVER:RECORD_TOGGLE}` turn
recording of key timings on and off, with Plover HID Live. So does Record
Strokes in the Tools menu, which is checked while it is on. A disc in a ring on
Plover's tray icon shows it is on. It stops after 24 hours or when Plover quits,
and is always off when Plover starts.

Everything written on the steno machine is recorded, even while Plover's output
is off, along with the hints of the SVG display. The files are in
`../../recordings`, which git ignores; `../../bin/stroke-timing` reads them.

## Installation

Install with `../../bin/link-plugins`, restart Plover, and choose the machine
in Configure → Machine.

## Test

With Plover's Python:

```bash
python3 test_georgi_incremental.py
```
