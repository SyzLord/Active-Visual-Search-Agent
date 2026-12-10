from base64 import b64decode
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from time import sleep
import unittest

from avsa.benchmark.corpus import example
from avsa.core.task import parse_task
from avsa.query import run_query
from avsa.readers.openai_compatible import OpenAICompatibleVLMReader
from test_core import words_for


def reply(value, *, with_usage=True):
    payload = {"choices": [{"message": {"content": json.dumps({"lines": words_for(value)})}}]}
    if with_usage:
        payload["usage"] = {"prompt_tokens": 18, "completion_tokens": 7, "total_tokens": 25}
    return payload


@contextmanager
def mock_endpoint(respond):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), payload))
            status, response, delay = respond(len(requests))
            if delay:
                sleep(delay)
            data = json.dumps(response).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # An intentionally timed-out client may close before the reply.
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            thread.join(timeout=2)


class VLMReaderTests(unittest.TestCase):
    def query(self, endpoint, example_id="scoped-conflict", **options):
        pages, raw = example(example_id, index=True)
        with OpenAICompatibleVLMReader(endpoint, "local-mock", **options).open() as engine:
            return run_query(parse_task(raw), pages, 1_000_000, engine)

    def assert_paid(self, trace):
        self.assertGreater(trace["spent"], 0)
        self.assertEqual(trace["spent"], sum(step["pixels"] for step in trace["steps"]))
        self.assertLessEqual(trace["spent"], trace["budget"])
        self.assertEqual(len(trace["steps"]), trace["reader_metrics"]["calls"])
        for step in trace["steps"]:
            self.assertEqual(step["pixels"], step["size"][0] * step["size"][1])
            self.assertGreaterEqual(step["reader_metrics"]["latency_ms"], 0)

    def test_live_mock_crop_anchors_token_latency_and_pixel_ledger(self):
        with mock_endpoint(lambda _: (200, reply(527), 0)) as (endpoint, calls):
            trace = self.query(endpoint, api_key="mock-only")
        self.assert_paid(trace)
        self.assertEqual(trace["answer"]["value"], "527")
        (path, authorization, body), = calls
        step, = trace["steps"]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(authorization, "Bearer mock-only")
        self.assertEqual(body["model"], "local-mock")
        text, image = body["messages"][1]["content"]
        self.assertEqual(json.loads(text["text"])["anchors"], ["Reserve load"])
        self.assertEqual(json.loads(text["text"])["size"], step["size"])
        encoded = b64decode(image["image_url"]["url"].split(",", 1)[1], validate=True)
        self.assertEqual(sha256(encoded).hexdigest(), step["input_sha256"])
        metrics = step["reader_metrics"]
        self.assertEqual((metrics["status"], metrics["http_status"]), ("ok", 200))
        self.assertEqual((metrics["prompt_tokens"], metrics["completion_tokens"], metrics["total_tokens"]),
                         (18, 7, 25))
        self.assertEqual(trace["reader_metrics"]["total_tokens"], 25)

    def test_http_500_pays_for_every_attempt(self):
        with mock_endpoint(lambda _: (500, {"error": "mock failure"}, 0)) as (endpoint, calls):
            trace = self.query(endpoint)
        self.assert_paid(trace)
        self.assertEqual(len(trace["steps"]), len(calls))
        self.assertIsNone(trace["answer"])
        self.assertEqual(trace["reader_metrics"]["failures"], len(calls))
        for step in trace["steps"]:
            info = step["reader_metrics"]
            self.assertEqual((info["status"], info["http_status"]), ("http_error", 500))
            self.assertIsNone(info["total_tokens"])

    def test_timeouts_are_charged(self):
        with mock_endpoint(lambda _: (200, reply(527), .4)) as (endpoint, calls):
            trace = self.query(endpoint, timeout=.1)
        self.assert_paid(trace)
        self.assertEqual(len(trace["steps"]), len(calls))
        self.assertEqual(trace["reader_metrics"]["failures"], len(calls))
        self.assertIsNone(trace["answer"])
        for step in trace["steps"]:
            self.assertEqual(step["reader_metrics"]["status"], "timeout")
            self.assertIsNone(step["reader_metrics"]["total_tokens"])
            self.assertGreater(step["reader_metrics"]["latency_ms"], 50)

    def test_distinct_cross_page_values_withhold_answer(self):
        with mock_endpoint(lambda number: (200, reply(257 if number == 1 else 527), 0)) as (endpoint, calls):
            trace = self.query(endpoint, "conflict")
        self.assert_paid(trace)
        self.assertEqual(len(calls), 2)
        self.assertEqual(trace["status"], "conflict")
        self.assertIsNone(trace["answer"])
        candidates = trace["field_assessments"]["A"]["evidence"]
        self.assertEqual({(row["page"], row["value"]) for row in candidates},
                         {("d01-p01", "257"), ("d01-p02", "527")})
        self.assertEqual(trace["reader_metrics"]["total_tokens"], 50)

    def test_success_after_a_failed_read_still_requires_review(self):
        def respond(number):
            if number == 1:
                return 500, {"error": "mock failure"}, 0
            return 200, reply(527, with_usage=False), 0

        with mock_endpoint(respond) as (endpoint, _):
            trace = self.query(endpoint)
        self.assert_paid(trace)
        self.assertEqual(trace["status"], "needs_review")
        self.assertIsNone(trace["answer"])
        self.assertEqual(trace["reader_metrics"]["failures"], 1)
        self.assertIsNone(trace["reader_metrics"]["total_tokens"])
