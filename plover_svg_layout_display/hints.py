"""Training hints for the SVG Layout Display: which chord to press next.

While hints are on, the keys of the next chord show in blue, and pressed
keys outside it show in a reddish purple. Keys just released that the next
chord needs again show in a bluish purple. Each look is a colour pair (key
fill and outline; letters use the outline colour) made from the layout's
own pressed colours: only the OKLCH hue changes, so lightness, saturation
and the opacity of the fill stay those of the purples.

Hints are set over HTTP (see hint_server.py), and turned on in the display's own settings dialog; see options.py.
"""

import math
import re

# OKLCH hues, in degrees. The layout's purples are at about 307-314 and
# pure red is at 29.
HINT_HUE = 264  # blue
AGAIN_HUE = 285  # bluer purple
ERR_HUE = 350  # redder purple

CLEAR = frozenset(["#"])  # releasing this chord clears the hint
UNDO = frozenset(["*"])  # takes back the stroke before it


def is_command(translation):
    """Whether a dictionary entry only tells Plover to do something."""
    return (translation or "").strip().lower().startswith("{plover:")


class HintState:
    """The outline hinted now, and how far into it the strokes since are.

    Those strokes, less the ones taken back with *, are some right strokes
    and then some wrong ones. The hint is the stroke that is due: * while
    wrong ones are left, else the outline's next. A finished outline is
    hinted again from its start, until another is set.
    """

    def __init__(self):
        self.clear()

    def clear(self):
        self.set(None)
        self.expected = None  # what the latest chord is checked against

    def set(self, outline):
        """Hint an outline, a list of chords, or nothing if None.

        The latest chord isn't rechecked.
        """
        self._outline = [frozenset(keys) for keys in outline or ()]
        self._right = self._wrong = 0

    @property
    def shown(self):
        """The chord hinted now, or None."""
        if not self._outline:
            return None
        if self._wrong:
            return UNDO
        return self._outline[self._right % len(self._outline)]

    def press(self):
        self.expected = self.shown

    def release(self, keys, command=False):
        """The chord `keys` was released.

        A `command` to Plover wrote nothing, so it is neither right nor
        wrong, unless it is the stroke that is due.
        """
        keys = frozenset(keys)
        self.expected = self.shown
        if command and keys != self.expected:
            self.expected = None
            return
        if keys == CLEAR:
            self.set(None)
        elif self._wrong:
            self._wrong += -1 if keys == UNDO else 1
        elif keys == self.expected:
            self._right += 1
        elif keys == UNDO:
            self._right = max(0, self._right - 1)
        else:
            self._wrong = 1


# --- colours ----------------------------------------------------------------

def _to_oklch(colour):
    rgb = []
    for i in (1, 3, 5):
        c = int(colour[i:i + 2], 16) / 255
        rgb.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = rgb
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360)


def _linear_rgb(lightness, chroma, hue):
    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))
    l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def with_hue(colour, hue):
    """`colour` (#rgb or #rrggbb) turned to an OKLCH hue.

    Lightness and chroma are kept, except that chroma is lowered as far as
    needed for sRGB to have the colour. Other notations are left alone.
    """
    if re.fullmatch(r"#[0-9a-fA-F]{3}", colour):
        colour = "#" + "".join(c * 2 for c in colour[1:])
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        return colour
    lightness, chroma, _ = _to_oklch(colour)

    def fits(c):
        return all(-0.0005 <= x <= 1.0005 for x in _linear_rgb(lightness, c, hue))

    if not fits(chroma):
        low, high = 0.0, chroma
        for _ in range(20):
            middle = (low + high) / 2
            low, high = (middle, high) if fits(middle) else (low, middle)
        chroma = low
    out = "#"
    for x in _linear_rgb(lightness, chroma, hue):
        x = min(1.0, max(0.0, x))
        x = 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        out += "%02x" % round(x * 255)
    return out
