"""
🌱 Seed packets: a little pixel-art packet for every crop (and every mutation's seed), drawn from the garden's own
sprites (mainapp/static/mainapp/js/tomato_garden.js: PAL, ART, VARIANT), so seeds show a picture everywhere instead of
an emoji. Run again after adding a crop or a mutation:

    python manage.py seed_packets

Writes static/img/tomato/seeds/<seed id>.png (a mutation's seed: seed_<variant>.png), 4× the pixel size.
"""
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image

SCALE = 4
W, H = 20, 26  # the packet, in pixels
PAPER, PAPER_DARK, PAPER_EDGE = (236, 222, 190), (205, 184, 142), (122, 92, 58)
MUTANT, MUTANT_DARK = (214, 196, 240), (150, 120, 200)
GOLD = (245, 207, 58)


def _js():
    return (Path(settings.BASE_DIR) / "mainapp/static/mainapp/js/tomato_garden.js").read_text(encoding="utf-8")


def _block(src, name):
    start = src.index(f"const {name} = {{")
    depth, i = 0, src.index("{", start)
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[i:j + 1]
    raise ValueError(name)


def tables():
    """(palette {letter: (r,g,b)}, art {name: rows}, variants {id: ripe colour swaps}) read from the page's script."""
    src = _js()
    pal = {k: tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)) for k, v in re.findall(r"(\w): '(#[0-9a-fA-F]{6})'", _block(src, "PAL"))}
    art = {}
    for name, body in re.findall(r"(\w+): \[(.*?)\]", _block(src, "ART"), re.S):
        art[name] = re.findall(r"'([^']*)'", body)
    variants = {}
    for vid, body in re.findall(r"(\w+): \{ leaf:(.*?)\n", _block(src, "VARIANT")):
        ripe = re.search(r"ripe: \{([^}]*)\}", body)
        swaps = dict(re.findall(r"(\w): '(\w)'", ripe.group(1))) if ripe else {}
        fx = re.search(r"fx: '(\w+)'", body)
        scale = re.search(r"scale: ([\d.]+)", body)
        variants[vid] = {"swap": swaps, "fx": fx.group(1) if fx else "", "scale": float(scale.group(1)) if scale else 1.0}
    return pal, art, variants


NOT_FRUIT = set(".lgGbBd")


def _fruit_colours(rows):
    n = {}
    for ch in "".join(rows):
        if ch not in ".lgGbBk":
            n[ch] = n.get(ch, 0) + 1
    return sorted(n, key=lambda c: (-n[c], c))


def hybrid_rows(art, a, b):
    """🧪 A hybrid's picture: a's shape in b's colours (the same as tomato_garden.js hybridArt; keep the two alike)."""
    A, B = art.get("ripe_" + a), art.get("ripe_" + b)
    if not A or not B:
        return None
    fa, fb = _fruit_colours(A), _fruit_colours(B)
    swap = {c: fb[min(i, len(fb) - 1)] for i, c in enumerate(fa)} if fb else {}
    return ["".join(swap.get(c, c) for c in r) for r in A]


