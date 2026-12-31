"""Build a Lapwing layout for plover-svg-layout-display from its English one.

Lapwing uses the top-left S key as # and the bottom-left one as S, and has
no number bar. Starting from the plugin's en_layout.svg, this:

- removes the number bar (groups `num`, `num_n`),
- replaces the tall S key (`ls`, `ls_n`) with two keys in the S column:
  a top `#` key (`num`, `num_n`) shaped like T, and a bottom S key
  (`ls`, `ls_n`) shaped like K,
- crops the picture to the remaining keys.

Run with Plover's Python, which has lxml and PySide6:

    python3 make_lapwing_layout.py en_layout.svg lapwing_layout.svg

en_layout.svg is the plugin's built-in layout, `:/svgld/resources/en_layout.svg`
in its Qt resources; `--extract` writes it out from the installed plugin.
"""

import copy
import sys

import lxml.etree as ET
from PySide6.QtCore import QByteArray
from PySide6.QtGui import QGuiApplication
from PySide6.QtSvg import QSvgRenderer

# Margin kept around the keys when cropping, in SVG units (mm).
MARGIN = 8


def group(root, gid):
    (g,) = root.xpath(f"./*[local-name()='g'][@id='{gid}']")
    return g


def glyph(g):
    """The label of a key group: its <g aria-label=...> child."""
    (label,) = [c for c in g if c.get("aria-label")]
    return label


def bounds(root, elements):
    """Bounding boxes of `elements`, as rendered, in SVG user units."""
    tagged = copy.deepcopy(root)
    for i, el in enumerate(elements):
        path = root.getroottree().getpath(el)
        (twin,) = tagged.getroottree().xpath(path)
        twin.set("id", f"_bounds_{i}")
    renderer = QSvgRenderer(QByteArray(ET.tostring(tagged)))
    return [renderer.boundsOnElement(f"_bounds_{i}") for i in range(len(elements))]


def translated(el, dx, dy):
    """A copy of `el` wrapped in a translating group."""
    wrapper = ET.Element("{http://www.w3.org/2000/svg}g", transform=f"translate({dx:.4f} {dy:.4f})")
    wrapper.append(copy.deepcopy(el))
    return wrapper


def key_group(gid, shape_group, dx, label=None, label_offset=(0, 0)):
    """A new key group: `shape_group`'s outline moved by dx, with `label`."""
    g = ET.Element("{http://www.w3.org/2000/svg}g", id=gid)
    for child in shape_group:
        # Touch markers belong to one key, not to its shape.
        if child.get("aria-label") is None and child.get("class") != "touch":
            g.append(translated(child, dx, 0))
    if label is not None:
        g.append(translated(label, *label_offset))
    return g


def make(en_svg):
    root = ET.fromstring(en_svg)
    num, ls, lt, lk = (group(root, i) for i in ("num", "ls", "lt", "lk"))
    lt_n, lk_n = group(root, "lt_n"), group(root, "lk_n")
    hash_glyph, s_glyph, t_glyph, k_glyph = glyph(num), glyph(ls), glyph(lt), glyph(lk)

    s_box, t_box, hash_box, s_glyph_box, t_glyph_box, k_glyph_box = bounds(
        root, [ls[0], lt[0], hash_glyph, s_glyph, t_glyph, k_glyph]
    )
    # Move T/K-shaped keys from the T column into the S column.
    dx = s_box.center().x() - t_box.center().x()

    def onto(box, target):
        """Offset moving glyph `box` to the centre of `target` (shifted by dx)."""
        c = target.center()
        return (c.x() + dx - box.center().x(), c.y() - box.center().y())

    new_groups = [
        key_group("num_n", lt_n, dx),
        key_group("num", lt, dx, hash_glyph, onto(hash_box, t_glyph_box)),
        key_group("ls_n", lk_n, dx),
        key_group("ls", lk, dx, s_glyph, onto(s_glyph_box, k_glyph_box)),
    ]

    # Replace the tall S key with the new keys, and drop the number bar.
    index = list(root).index(group(root, "ls_n"))
    for gid in ("ls", "ls_n", "num", "num_n"):
        root.remove(group(root, gid))
    for offset, g in enumerate(new_groups):
        root.insert(index + offset, g)

    # Crop to the keys, keeping the plugin's mm-per-unit scale.
    boxes = bounds(root, [g for g in root if g.get("id")])
    left = min(b.left() for b in boxes) - MARGIN
    top = min(b.top() for b in boxes) - MARGIN
    width = max(b.right() for b in boxes) + MARGIN - left
    height = max(b.bottom() for b in boxes) + MARGIN - top
    root.set("viewBox", f"{left:.3f} {top:.3f} {width:.3f} {height:.3f}")
    root.set("width", f"{width:.3f}mm")
    root.set("height", f"{height:.3f}mm")
    return ET.tostring(root, xml_declaration=True, encoding="UTF-8")


def extract_en_layout(path):
    import plover_svg_layout_display.resources_rc  # noqa: F401  registers :/svgld
    from PySide6.QtCore import QFile

    f = QFile(":/svgld/resources/en_layout.svg")
    assert f.open(QFile.ReadOnly), "plover-svg-layout-display is not importable"
    with open(path, "wb") as out:
        out.write(bytes(f.readAll()))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    if sys.argv[1] == "--extract":
        extract_en_layout(sys.argv[2])
    else:
        src, dst = sys.argv[1:3]
        with open(src, "rb") as f:
            out = make(f.read())
        with open(dst, "wb") as f:
            f.write(out)
