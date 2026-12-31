# steno

| Path | What | Branch |
| --- | --- | --- |
| `qmk` | Georgi firmware: `gboards/georgi:plover_hid` | `georgi-plover-hid`, on current QMK |
| `plover` | Plover, at the version of the installed app; unpatched, for reference | `georgi`, at v5.4.0 |
| `plover-svg-visualizer` | fork of plover_svg_layout_display: live strokes, hints | `main` |
| `plover-terminal-visualizer` | live translation preview in a terminal | `main` |
| `plugins` | the machines that feed the visualizers, and the Null system | |

## Submodules

`plover` and the two visualizers are stored in this repository too: the branch
`main.trac`, made by [git-subtrac](https://github.com/apenwarr/git-subtrac),
holds their history, so their submodule URL is `./`. After committing a new
submodule commit here, run

```bash
bin/update-trac && git push origin main main.trac
```

`qmk` is too big for that; push it to its fork.

## Plover

`bin/link-plugins` makes `/Applications/Plover.app` load the plugins from here,
however it is started; no `PYTHONPATH` is needed. Then restart Plover.

To tune the release delay, record key timings with `{PLOVER:RECORD_START}` and
`{PLOVER:RECORD_STOP}` (see `plugins/plover_georgi_incremental`), then run
`bin/stroke-timing` on the file in `recordings/`.

## Firmware

```bash
bin/build-firmware
```

builds `qmk/gboards_georgi_plover_hid.hex` with QMK's Docker image. To flash it
(needs `dfu-programmer`; the old firmware cannot be read out first):

```bash
bin/flash-georgi qmk/gboards_georgi_plover_hid.hex
```

Then choose **Plover HID Live** in Plover's Configure →
Machine. With the older `georginc` firmware, use **Georgi Incremental**.
`firmware/` has builds of both, to go back and forth; `georginc-2019-<layout>.hex` are the
fork's `georginc` at af2cfff4e, built with a current compiler.

The 2017-18 incremental patches to Plover itself are not needed any more. They
are in the `plover` remote `fork` (github.com/ohAitch/plover), branch `incremental`.
