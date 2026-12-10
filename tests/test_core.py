from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from avsa.batch.engine import Engine
from avsa.batch.manifest import manifest
from avsa.benchmark.corpus import example
from avsa.benchmark.replay import replay_stamp
from avsa.core.geometry import ViewSpec
from avsa.core.ledger import Ledger
from avsa.core.task import parse_task
from avsa.query import run_query
from avsa.routing.ranker import Ranker, WEIGHTS


ROOT = Path(__file__).resolve().parents[1]


def words_for(value):
    words = [
        {"text": "Reserve", "box": [.055, .23, .31, .76], "confidence": .95},
        {"text": "load", "box": [.33, .23, .50, .76], "confidence": .95},
        {"text": str(value), "box": [.53, .23, .65, .76], "confidence": .95},
    ]
    return [{"text": f"Reserve load {value}", "box": [.055, .23, .65, .76],
             "confidence": .95, "words": [dict(word) for word in words], "raw_words": words}]


class ScriptedReader:
    def __init__(self, values):
        self.values = iter(values)
        self.inputs = []

    def recognize(self, encoded, size, mode):
        self.inputs.append((size, sha256(encoded).hexdigest()))
        return words_for(next(self.values))


class CoreTests(unittest.TestCase):
    def test_ledger_checks_budget_and_duplicates_before_recognition(self):
        ledger = Ledger(1000)
        page = SimpleNamespace(key="p01")
        view = ViewSpec("view", -1, "detail", (0, 0, 30, 50), (20, 25))
        calls = []

        def recognize(page_arg, spec):
            calls.append((page_arg, spec))
            return {"size": list(spec.size), "box": list(spec.box), "lines": []}

        ledger.buy(page, view, recognize, "test")
        with self.assertRaises(ValueError):
            ledger.buy(page, view, recognize, "duplicate")
        with self.assertRaises(ValueError):
            ledger.buy(page, ViewSpec("big", -1, "detail", (0, 0, 30, 50), (30, 50)),
                       recognize, "overspend")
        self.assertEqual(len(calls), 1)
        self.assertEqual(ledger.spent, 500)
        self.assertEqual(ledger.steps[0]["box"], [0, 0, 30, 50])

    def test_conflict_and_scoping_through_real_pdf_and_shared_query(self):
        pages, raw = example("conflict", index=True)
        reader = ScriptedReader([257, 527])
        trace = run_query(parse_task(raw), pages, 2_600_000, reader)
        self.assertEqual(trace["status"], "conflict")
        self.assertIsNone(trace["answer"])
        evidence = trace["field_assessments"]["A"]["evidence"]
        self.assertEqual({hit["page"] for hit in evidence}, {"d01-p01", "d01-p02"})
        self.assertEqual(trace["spent"], sum(w * h for (w, h), _ in reader.inputs))
        self.assertEqual([item["input_sha256"] for item in trace["steps"]],
                         [digest for _, digest in reader.inputs])
        self.assertGreater(evidence[0]["anchor_box"][0], 100)
        pages, raw = example("scoped-conflict", index=True)
        scoped = run_query(parse_task(raw), pages, 2_600_000, ScriptedReader([527]))
        self.assertEqual(scoped["status"], "answered")
        self.assertEqual(scoped["answer"]["value"], "527")
        self.assertEqual(scoped["evidence"][0]["page"], "d01-p02")

    def test_ranker_loads_frozen_feature_order(self):
        ranker = Ranker.load(WEIGHTS)
        self.assertEqual(len(ranker.weights), 14)
        self.assertGreater(ranker.score([0.0] * 14), 0)

    def test_frozen_griffith_replay(self):
        demo = ROOT / "tests/fixtures/frozen/demo-griffith.json"
        expected = json.loads(demo.read_text(encoding="utf-8"))
        batch = ROOT / "examples/batch/quickstart.json"
        jobs, _ = manifest(batch)
        job, = jobs
        task, policy, pages, sources = Engine().check(job, batch.parent)
        self.assertEqual([source["sha256"] for source in sources],
                         [page["input_fingerprint"] for page in expected["pages"]])
        self.assertEqual(replay_stamp(task, pages, policy, job["date"], expected), 11)
        self.assertEqual(expected["decision"]["cost"]["total"], 938_863)
