# plover-georgi-incremental

A Plover machine for a Georgi running the incremental-steno firmware
(`ohAitch/qmk_firmware`, branch `georginc`).

That firmware sends a Gemini PR packet on every key press and release,
carrying the chord so far, and sets the PWR bit on the packet sent when the
last key is released. Stock Plover's Gemini PR machine translates every
packet, so each chord comes out two or more times.

The **Georgi Incremental** machine uses the Gemini PR keymap, so no keymap
setup is needed, and has a **Mode** setting next to the port:

- **Final only** (default): translates only the packet marked with PWR,
  with PWR removed, and ignores the partial ones.
- **Full incremental**: translates each partial chord as it changes. Before
  each new partial it sends Plover's undo stroke to take back the previous
  one, so the output always shows the chord being held. A partial chord that
  is itself the undo stroke (`*`) is not shown until the stroke is final,
  since an undo can't be taken back.

### Live stroke display

In **Final only** mode, partial chords go straight to any open
[SVG Layout Display](https://github.com/Kaoffie/plover_svg_layout_display)
window, so it follows the keys as you press them. They never reach the
engine, so the paper tape, stroke log and other plugins see only final
strokes. When the chord is released the display dims to half opacity
(`RELEASED_OPACITY`), and it returns to full on the next key press. Other
display tools can be added to `DISPLAY_TOOLS` in
`plover_georgi_incremental/preview.py`.

## Install

```bash
/Applications/Plover.app/Contents/MacOS/Plover -s plover_plugins install -e /path/to/plover_georgi_incremental
```

Restart Plover, then in Configure → Machine choose **Georgi Incremental**
and set the port to the Georgi's serial port (`/dev/cu.usbmodem…`).

## Test

```bash
python3 -m pytest test_georgi_incremental.py
python3 test_preview_qt.py  # needs a display
```
