"""
🧑‍🌾 Gardener portraits: each gardener's own pixel sprite from the garden (mainapp/static/mainapp/js/tomato_garden.js:
PAL, ART and the first walking frame in LEGS), so the machine shows the gardener you'll actually meet instead of an
emoji that looks different on every device. Run again after adding or redrawing a gardener:

    python manage.py gardener_portraits

Writes static/img/tomato/gardeners/<gardener id>.png (and static/img/tomato/people/<who>.png for the village): the sprite on a square, with a soft dark outline, SCALE× the pixel size.
"""
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image

from mainapp.management.commands.seed_packets import _block, _js, tables

SCALE = 6
SIDE = 16  # the square, in sprite pixels
OUTLINE = (20, 18, 28, 150)


def legs():
    """{name: the first walking frame's rows}."""
    return {name: re.findall(r"'([^']*)'", body) for name, body in re.findall(r"(\w+): \[\[(.*?)\]", _block(_js(), "LEGS"), re.S)}


def portrait(rows, pal):
    w = max(len(r) for r in rows)
    img = Image.new("RGBA", (SIDE, SIDE), (0, 0, 0, 0))
    ox, oy = (SIDE - w) // 2, max(0, SIDE - len(rows) - 1)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in pal:
                img.putpixel((ox + x, oy + y), (*pal[ch], 255))
    edge = img.copy()  # a 1-pixel outline around the figure, so it reads on light and dark cards alike
    for y in range(SIDE):
        for x in range(SIDE):
            if img.getpixel((x, y))[3]:
                continue
            if any(0 <= x + dx < SIDE and 0 <= y + dy < SIDE and img.getpixel((x + dx, y + dy))[3]
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                edge.putpixel((x, y), OUTLINE)
    return edge.resize((SIDE * SCALE, SIDE * SCALE), Image.NEAREST)


class Command(BaseCommand):
    help = "Draw a portrait of every gardener from the garden's sprites."

    def handle(self, *args, **opts):
        from mainapp import tomato_machine as M
        pal, art, _ = tables()
        feet = legs()
        out = Path(settings.BASE_DIR) / "static/img/tomato/gardeners"
        out.mkdir(parents=True, exist_ok=True)
        done = 0
        for p in M.PRIZES:
            if p["kind"] != "gardener" or p["id"] not in art:
                continue
            portrait(art[p["id"]] + feet.get(p["id"], []), pal).save(out / f"{p['id']}.png")
            done += 1
        self.stdout.write(f"{done} gardener portraits in {out}")
        people = Path(settings.BASE_DIR) / "static/img/tomato/people"  # the village: neighbours and the cottage's visitors
        people.mkdir(parents=True, exist_ok=True)
        done = 0
        for name, rows in art.items():
            if name.startswith("visitor_"):
                portrait(rows + feet.get(name, []), pal).save(people / f"{name[8:]}.png")
                done += 1
        self.stdout.write(f"{done} village portraits in {people}")
