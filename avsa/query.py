"""Shared query execution with a strict physical-raster ledger cross-check."""

from .readers.meter import InputMeter
from .routing.scheduler import DEFAULT_STRATEGY, run


def run_query(task, pages, budget, engine, strategy=DEFAULT_STRATEGY, ranker=None, capture=None):
    meter = InputMeter(engine, anchors=tuple(field.anchor for field in task.fields))
    trace = run(task, pages, budget, lambda page, spec: page.observe(spec, meter, capture=capture),
                strategy, ranker)
    pixels = 0
    measured = []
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
        if "reader_metrics" in call:
            step["reader_metrics"] = call["reader_metrics"]
            measured.append(step["reader_metrics"])
    if trace["spent"] != pixels or pixels > budget or trace["ocr_calls"] != len(meter.calls):
        raise RuntimeError("文档检索超出像素预算或账本不一致")
    if measured:
        failures = sum(item["status"] != "ok" for item in measured)
        totals = {"calls": len(measured), "failures": failures,
                  "latency_ms": round(sum(item["latency_ms"] for item in measured), 3)}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            values = [item[key] for item in measured]
            totals[key] = sum(values) if all(value is not None for value in values) else None
        trace["reader_metrics"] = totals
        if failures and trace["status"] == "answered":
            trace.update(status="needs_review", answer=None)
    return trace
