# Lapwing layout for SVG Layout Display

A layout for [plover-svg-layout-display](https://github.com/Kaoffie/plover_svg_layout_display)
matching the Lapwing system: the top-left key is `#`, the bottom-left key is
`S`, and there is no number bar.

- `lapwing_layout.svg`: the layout, built from the plugin's English layout.
- `lapwing_convert.py`: maps a stroke's keys to the SVG's key groups.
- `make_lapwing_layout.py`: rebuilds `lapwing_layout.svg`.

Lines inside the keys and the bumps on `O` and `E` mirror touch markers stuck
on the keyboard, for noticing a hand that has shifted: beside `*`, beside
`-DZ`, on top of `K-` and `-G`, and where the thumbs' keys meet. They are drawn
in the English layout and carried over (`class="touch"` for the lines).

## Set up

Copy both files somewhere stable, such as
`~/Library/Application Support/plover/svg_layouts/lapwing/`. Then switch Plover
to the Lapwing system, click the layout display, press Cmd+S, and choose the
two files as **Layout SVG** and **Layout Python Script**.

## Rebuild

With Plover's Python, and the plugin folder on the path for `lxml` and the
plugin's resources:

```bash
PY=/Applications/Plover.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
export PYTHONPATH="$HOME/Library/Application Support/plover/plugins/mac/lib/python/site-packages"
$PY make_lapwing_layout.py --extract en_layout.svg
$PY make_lapwing_layout.py en_layout.svg lapwing_layout.svg
```
