# steno

| Path | What | Branch |
| --- | --- | --- |
| `georgi` | Georgi firmware, copied from QMK's `keyboards/gboards/georgi` | |
| `qmk` | the upstream QMK that `georgi` builds against | detached, at the pinned commit |
| `plover` | Plover, at the version of the installed app; unpatched, for reference | `georgi`, at v5.4.0 |
| `plover-svg-visualizer` | fork of plover_svg_layout_display: live strokes, hints | `main` |
| `plover-terminal-visualizer` | live translation preview in a terminal | `main` |
| `plugins` | the machines that feed the visualizers, and the Null system | |
| `config` | Plover's settings, and the locked list of the other plugins | |

## Submodules

`plover` and the two visualizers are stored in this repository too: the branch
`main.trac`, made by [git-subtrac](https://github.com/apenwarr/git-subtrac),
holds their history, so their submodule URL is `./`. So is `typey-type`, inside
`plover-svg-visualizer`. After committing a new
submodule commit here, run

```bash
bin/update-trac && git push origin main main.trac
```

`qmk` is too big for that, and unmodified: it comes from upstream.

## Plover

`bin/link-plugins` makes `/Applications/Plover.app` load the plugins from here,
however it is started; no `PYTHONPATH` is needed. Then restart Plover.

To tune the release delay, record key timings with `{PLOVER:RECORD_START}` and
`{PLOVER:RECORD_STOP}` (see `plugins/plover_georgi_incremental`), then run
`bin/stroke-timing` on the file in `recordings/`.

### Settings and plugins

`config/` has Plover's settings and the dictionaries that are not stock.
`bin/save-config` copies them here again after a change; window positions and the
display's options are not included.

`config/plugins.in` lists the plugins from PyPI, and `config/plugins.lock` pins
them and everything Plover 5.4.0 itself needs, with hashes, for Python 3.13 on an
Intel Mac. `bin/lock-plugins` makes it again.

To set up another computer: install Plover 5.4.0, copy the contents of `config/`
except `plugins.*` to `~/Library/Application Support/plover/`, then run
`bin/install-plugins` and `bin/link-plugins`, and start Plover.

## Firmware

```bash
bin/build-firmware
```

builds `georgi/keymaps/plover_hid` against `qmk`, with QMK's Docker image, to
`qmk/gboards_georgi_plover_hid.hex`. To flash it
(needs `dfu-programmer`; the old firmware cannot be read out first):

```bash
bin/flash-georgi qmk/gboards_georgi_plover_hid.hex
```

Then choose **Plover HID Live** in Plover's Configure →
Machine. With the older `georginc` firmware, use **Georgi Incremental**.
`firmware/` has builds of both, to go back and forth; `georginc-2019-<layout>.hex` are the
fork's `georginc` at af2cfff4e, built with a current compiler.

### Coming back to this years later

You probably don't need to build anything: `firmware/plover-hid.hex` is the
finished firmware, for the Georgi's ATmega32U4. Flashing it takes only
`dfu-programmer` (1.1.0 worked; `tools/` is not in git) and the reset button.
If flashing fails, the keyboard stays in its bootloader, so try again.

To change the firmware, edit `georgi/`, not QMK's copy in `qmk/`. `qmk` is pinned
to the upstream commit this was built against; leave it there unless you need
something newer. If you do move it, compare `georgi/` with the new
`qmk/keyboards/gboards/georgi`, since upstream's fixes don't arrive by themselves.

`bin/build-firmware` uses the `latest` Docker image, which will have moved on. The
one that worked, in December 2026, has avr-gcc 15.2.0:

```
ghcr.io/qmk/qmk_cli@sha256:b7d7fa8fb4432b569931de5ad59098cb788f440ed61a62c5126746b71aee0f4a
```

With it, the build is 22544 of 28672 bytes, and differs from
`firmware/plover-hid.hex` only in the build date.

On the computer's side, this was used with Plover 5.4.0. The firmware speaks
Plover HID, which Plover supports by itself since 5.1. If the plugins here no
longer load, choose Plover's own **Plover HID** machine: steno works, but chords
with FN or PWR may also reach Plover as strokes
(see `georgi/keymaps/plover_hid/readme.md`).

The 2017-18 incremental patches to Plover itself are not needed any more. They
are in the `plover` remote `fork` (github.com/ohAitch/plover), branch `incremental`.
