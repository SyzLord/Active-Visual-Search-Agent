"""Score exact answers and verify source-page evidence geometry."""

from .geometry import area, overlap
from .task import answer


def box_ok(pred, gold):
    if not pred or not gold or min(area(pred), area(gold)) <= 0:
        return False
    intersection = overlap(pred, gold)
    union = area(pred) + area(gold) - intersection
    return intersection / union >= .30 and intersection / area(gold) >= .48


def hit_ok(hit, gold):
    return (
        hit is not None and gold is not None and hit["page"] == gold["page"]
        and box_ok(hit["anchor_box"], gold["anchor_box"])
        and (gold["value"] is None or (
            hit["value"] == gold["value"] and box_ok(hit["value_box"], gold["value_box"])
        ))
    )


def check(case, task, response):
    found = {row["field"]: row for row in response["evidence"]}
    all_present = all(case.gold.values())
    hits = sum(hit_ok(found.get(field), gold) for field, gold in case.gold.items())
    false_cites = sum(not hit_ok(hit, case.gold[field]) for field, hit in found.items())
    expected = answer(task, list(case.gold.values())) if all_present else None
    answer_ok = response["answer"] == expected
    strict = answer_ok and false_cites == 0 and (not all_present or hits == len(case.gold))
    return {"positive": all_present, "evidence_hits": hits, "evidence_total": sum(v is not None for v in case.gold.values()),
            "false_cites": false_cites, "answer_ok": answer_ok, "strict": strict,
            "false_answer": not all_present and response["answer"] is not None}
