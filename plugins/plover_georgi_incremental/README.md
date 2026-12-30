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
window, so it follows the keys as you press them. When the chord is
released it keeps showing the stroke, with the pressed keys' outlines and
letters faded three quarters of the way toward the faint unpressed outline (`RELEASED_FADE`);
key fills and unpressed keys stay as they are. The next key press brings
back full colour. Other display tools can be added to `DISPLAY_TOOLS` in
`plover_georgi_incremental/preview.py`.

On macOS it also turns off the display window's drop shadow as soon as the
window opens: the shadow shows through the translucent unpressed keys and
turns them grey.

The display's toolbar button and Tools menu item toggle it: they close the
window when it is showing, since the frameless window has no close button.

To open the display whenever Plover starts, click it, press Cmd+S and tick
**Open on Startup**. This needs Georgi Incremental to be the selected
machine. The setting is saved when the display closes, or Plover quits.

### Training hints

Click the display, press Cmd+S and tick **Show Hints**. The display then
shows which stroke to press next:

| Keys | Colours | Outline and letter opacity |
| --- | --- | --- |
| hint: to press next | blue | 30%, with the fill at 25% |
| again: just released, and to press next | bluish purple | 40% |
| err: pressed, but not in the hint | reddish purple | 80% |
| erred: the same, once released | reddish purple | 40% |

Fills and outlines are the layout's pressed colours with only the OKLCH hue
changed (`HINT_HUE`, `AGAIN_HUE` and `ERR_HUE` in `hints.py`; the fades are in
`preview.py`). Where sRGB can't show a colour that saturated, saturation is
lowered to fit.

While the display is open, set the hint over HTTP. The port is "PLFR" on a
phone keypad, and only programs on this computer can reach it:

```bash
curl -X POST 'http://localhost:7537/hint?TPAO'  # hint TPAO
curl -X POST 'http://localhost:7537/hint?TPAO/-T'  # hint TPAO, then -T
curl -X POST 'http://localhost:7537/hint'       # clear the hint
```

The outline is URL-decoded, so write `#` as `%23`; a space (`%20`) separates
strokes too. The reply is 204 if the hint was set, 400 if a stroke isn't a
chord in the current system, and 409 if **Show Hints** is off.

The hint follows the strokes made since it was set, less those taken back
with `*`. After a right stroke it moves to the outline's next one, and after
the last it starts over. After a wrong stroke, first or later, it is `*`, once
for each wrong stroke. Mistakes deleted some other way, such as with
Backspace, still count until `*` or the next request.

Stroking `#` clears the hint too. Keys that were just released keep their
look until the next press. With no hint showing, nothing is marked wrong.

### Typey Type hints

`typey-type-hints.user.js` is a userscript that sends the hint shown on
[Typey Type](https://didoesdigital.com/typey-type) to the display, in lessons
and games, and clears it when the page hides it. Install it in a userscript
manager such as Tampermonkey or Violentmonkey, and tick **Show Hints**.

If Typey Type reveals a hint only after a misstroke, that stroke came before
the hint, so the display starts at the first stroke rather than at `*`.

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
