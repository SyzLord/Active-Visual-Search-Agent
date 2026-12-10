"""Record actual encoded raster geometry, normalized words, and input digests."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO

from PIL import Image


class InputMeter:
    def __init__(self, engine, *, anchors=()):
        self.engine = engine
        self.calls = []
        self.anchors = anchors

    def recognize(self, encoded, size, mode):
        with Image.open(BytesIO(encoded)) as raster:
            if raster.size != tuple(size):
                raise ValueError("实际 OCR 输入尺寸与裁剪计划不一致")
        measured_read = getattr(self.engine, "recognize_with_metrics", None)
        metrics = None
        if measured_read is None:
            lines = self.engine.recognize(encoded, size, mode)
        else:
            result = measured_read(encoded, size, mode, anchors=self.anchors)
            lines, metrics = result.lines, result.metrics
        call = {
            "size": list(size),
            "mode": mode,
            "raw_normalized": deepcopy(lines),
            "input_sha256": sha256(encoded).hexdigest(),
        }
        if metrics is not None:
            call["reader_metrics"] = asdict(metrics)
        self.calls.append(call)
        return lines
