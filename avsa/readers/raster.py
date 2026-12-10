"""Render the exact OCR input and project observations onto the original page."""

from io import BytesIO
import numpy as np
from PIL import Image, ImageOps

from ..core.geometry import observation_specs, project


def raster_bytes(image, spec):
    raster = image.crop(spec.box)
    if raster.size != spec.size:
        raster = raster.resize(spec.size, Image.Resampling.LANCZOS)
    if spec.scale == "pdf-line":
        gray = raster.convert("L")
        histogram = gray.histogram()
        if sum(histogram[:128]) > .58 * raster.width * raster.height:
            raster = ImageOps.invert(gray)
    payload = BytesIO()
    raster.save(payload, "JPEG", quality=91)
    return payload.getvalue()


def pixel_features(image):
    gray = np.asarray(image.convert("L").resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32) / 255
    return [
        float(gray.std()),
        float(np.mean(np.abs(np.diff(gray, axis=0)))),
        float(np.mean(gray < 0.72)),
    ]


def project(box, original):
    x, y, right, bottom = original
    return [
        x + box[0] * (right - x), y + box[1] * (bottom - y),
        x + box[2] * (right - x), y + box[3] * (bottom - y),
    ]


class ImageScene:
    def __init__(self, path):
        with Image.open(path) as original:
            self.image = ImageOps.exif_transpose(original).convert("RGB")
        self.size = self.image.size
        if min(self.size) < 16:
            raise ValueError("图像的宽和高均需至少 16 像素")

    def observe(self, spec, ocr, save_to=None, capture=None):
        encoded = raster_bytes(self.image, spec)
        if save_to is not None:
            save_to.write_bytes(encoded)
        if capture is not None:
            capture(spec, encoded)
        lines = ocr.recognize(encoded, spec.size, "line" if spec.scale == "pdf-line" else "page")
        for line in lines:
            line["box"] = project(line["box"], spec.box)
            for word in line["words"] + line.get("raw_words", []):
                word["box"] = project(word["box"], spec.box)
        observation = {"box": list(spec.box), "size": list(spec.size), "lines": lines}
        if spec.key == "thumb":
            with Image.open(BytesIO(encoded)) as thumb:
                width, height = self.size
                observation["tile_pixels"] = {
                    str(tile.tile): pixel_features(thumb.crop((
                        round(tile.box[0] * thumb.width / width),
                        round(tile.box[1] * thumb.height / height),
                        max(1, round(tile.box[2] * thumb.width / width)),
                        max(1, round(tile.box[3] * thumb.height / height)),
                    )))
                    for tile in observation_specs(self.size).values() if tile.scale == "detail"
                }
        return observation