def marked(rows, fx="", scale=1.0):
    """The same marks tomato_garden.js `marked` draws into a mutation's ripe sprite (keep the two alike)."""
    fx = fx or ("giant" if scale > 1 else "tiny" if scale < 1 else "")
    if not fx or not rows:
        return rows
    W = max(len(r) for r in rows)
    rows = ["." * W] * 3 + list(rows)  # headroom, as in the page
    H = len(rows)
    grid = [list(r.ljust(W, ".")) for r in rows]
    fruit = [(x, y) for y, row in enumerate(grid) for x, ch in enumerate(row) if ch not in NOT_FRUIT]
    if len(fruit) < 6:
        fruit = [(x, y) for y, row in enumerate(grid) for x, ch in enumerate(row) if ch not in ".bB"]
    if not fruit:
        return rows
    xs, ys = [f[0] for f in fruit], [f[1] for f in fruit]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = round((x0 + x1) / 2), round((y0 + y1) / 2)

    def put(x, y, c, only_empty=False):
        if 0 <= y < H and 0 <= x < W and (not only_empty or grid[y][x] == "."):
            grid[y][x] = c
    if fx in ("face", "wink", "scream"):
        put(cx - 1, cy - 1, "k")
        if fx == "wink":
            put(cx + 1, cy - 1, "k"); put(cx + 2, cy - 1, "k")
        else:
            put(cx + 1, cy - 1, "k")
        if fx == "scream":
            put(cx, cy + 1, "k"); put(cx, cy + 2, "k")
        else:
            put(cx - 1, cy + 1, "k"); put(cx, cy + 1 if cy + 2 > y1 else cy + 2, "k"); put(cx + 1, cy + 1, "k")
    elif fx == "zz":
        for dx in (-2, -1, 1, 2):
            put(cx + dx, cy, "k")
        for dx, dy in ((0, 0), (1, 0), (2, 0), (1, 1), (0, 2), (1, 2), (2, 2)):  # a little z
            put(x1 + 1 + dx, y0 - 3 + dy, "w")
    elif fx == "hat":
        for x in range(cx - 2, cx + 3):
            put(x, y0 - 1, "k")
        for y in (y0 - 3, y0 - 2):
            for x in range(cx - 1, cx + 2):
                put(x, y, "k")
    elif fx == "crown":
        for x in range(cx - 2, cx + 3):
            put(x, y0 - 1, "y")
        put(cx - 2, y0 - 2, "y"); put(cx, y0 - 2, "Y"); put(cx + 2, y0 - 2, "y")
    elif fx == "legs":
        put(x0 - 1, cy, "s"); put(x0 - 2, cy - 1, "s"); put(x1 + 1, cy, "s"); put(x1 + 2, cy - 1, "s")
        put(cx - 2, y1, "s"); put(cx + 2, y1, "s")
    elif fx == "twin":
        for x, y in fruit:
            put(x + 3, y + 1, rows[y][x], True)
    elif fx == "notes":
        nx = x1 + 2 if x1 + 3 < W else x0 - 3
        for x, y in ((nx, y0 - 2), (nx, y0 - 1), (nx - 1, y0), (nx + 1, y0 - 2)):
            put(x, y, "k")
    elif fx == "hearts":
        for x, y in ((x1, y0 - 2), (x1 + 2, y0 - 2), (x1 + 1, y0 - 1), (x1, y0 - 1), (x1 + 2, y0 - 1)):
            put(x, y, "m", True)
    elif fx in ("glow", "sparkle"):
        for x, y in ((x0 - 1, y0 - 1), (x1 + 1, y0), (x0 - 1, y1)):
            put(x, y, "w", True)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                put(x + dx, y + dy, "h", True)
    elif fx == "smoke":
        put(cx - 1, y0 - 1, "n", True); put(cx, y0 - 2, "N", True); put(cx + 1, y0 - 3, "n", True)
    elif fx == "stripes":
        for x, y in fruit:
            if y % 2 == 0:
                grid[y][x] = "k" if grid[y][x] == "y" else "y"
    elif fx in ("giant", "tiny"):
        for x, y in fruit:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                put(x + dx, y + dy, "k" if fx == "giant" else "c", True)
    return ["".join(row) for row in grid]


def packet(rows, pal, swap=None, mutant=False, rare=False):
    """A seed packet with the ripe plant on it."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = img.load()
    paper, dark = (MUTANT, MUTANT_DARK) if mutant else (PAPER, PAPER_DARK)
    edge = GOLD if rare else PAPER_EDGE
    for y in range(2, H):
        for x in range(1, W - 1):
            px[x, y] = paper + (255,)
    for x in range(1, W - 1):  # the folded top, the bottom band
        px[x, 2] = px[x, 3] = dark + (255,)
        px[x, H - 4] = px[x, H - 3] = dark + (255,)
    for x in range(3, W - 3, 2):  # the crimp
        px[x, 1] = dark + (255,)
    for y in range(2, H):
        px[0, y] = px[W - 1, y] = edge + (255,)
    for x in range(0, W):
        px[x, H - 1] = edge + (255,)
    swap = swap or {}
    # the plant, centred in the window between the bands
    width = max((len(r) for r in rows), default=0)
    cols = [i for i in range(width) if any(i < len(r) and r[i] != "." for r in rows)]
    lo, hi = (min(cols), max(cols)) if cols else (0, 0)
    ox = (W - (hi - lo + 1)) // 2 - lo
    oy = 5 + max(0, (H - 9 - len(rows)) // 2)
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            col = pal.get(swap.get(ch, ch))
            x, y = i + ox, j + oy
            if col and 1 <= x < W - 1 and 4 <= y < H - 4:
                px[x, y] = col + (255,)
    if mutant:  # ✦ in the corner
        for x, y in ((W - 4, 5), (W - 5, 6), (W - 4, 6), (W - 3, 6), (W - 4, 7)):
            px[x, y] = (GOLD if rare else (255, 255, 255)) + (255,)
    return img.resize((W * SCALE, H * SCALE), Image.NEAREST)


class Command(BaseCommand):
    help = "Draw a pixel-art seed packet for every crop and mutation seed (static/img/tomato/seeds/)."

    def handle(self, *args, **opts):
        from mainapp import tomato_garden as G
        pal, art, variants = tables()
        out = Path(settings.BASE_DIR) / "static/img/tomato/seeds"
        out.mkdir(parents=True, exist_ok=True)
        made = 0
        for seed, crop in G.CROPS.items():
            if crop.get("base") or crop.get("variant") or crop.get("product"):  # a mutation's seed: drawn below, from its crop
                continue
            rows = (hybrid_rows(art, *crop["parents"]) if crop.get("hybrid") else None) or art.get("ripe_" + seed) or art.get("leafy")
            packet(rows, pal).save(out / f"{seed}.png")
            made += 1
            for vid, _emoji, _name, rare in G.MUTATIONS.get(seed, []):
                v = variants.get(vid, {})
                packet(marked(rows, v.get("fx", ""), v.get("scale", 1.0)), pal, v.get("swap"), mutant=True, rare=rare).save(out / f"seed_{vid}.png")
                made += 1
        self.stdout.write(f"{made} seed packets in {out}")
