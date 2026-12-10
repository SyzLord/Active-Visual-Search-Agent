"""Shared query execution with a strict physical-raster ledger cross-check."""

from .readers.meter import InputMeter
from .routing.scheduler import DEFAULT_STRATEGY, run


def run_query(task, pages, budget, engine, strategy=DEFAULT_STRATEGY, ranker=None, capture=None):
    meter = InputMeter(engine)
    trace = run(task, pages, budget, lambda page, spec: page.observe(spec, meter, capture=capture),
                strategy, ranker)
    pixels = 0
    for index, (step, call) in enumerate(zip(trace["steps"], meter.calls, strict=True), 1):
        width, height = call["size"]
        cost = width * height
        pixels += cost
        actual = (index, call["size"], cost, pixels, len(call["raw_normalized"]))
        expected = tuple(step[key] for key in ("step", "size", "pixels", "spent", "ocr_lines"))
        if expected != actual:
            raise RuntimeError("OCR 实际输入与账本不一致")
        step.update(engine_mode=call["mode"], input_sha256=call["input_sha256"],
                    raw_normalized=call["raw_normalized"])
    if trace["spent"] != pixels or pixels > budget or trace["ocr_calls"] != len(meter.calls):
        raise RuntimeError("文档检索超出像素预算或账本不一致")
    return trace
