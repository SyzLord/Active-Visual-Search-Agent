"""Check that the live scheduler reconstructs frozen geometry and read inputs."""

from copy import deepcopy
from hashlib import sha256
import json

from ..plugins import stamp


class RecordedReader:
    def __init__(self, steps):
        self.steps = steps
        self.used = 0

    def recognize(self, encoded, size, mode):
        if self.used >= len(self.steps):
            raise ValueError("Replay requested an extra OCR observation")
        row = self.steps[self.used]
        if list(size) != row["size"] or mode != row["engine_mode"]:
            raise ValueError(f"Replay OCR input geometry or mode changed at step {row['step']}")
        if sha256(encoded).hexdigest() != row["input_sha256"]:
            raise ValueError(f"Replay OCR input SHA-256 changed at step {row['step']}")
        self.used += 1
        return deepcopy(row["raw_normalized"])

    def check_consumed(self):
        if self.used != len(self.steps):
            raise ValueError(f"Replay used {self.used}/{len(self.steps)} OCR observations")


def replay_stamp(task, pages, policy, date, record):
    expected = record["trace"]
    cost = expected["baseline_total_pixels"] - expected["preview_pixels"]
    cut, = [step["step"] for step in expected["steps"] if step["spent"] == cost]
    first = RecordedReader(expected["steps"][:cut])
    initial = stamp.run_query("horizontal-footer", task, pages, first)
    first.check_consumed()
    extra = RecordedReader(expected["steps"][cut:])
    trace = stamp.POLICIES[policy](initial, task, pages, extra)
    extra.check_consumed()
    if json.loads(json.dumps(trace)) != expected:
        raise ValueError("Replay trace differs from the frozen trace")
    decision = stamp.source_checked(trace, {page.key: page.size for page in pages}, stamp.requested_date(date))
    if json.loads(json.dumps(decision)) != record["decision"]:
        raise ValueError("Replay decision differs from the frozen decision")
    return first.used + extra.used
