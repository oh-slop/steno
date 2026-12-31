# Plover SVG Layout Display

[![PyPI](https://img.shields.io/pypi/v/plover-svg-layout-display)](https://pypi.org/project/plover-svg-layout-display/)
![GitHub](https://img.shields.io/github/license/Kaoffie/plover_svg_layout_display)

Display the last stroke in Plover, but ✨ *fancier* ✨

![svgld_1](https://user-images.githubusercontent.com/30435273/178503439-d0a2e839-0586-4c92-98bf-ba6df1727a25.png)

SVG Layout Display is based on the original [Layout Display Plugin](https://github.com/morinted/plover_layout_display) by [@morinted](https://github.com/morinted); it was designed to be more customizable than the original plugin, allowing the user to use custom shapes, and to define the behavior of these shapes using a custom script. The widget floats above other windows without a window frame, and can be configured to be translucent, which means that users have full control over how the display looks like.

If the display window looks like a black rectangle to you, you may need to install a compositor such as [picom](https://github.com/yshui/picom) for transparency to work.

## Settings

To open the settings page, focus on the display window and press `Ctrl + S` (or `Cmd + S` on mac). System settings are different for each stenographic system and will be recorded independently for each system.

To use the default purple layout, use `:/svgld/en_layout.svg` as the layout path and `:/svgld/en_convert.py` as the script path.

## Customization

![svgld_2](https://user-images.githubusercontent.com/30435273/178503535-26bcdb13-d74b-40cf-ab64-e6c0c8e6d4dc.png)

Layouts are defined by two separate files - the svg file, which defines all the shapes and their respective positions, and the py script, which defines which shapes are drawn based on the latest stroke and translation. 

In the svg file, shapes are defined based on top-level `<g>` elements, identified by the `id` attribute. IDs should be unique between different groups, but there is no limit on the number of groups you can add in the svg file.

The python script should contain a `convert_stroke`, which takes a tuple of strokes and a translation, and outputs a list of shape IDs. The order of the IDs in the list matters, as they are drawn from the head of the list to the tail, and later shapes are drawn above earlier ones.

```py
def convert_stroke(stroke: Tuple[str, ...], translation: str) -> List[str]:
    return ...
```

Note that the `stroke` parameter is a tuple of individual keys, such as `("K-", "W-", "-U", "-P")`

## Live strokes (this fork)

These need a machine plugin that reports partial chords by calling
`plover_svg_layout_display.live.make_preview()`, such as the ones in
`plover_georgi_incremental`. A ready-made Lapwing layout is in `layouts/lapwing`.

### Live stroke display

Partial chords go straight to any open
[SVG Layout Display](https://github.com/Kaoffie/plover_svg_layout_display)
window, so it follows the keys as you press them. When the chord is
released it keeps showing the stroke, with the pressed keys' outlines and
letters faded three quarters of the way toward the faint unpressed outline (`RELEASED_FADE`);
key fills and unpressed keys stay as they are. The next key press brings
back full colour. Other display tools can be added to `DISPLAY_TOOLS` in
`live.py`.

On macOS it also turns off the display window's drop shadow as soon as the
window opens: the shadow shows through the translucent unpressed keys and
turns them grey.

The display's toolbar button and Tools menu item toggle it: they close the
window when it is showing, since the frameless window has no close button.

To open the display whenever Plover starts, click it, press Cmd+S and tick
**Open on Startup**. This needs such a machine to be the selected one. The setting is saved when the display closes, or Plover quits.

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
`live.py`). Where sRGB can't show a colour that saturated, saturation is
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
Backspace, still count until `*` or the next request. Strokes for Plover's own
commands, whose dictionary entry starts with `{PLOVER:`, are skipped: once
released they aren't marked wrong, and the hint stays as it was.

Stroking `#` clears the hint too. Keys that were just released keep their
look until the next press. With no hint showing, nothing is marked wrong.

To follow the hint from another program, such as a recorder:

```bash
curl -N http://localhost:7537/hints
```

It prints a line of JSON for the hint now, and one each time the hint is set
or moves on to another stroke. It tells nothing about the keys pressed.

### Typey Type hints

`typey-type-hints.user.js` is a userscript that sends the hint shown on
[Typey Type](https://didoesdigital.com/typey-type) to the display, in lessons
and games, and clears it when the page hides it. With a userscript manager such
as Violentmonkey, a stroke display open and Plover running from a checkout, open
<http://plover.localhost:7537/typey-type-hints.user.js> to install it, and tick
**Show Hints**. The manager updates it from there when its `@version` goes up.

It also lets you practise the word you just finished: clean repeats of it are
taken out of the typing box, so the lesson can go on with the next word. The
hint is then sent again, or the display would ask for `*` to undo the repeat.

If Typey Type reveals a hint only after a misstroke, that stroke came before
the hint, so the display starts at the first stroke rather than at `*`.

### Lapwing lessons in Typey Type

The userscript also loads the practice lessons of
[Lapwing for Beginners](https://github.com/aerickt/lapwing-for-beginners) as
custom lessons: from **Lapwing lessons**, next to "Edit custom lesson", or by
address, such as
<https://didoesdigital.com/typey-type/lessons/custom#lapwing=6-test> for
`practice/6-test.txt`. They come from the display, as
<http://plover.localhost:7537/lapwing-practice.zip>, so it must be open; get
them with `git submodule update --init`.

`#lapwing=5-cvc&alternate=TPKW,PLBG` keeps only the words with these left and
right consonants. With **Sort** on Random, the hands then take turns: one word
changes the right consonants, the next the left. Each word comes as often as
**Repetitions** says, a few once more or less if the order needs it, and stays
away for 8 words if possible. If the words can't alternate, the menu says so and
the order is only random; a low word limit makes that likelier.

### Typey Type's source

The userscript relies on Typey Type's page and internals. `typey-type` is a
submodule with the [source](https://github.com/didoesdigital/typey-type) of the version it was written against, v15.0.8, which
was the live site on 2026-12-31. If the script breaks, compare it with a newer
version. Nothing here runs or builds it. Its history is kept in the repository
this one was cloned from, by [git-subtrac](https://github.com/apenwarr/git-subtrac):

```bash
git submodule update --init typey-type
```

### Test

With Plover's Python; the `_qt` ones need a display:

```bash
python3 test/test_hints.py
python3 test/test_hints_qt.py
python3 test/test_userscript.py  # needs Chrome
python3 test/test_live_qt.py
```
