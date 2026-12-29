# plover-georgi-incremental

A Plover machine for a Georgi running the incremental-steno firmware
(`ohAitch/qmk_firmware`, branch `georginc`).

That firmware sends a Gemini PR packet on every key press and release,
carrying the chord so far, and sets the PWR bit on the packet sent when the
last key is released. Stock Plover's Gemini PR machine translates every
packet, so each chord comes out two or more times.

The **Georgi Incremental** machine gives Plover only the final packet, with
PWR removed. It uses the system's Gemini PR keymap, so no keymap setup is
needed. Partial chords go to two places instead, never to Plover's engine,
so the paper tape, stroke log, suggestions and other plugins see only
final strokes.

### Live stroke display

Partial chords go straight to any open
[SVG Layout Display](https://github.com/Kaoffie/plover_svg_layout_display)
window, so it follows the keys as you press them. When the chord is released
the display dims to half opacity (`RELEASED_OPACITY`), and it returns to full
on the next key press. Other display tools can be added to `DISPLAY_TOOLS`
in `plover_georgi_incremental/preview.py`.

### Preview terminal

While the machine is connected it listens on a Unix socket,
`~/Library/Application Support/plover/georgi-preview.sock`. Open a preview
in any terminal with:

```bash
python3 georgi_preview.py
```

The client turns off the terminal's echo and discards anything typed into
it, so if the window has focus, the text the main Plover engine types
doesn't mix with the preview. It also sends the terminal's size (a line
`ROWS COLS`) at the start and on every resize, so lines wrap to fit;
without it they wrap at 60 columns. Plain `nc -U` works too, but keep the
window unfocused.

Each connection starts its own **preview engine**, a separate process with
its own translator and its own copy of the current system and dictionaries.
It translates every partial chord as you press keys and replaces it as the
chord changes, erasing with terminal backspaces only the end of the text
that changed (adding `-S` to `TEFT` types just `s`). Nothing is typed into
other programs.

- Shortcuts and Plover commands are not run: they show as their raw
  dictionary text, such as `{#Return}` or `{PLOVER:SUSPEND}`, and are erased
  like other text when their stroke is undone or the chord changes. Plover's
  log and config are only read.
- It reloads when `plover.cfg` or a dictionary file changes, so it follows
  system switches and dictionary edits, and prints `[System name]` when the
  system changes.
- A partial `*` is held until the stroke is final, since an undo can't be
  taken back.
- Lines are wrapped between words one column short of the terminal's
  width, so backspacing never has to cross a line wrapped by the terminal,
  which it can't do.
- Closing the terminal ends its preview engine; stopping the machine ends
  them all and removes the socket.

## Install

```bash
/Applications/Plover.app/Contents/MacOS/Plover -s plover_plugins install -e /path/to/plover_georgi_incremental
```

Restart Plover, then in Configure → Machine choose **Georgi Incremental**
and set the port to the Georgi's serial port (`/dev/cu.usbmodem…`).

## Test

With Plover's Python:

```bash
python3 test_georgi_incremental.py
python3 test_preview_qt.py  # needs a display
```
