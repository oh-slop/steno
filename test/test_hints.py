"""Tests for training hints that need no window.

Run with Plover's Python: python3 test/test_hints.py
"""

import io
import tempfile
import zipfile
from pathlib import Path

from plover import system
from plover.config import DEFAULT_SYSTEM_NAME
from plover.registry import registry

from plover_svg_layout_display.hint_server import parse_hint, zip_lessons
from plover_svg_layout_display.hints import (
    ERR_HUE,
    HINT_HUE,
    HintState,
    _to_oklch,
    is_command,
    with_hue,
)

registry.update()
system.setup(DEFAULT_SYSTEM_NAME)


def test_hint_state():
    state = HintState()
    state.release(["S-", "T-"])
    assert (state.expected, state.shown) == (None, None)
    state.set([["T-", "P-"]])
    assert (state.expected, state.shown) == (None, {"T-", "P-"})
    state.press()
    state.release(["T-", "P-"])  # stays until the next request
    assert (state.expected, state.shown) == ({"T-", "P-"}, {"T-", "P-"})
    state.set([["#"]])  # the released chord is still checked against the old hint
    assert (state.expected, state.shown) == ({"T-", "P-"}, {"#"})
    state.release(["#"])
    assert state.shown is None


def test_hint_outline():
    state = HintState()

    def after(*chords):
        """The hint after each chord, in an outline of A-, O- and -E."""
        state.set([["A-"], ["O-"], ["-E"]])
        shown = []
        for chord in chords:
            state.release([chord])
            shown.append("".join(state.shown or ["none"]))
        return shown

    assert after("A-", "O-", "-E", "A-") == ["O-", "-E", "A-", "O-"]
    assert after("S-", "*", "A-") == ["*", "A-", "O-"]  # wrong first stroke
    assert after("A-", "S-", "*", "O-") == ["O-", "*", "O-", "-E"]  # or second
    assert after("S-", "A-", "*", "*") == ["*", "*", "*", "A-"]
    assert after("A-", "O-", "*", "*", "*") == ["O-", "-E", "O-", "A-", "A-"]
    assert after("A-", "S-", "#", "A-") == ["O-", "*", "none", "none"]
    # Setting a hint starts afresh; a * in the outline is a stroke like others.
    state.set([["A-"]])
    state.release(["S-"])
    state.set([["*"], ["O-"]])
    assert state.shown == {"*"}
    state.release(["*"])
    assert state.shown == {"O-"}


def test_commands():
    for entry in ("{PLOVER:SUSPEND}", "{plover:switch_system:Lapwing}"):
        assert is_command(entry), entry
    for entry in (None, "", "plover", "{#Return}", "{^ing}", "=undo"):
        assert not is_command(entry), entry
    state = HintState()
    state.set([["A-"], ["O-"]])
    state.release(["S-"], command=True)  # neither right nor wrong
    assert (state.expected, state.shown) == (None, {"A-"})
    state.release(["T-"])
    state.release(["S-"], command=True)  # the mistake before it still counts
    assert (state.expected, state.shown) == (None, {"*"})
    state.release(["*"])
    state.release(["A-"], command=True)  # the stroke that is due
    assert (state.expected, state.shown) == ({"A-"}, {"O-"})


def test_parse_hint():
    assert parse_hint("") is None
    assert parse_hint("TPAO") == [["T-", "P-", "A-", "O-"]]
    assert parse_hint("%23") == [["#"]]
    assert parse_hint("-T") == [["-T"]]
    for query in ("TPAO/-T", "TPAO%2F-T", "TPAO%20-T"):
        assert parse_hint(query) == [["T-", "P-", "A-", "O-"], ["-T"]], query
    for bad in ("hello", "EA", "-", "T=1", "/", "TPAO/", "TPAO//-T", "TPAO/hello"):
        try:
            outline = parse_hint(bad)
        except ValueError:
            continue
        raise AssertionError((bad, outline))


def test_zip_lessons():
    with tempfile.TemporaryDirectory() as folder:
        assert zip_lessons(Path(folder)) is None
        Path(folder, "5-cvc.txt").write_text("poll\tPOL\n")
        Path(folder, "notes.md").write_text("")
        with zipfile.ZipFile(io.BytesIO(zip_lessons(Path(folder)))) as archive:
            assert archive.namelist() == ["5-cvc.txt"]
            assert archive.read("5-cvc.txt") == b"poll\tPOL\n"


def test_hues_keep_lightness_and_chroma():
    for purple in ("#7109aa", "#e9d9f2"):
        light, chroma, _ = _to_oklch(purple)
        for hue in (HINT_HUE, ERR_HUE):
            l2, c2, h2 = _to_oklch(with_hue(purple, hue))
            assert abs(l2 - light) < 0.01, (purple, hue)
            assert abs((h2 - hue + 180) % 360 - 180) < 3, (purple, hue, h2)
            assert c2 < chroma + 0.005, (purple, hue)
            # The outline's chroma is out of sRGB's reach at the err hue.
            if (purple, hue) != ("#7109aa", ERR_HUE):
                assert abs(c2 - chroma) < 0.005, (purple, hue)
    assert with_hue("none", HINT_HUE) == "none"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
