"""Crop geometry in source-image coordinates."""

from dataclasses import dataclass
from math import sqrt
import re


THUMB_EDGE = 352
PREVIEW_EDGE = 224
DETAIL_EDGE = 640
BUDGETS = (320_000, 650_000, 1_100_000)
PRIMARY_BUDGET = BUDGETS[1]
WORD = re.compile(r"[A-Za-z0-9]+")


def tokens(text):
    return tuple(word.lower() for word in WORD.findall(text))


@dataclass(frozen=True)
class ViewSpec:
    key: str
    tile: int
    scale: str
    box: tuple
    size: tuple

    @property
    def pixels(self):
        return self.size[0] * self.size[1]


def fit_edge(box, edge):
    width, height = box[2] - box[0], box[3] - box[1]
    ratio = min(1.0, edge / max(width, height))
    return max(1, int(width * ratio)), max(1, int(height * ratio))


def fit_area(box, pixels):
    if pixels < 1:
        raise ValueError("像素预算必须大于零")
    width, height = box[2] - box[0], box[3] - box[1]
    ratio = min(1.0, sqrt(pixels / (width * height)))
    out_width, out_height = max(1, int(width * ratio)), max(1, int(height * ratio))
    if out_width * out_height > pixels:
        return min(out_width, pixels), min(out_height, max(1, pixels // out_width))
    return out_width, out_height


def observation_specs(size):
    """A fixed overlapping grid. Boxes are in original image pixels."""
    width, height = size
    rows, cols = (4, 3) if height >= width else (3, 4)
    full = (0, 0, width, height)
    specs = {"thumb": ViewSpec("thumb", -1, "thumb", full, fit_edge(full, THUMB_EDGE))}
    for row in range(rows):
        for col in range(cols):
            x0 = max(0, int((col - 0.15) * width / cols))
            y0 = max(0, int((row - 0.15) * height / rows))
            x1 = min(width, max(x0 + 1, int((col + 1.15) * width / cols)))
            y1 = min(height, max(y0 + 1, int((row + 1.15) * height / rows)))
            box = (x0, y0, x1, y1)
            tile = row * cols + col
            for mode, edge in (("preview", PREVIEW_EDGE), ("detail", DETAIL_EDGE)):
                key = f"{tile}:{mode}"
                specs[key] = ViewSpec(key, tile, mode, box, fit_edge(box, edge))
    return specs


def full_spec(size, pixels):
    box = (0, 0, *size)
    return ViewSpec(f"full:{pixels}", -1, "full", box, fit_area(box, pixels))


def contains_point(box, x, y):
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def overlap(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return width * height


def area(box):
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def union_box(boxes):
    return [
        min(box[0] for box in boxes), min(box[1] for box in boxes),
        max(box[2] for box in boxes), max(box[3] for box in boxes),
    ]


def project(box, original):
    x, y, right, bottom = original
    return [
        x + box[0] * (right - x), y + box[1] * (bottom - y),
        x + box[2] * (right - x), y + box[3] * (bottom - y),
    ]
