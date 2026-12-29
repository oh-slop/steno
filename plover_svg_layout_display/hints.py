"""Training hints for the SVG Layout Display: which chord to press next.

While hints are on, the keys of the next chord show in blue, and pressed
keys outside it show in a reddish purple. Each look is a colour pair (key
fill and outline; letters use the outline colour) made from the layout's
own pressed colours: only the OKLCH hue changes, so lightness, saturation
and the opacity of the fill stay those of the purples.

The option to turn hints on is added to the display's own settings dialog.
"""

import math
import re

from plover import log

# OKLCH hues, in degrees. The layout's purples are at about 307-314 and
# pure red is at 29.
HINT_HUE = 264  # blue
ERR_HUE = 350  # redder purple

# For testing: the chord to hint after each chord is released; None clears
# the hint. Any other chord is a misstroke and leaves the hint as it is.
TAL = frozenset(["T-", "A-", "-L"])
PUG = frozenset(["P-", "-U", "-G"])
STAR = frozenset(["*"])
CLEAR = frozenset(["#"])
NEXT_HINT = {TAL: PUG, PUG: TAL, STAR: CLEAR, CLEAR: None}


class HintState:
    """The chord hinted now, and the one the latest chord is checked against."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.shown = None
        self.expected = None

    def press(self):
        self.expected = self.shown

    def release(self, keys):
        """The chord `keys` was released: move on to the next hint."""
        self.expected = self.shown
        self.shown = NEXT_HINT.get(frozenset(keys), self.shown)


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


# --- the option in the display's settings (Cmd+S) ---------------------------

OPTION = "georgi_hints"


def add_option():
    """Add "Show Hints" to the SVG Layout Display's settings dialog.

    The display builds its dialog, and loads and saves its settings, from
    these tables. This must run before the display window is created, or it
    won't load the saved value.
    """
    try:
        from plover_svg_layout_display import layout_config as lc
    except ImportError:
        return
    try:
        # Look everything up first: another version of the display may lack
        # some of it, and must be left as it was, without the option.
        items, types, names, order, config = (
            lc.CONFIG_ITEMS, lc.CONFIG_TYPES, lc.CONFIG_NAMES,
            lc.CONFIG_ORDER, lc.LayoutConfig)
        if OPTION in items:
            return
        setattr(config, OPTION, False)  # for configs that already exist
        types[OPTION] = bool
        names[OPTION] = "Show Hints"
        order.extend(["Training (Georgi Incremental)", OPTION])
        items[OPTION] = False
    except Exception:
        log.warning("cannot add the hints option to the SVG Layout Display",
                    exc_info=True)


def enabled(tool):
    return bool(getattr(getattr(tool, "config", None), OPTION, False))
