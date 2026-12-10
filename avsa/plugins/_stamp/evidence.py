"""Require a stamped date and the text anchor to be proven on the same page."""

from .audit import pixel_cost, provenance


def encloses(outer, inner):
    # The two independent coordinate projections can differ by floating-point rounding.
    epsilon = .01
    return (outer[0] <= inner[0] + epsilon and outer[1] <= inner[1] + epsilon
            and outer[2] >= inner[2] - epsilon and outer[3] >= inner[3] - epsilon)


def source_checked(trace, sizes, date):
    observed, candidates = provenance(trace, sizes, date.month, date.day)
    hits = {hit["field"]: hit for hit in trace["evidence"]}
    date_hit = hits.get("A")
    body = hits.get("B")
    stamp = None
    if date_hit and date_hit.get("canonical_date") == date.isoformat():
        for proof in candidates:
            if (proof["exact_prefix"] and proof["year"] == str(date.year)
                    and proof["page"] == date_hit["page"] and proof["year_view"] == date_hit["view"]
                    and encloses(date_hit["anchor_box"], proof["prefix_box"])
                    and encloses(date_hit["anchor_box"], proof["year_box"])):
                stamp = proof
                break

    same_page = bool(stamp and body and stamp["page"] == body["page"])
    status = "verified" if same_page else "partial" if body or stamp or observed else "unresolved"
    reasons = []
    if not stamp:
        reasons.append("date_hit_has_no_footer_proof" if date_hit else "receipt_date_unread")
    if not body:
        reasons.append("phrase_unread")
    if stamp and body and not same_page:
        reasons.append("different_pages")
    return {"status": status, "reasons": reasons, "requested_date": date.isoformat(),
            "observed_year": observed, "receipt_date_evidence": stamp, "phrase_evidence": body,
            "same_page_verified": same_page, "cost": pixel_cost(trace)}
