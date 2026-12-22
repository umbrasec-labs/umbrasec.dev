#!/usr/bin/env python3
"""
og_cards.py - draw one share image per research article.

Reads research/articles.json and each article's article:tag metas, and writes
assets/og/<slug>.png (1200 x 630): category, short title and up to three chips
(CVE and ATT&CK ids first). build_indexes.py points each article's og:image,
twitter:image and JSON-LD image at its card.

Each PNG carries a digest of what was drawn in a tEXt chunk, so
build_indexes.py --check can tell when a card is missing or older than its
article without drawing anything. Only this script needs pycairo and PyGObject
(the same as tools/brand-video, whose pinned fonts it uses).

Usage:
  python3 tools/site-build/og_cards.py          # draw missing or outdated cards
  python3 tools/site-build/og_cards.py --all    # redraw every card
"""

import argparse
import hashlib
import html
import io
import json
import os
import re
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CARD_DIR = "assets/og"
W, H = 1200, 630
DESIGN = 1  # bump when the drawing changes, so every card counts as outdated

TAG_RE = re.compile(r'<meta property="article:tag" content="([^"]*)">')
ID_RE = re.compile(r"^(CVE-\d{4}-\d+|ATT&CK T\d{4}(\.\d{3})?)$")
DIGEST_KEY = b"umbrasec-card"
PNG_SIG = b"\x89PNG\r\n\x1a\n"


# ---- what a card shows, and whether it is current (no drawing libraries) -------

def chips(page_text):
    """Up to three tags, CVE and ATT&CK ids first, otherwise in page order."""
    tags = [html.unescape(t).replace("MITRE ATT&CK", "ATT&CK") for t in TAG_RE.findall(page_text)]
    return sorted(tags, key=lambda t: not ID_RE.match(t))[:3]


def card_inputs(article, label, page_text):
    return {"design": DESIGN, "label": label, "title": article["nav_title"], "chips": chips(page_text)}


