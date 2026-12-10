"""Run preserved stamp policies against the shared raster meter."""

from ...readers.meter import InputMeter
from . import heading
from .dates import requested_date
from .letter_search import run_letter
from .receipt import run_receipt


def stage(step):
    if "stage" in step:
        return step["stage"]
    name = step["view"]
    if name.startswith("stamp:"):
        return "side"
    if name.startswith("article-confirm:"):
        return "text-reread"
    if name.startswith("article-"):
        return "body"
    return "global"


def inspect_trace(trace, meter, date_id):
    steps = trace["steps"]
    paid = 0
    for number, (step, call) in enumerate(zip(steps, meter.calls, strict=True), 1):
        width, height = call["size"]
        assert step["size"] == call["size"] and step["pixels"] == width * height and step["step"] == number
        paid += step["pixels"]
        assert paid == step["spent"]
        step["stage"] = stage(step)
        step["engine_mode"] = call["mode"]
        step["raw_normalized"] = call["raw_normalized"]
    preview = 0
    for item in trace["preview_observations"]:
        width, height = item["size"]
        assert width * height == item["pixels"]
        preview += item["pixels"]
    assert paid == trace["spent"] and preview == trace["preview_pixels"]
    assert paid + preview == trace["total_pixels"] <= trace["budget"] == 1_000_000
    assert trace["ocr_calls"] == len(steps)
    stages = {step["stage"] for step in steps}
    hit_steps = {}
    for hit in trace["evidence"]:
        step, = [item for item in steps if item["view"] == hit["view"] and item["page"] == hit["page"]]
        hit_steps[hit["field"]] = step
    found = hit_steps.get(date_id, {})
    date_stage = found.get("stage")
    return {
        "early_date": bool(date_stage and date_stage != "global"), "date_stage": date_stage,
        "footer_tried": "footer" in stages, "footer_date": date_stage == "footer" or (
            date_stage == "date-reread" and found["view"].startswith("footer-")),
        "date_reread": "date-reread" in stages, "text_reread": "text-reread" in stages,
        "reread_pixels": sum(step["pixels"] for step in steps if step["stage"] in {"text-reread", "date-reread"}),
        "fallback": "global" in stages, "fallback_added": any(step["stage"] == "global" for step in hit_steps.values())
    }


def run_query(policy, task, pages, engine):
    if policy == "receipt-year":
        runner = run_receipt
    elif policy == "horizontal-footer":
        runner = run_letter
    elif policy == "heading-first":
        runner = lambda query, inputs, budget, reader: heading.run_reserved(
            query, inputs, budget, reader, cross_probe=True)
    else:
        raise ValueError(f"Unknown policy {policy}")
    meter = InputMeter(engine)
    trace = runner(task, pages, 1_000_000, meter)
    inspect_trace(trace, meter, task.fields[0].id)
    for step,call in zip(trace["steps"],meter.calls,strict=True):
        step["input_sha256"] = call["input_sha256"]
    return trace
