# plover-null-system

A Plover system called **Null**: the English Stenotype keys with no
dictionaries, so every stroke comes out as untranslated steno, like
unchecking all dictionaries. It keeps only:

- `null-commands.json`: `PHRO*F` turns Plover off, `PHRO*PB` back on.
- `switch.json`: strokes to switch system, shared with the other systems.

## switch.json

| Stroke | Switches to |
|---|---|
| `SW*EPBG` | English Stenotype |
| `SWHRA*P` | Lapwing |
| `SW*UL` | Null |

Each uses the bottom `S`, which is `S` in every system (Lapwing turns the top
`S` into `#`). They use the `switch_system` command from
`plover-system-switcher`. Add `switch.json` to the dictionaries of each
system you want to switch away from.

## Install

```bash
/Applications/Plover.app/Contents/MacOS/Plover -s plover_plugins install -e /path/to/plover_null_system
```