def digest(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def stamp(png, value):
    """Put the digest in a tEXt chunk right after IHDR (8 + 25 bytes in)."""
    return png[:33] + _chunk(b"tEXt", DIGEST_KEY + b"\0" + value.encode()) + png[33:]


def read_digest(path):
    """The digest stamped in a card, or None if the file is missing or has none."""
    if not path.is_file():
        return None
    data = path.read_bytes()
    if data[:8] != PNG_SIG:
        return None
    pos = 8
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"tEXt" and data[pos + 8:].startswith(DIGEST_KEY + b"\0"):
            return data[pos + 9 + len(DIGEST_KEY):pos + 8 + size].decode("latin-1")
        pos += 12 + size
    return None


def outdated(cards, root=ROOT):
    """[(relative path, reason)] for cards that are missing, old, or unused.
    cards maps slug -> card_inputs."""
    found = []
    for slug, inputs in cards.items():
        rel = f"{CARD_DIR}/{slug}.png"
        if not (root / rel).is_file():
            found.append((rel, "missing"))
        elif read_digest(root / rel) != digest(inputs):
            found.append((rel, "older than its article"))
    for p in sorted((root / CARD_DIR).glob("*.png")):
        if p.stem not in cards:
            found.append((f"{CARD_DIR}/{p.name}", "no article with this slug"))
    return found


# ---- drawing -------------------------------------------------------------------

def draw(inputs):
    sys.path.insert(0, str(ROOT / "tools" / "brand-video"))
    import fonts
    os.environ["FONTCONFIG_FILE"] = str(fonts.ensure_fonts())
    import cairo
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo

    def rgba(hex_, a=1.0):
        return tuple(int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (a,)

    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    ctx = cairo.Context(surface)

    def layout(text, family, weight, px, spacing=0.0, width=None):
        lay = PangoCairo.create_layout(ctx)
        desc = Pango.FontDescription()
        desc.set_family(family)
        desc.set_weight(weight)
        desc.set_absolute_size(px * Pango.SCALE)
        lay.set_font_description(desc)
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
        lay.set_attributes(attrs)
        if width:
            lay.set_width(int(width * Pango.SCALE))
            lay.set_wrap(Pango.WrapMode.WORD)
            lay.set_line_spacing(0.98)
        lay.set_text(text, -1)
        return lay

    def show(lay, x, y, color):
        ctx.set_source_rgba(*rgba(color))
        ctx.move_to(x, y)
        PangoCairo.show_layout(ctx, lay)

    def rounded(x, y, w, h, r):
        ctx.new_sub_path()
        ctx.arc(x + w - r, y + r, r, -1.5708, 0)
        ctx.arc(x + w - r, y + h - r, r, 0, 1.5708)
        ctx.arc(x + r, y + h - r, r, 1.5708, 3.1416)
        ctx.arc(x + r, y + r, r, 3.1416, 4.7124)
        ctx.close_path()

    # background, grid and glow, as in assets/og.svg
    ctx.set_source_rgba(*rgba("#171717"))
    ctx.paint()
    ctx.set_source_rgba(*rgba("#f25623", 0.05))
    ctx.set_line_width(1)
    for x in range(0, W, 48):
        ctx.move_to(x + 0.5, 0)
        ctx.line_to(x + 0.5, H)
    for y in range(0, H, 48):
        ctx.move_to(0, y + 0.5)
        ctx.line_to(W, y + 0.5)
    ctx.stroke()
    glow = cairo.RadialGradient(264, 189, 0, 264, 189, 620)
    glow.add_color_stop_rgba(0, *rgba("#f25623", 0.20))
    glow.add_color_stop_rgba(0.45, *rgba("#f56e0f", 0.07))
    glow.add_color_stop_rgba(1, *rgba("#171717", 0))
    ctx.set_source(glow)
    ctx.paint()

    left, room = 80, W - 160
    semi, normal = Pango.Weight.SEMIBOLD, Pango.Weight.NORMAL

    # brand lockup, and the category on the right
    badge = cairo.LinearGradient(left, 64, left + 52, 116)
    badge.add_color_stop_rgba(0, *rgba("#f25623"))
    badge.add_color_stop_rgba(1, *rgba("#f56e0f"))
    rounded(left, 64, 52, 52, 11)
    ctx.set_source(badge)
    ctx.fill()
    u = layout("U", "Inter Tight", semi, 34)
    show(u, left + 26 - u.get_pixel_size()[0] / 2, 90 - u.get_pixel_size()[1] / 2, "#171717")
    name = layout("UMBRASEC", "Inter Tight", semi, 34, -0.5)
    show(name, left + 70, 90 - name.get_pixel_size()[1] / 2, "#ccd0cf")
    cat = layout(inputs["label"], "JetBrains Mono", normal, 22, 1.5)
    show(cat, W - left - cat.get_pixel_size()[0], 90 - cat.get_pixel_size()[1] / 2, "#88a57d")

    # title: the largest size that fits three lines, then balanced line lengths
    text = re.sub(r" (?=\d+\b)", "\u00a0", inputs["title"])  # keep "Top 10" on one line
    for px in range(92, 51, -4):
        title = layout(text, "Inter Tight", semi, px, -0.035 * px, room)
        if title.get_line_count() <= 3 and title.get_pixel_size()[1] <= 270:
            break
    lines, lo, hi = title.get_line_count(), room // 3, room
    while lo < hi:
        mid = (lo + hi) // 2
        title.set_width(mid * Pango.SCALE)
        if title.get_line_count() <= lines and title.get_pixel_size()[0] <= mid:
            hi = mid
        else:
            lo = mid + 1
    title.set_width(hi * Pango.SCALE)
    show(title, left - 3, 306 - title.get_pixel_size()[1] / 2, "#ccd0cf")

    # chips
    x = left
    for text in inputs["chips"]:
        chip = layout(text, "JetBrains Mono", normal, 23)
        w, h = chip.get_pixel_size()
        if x + w + 36 > W - left:
            break
        rounded(x + 0.5, 484.5, w + 36, 48, 24)
        ctx.set_source_rgba(*rgba("#222222"))
        ctx.fill_preserve()
        ctx.set_source_rgba(*rgba("#525252"))
        ctx.set_line_width(1.5)
        ctx.stroke()
        show(chip, x + 18, 508.5 - h / 2, "#ccd0cf" if ID_RE.match(text) else "#959c95")
        x += w + 36 + 14

    # footer line
    rounded(left, 575, 34, 3, 1.5)
    ctx.set_source_rgba(*rgba("#f25623"))
    ctx.fill()
    url = layout("umbrasec.dev/research", "JetBrains Mono", normal, 21)
    show(url, left + 48, 576.5 - url.get_pixel_size()[1] / 2, "#f56e0f")

    out = io.BytesIO()
    surface.write_to_png(out)
    return stamp(out.getvalue(), digest(inputs))


def main():
    import build_indexes as bi
    ap = argparse.ArgumentParser(description="Draw the share image of each research article")
    ap.add_argument("--all", action="store_true", help="redraw every card, not only outdated ones")
    args = ap.parse_args()
    cards = bi.og_card_inputs(bi.load_articles())
    todo = set(cards) if args.all else {Path(rel).stem for rel, _ in outdated(cards)} & set(cards)
    (ROOT / CARD_DIR).mkdir(parents=True, exist_ok=True)
    for slug in sorted(todo):
        path = ROOT / CARD_DIR / f"{slug}.png"
        path.write_bytes(draw(cards[slug]))
        print(f"  drew {path.relative_to(ROOT)}")
    print(f"og-cards: {len(todo)} drawn, {len(cards) - len(todo)} already current.")


if __name__ == "__main__":
    main()
