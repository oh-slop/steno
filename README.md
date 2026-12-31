# plover-terminal-visualizer

Shows what Plover would type for the chord you are still pressing, live in
a terminal.

It needs a machine plugin that reports partial chords, such as the ones in
`plover_georgi_incremental`. The machine runs a `server.PreviewServer` and
calls its `send(keys, final)` with every chord.

While the machine is connected it listens on a Unix socket,
`~/Library/Application Support/plover/georgi-preview.sock`. Open a preview
in any terminal with:

```bash
python3 terminal_preview.py
```

The client turns off the terminal's echo and discards anything typed into
it, so if the window has focus, the text the main Plover engine types
doesn't mix with the preview. It also sends the terminal's size (a line
`ROWS COLS`) at the start and on every resize, so lines wrap to fit;
without it they wrap at 60 columns. When Plover closes or is not running yet,
it shows `[waiting for Plover...]` and connects once Plover is there, so it
can stay open across restarts; it names the system again only if it changed.
Plain `nc -U` works too, but keep the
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

## Test

With Plover's Python:

```bash
PYTHONPATH=. python3 test/test_terminal.py
```
