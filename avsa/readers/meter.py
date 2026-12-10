"""Record actual encoded raster geometry, normalized words, and input digests."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO

from PIL import Image


class InputMeter:
    def __init__(self, engine):
        self.engine = engine
        self.calls = []

    def recognize(self, encoded, size, mode):
        with Image.open(BytesIO(encoded)) as raster:
            if raster.size != tuple(size):
                raise ValueError("实际 OCR 输入尺寸与裁剪计划不一致")
        lines = self.engine.recognize(encoded, size, mode)
        self.calls.append({
            "size": list(size),
            "mode": mode,
            "raw_normalized": deepcopy(lines),
            "input_sha256": sha256(encoded).hexdigest(),
        })
        return lines
