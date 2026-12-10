from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

from PIL import Image


WORKER = r"""
import sys
from contextlib import contextmanager
from pathlib import Path
from time import sleep
from avsa.batch import cli
from avsa.batch.engine import Engine
from avsa.cli import main

class Reader:
    def recognize(self, encoded, size, mode):
        return []

class Runtime:
    identifier = "local-offline-acceptance"
    opened = 0

    @contextmanager
    def open(self):
        self.opened += 1
        if sys.argv[1] == "pause" and self.opened == 2:
            Path(sys.argv[2]).touch()
            while True:
                sleep(0.05)
        yield Reader()

cli.Engine = lambda: Engine(Runtime())
raise SystemExit(main(["batch", *sys.argv[3:]]))
"""


@contextmanager
def state_connection(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        yield db
    finally:
        db.close()


class CrashAcceptance(unittest.TestCase):
    def test_process_lock_kill_restart_failure_isolation_and_retry(self):
        with TemporaryDirectory() as temporary:
            work = Path(temporary)
            state = work / "run.sqlite"
            source = work / "jobs.json"
            gate = work / "second_job_entered"
            image = work / "page.png"
            Image.new("RGB", (100, 120), "white").save(image)
            jobs = [
                {"id": key, "kind": "document", "files": [name],
                 "task": {"op": "locate", "fields": [{"anchor": "reserve load"}]}}
                for key, name in (("first", image.name), ("interrupted", image.name),
                                  ("bad", "missing.png"), ("after-error", image.name))
            ]
            source.write_text(json.dumps({"version": 1, "jobs": jobs}), encoding="utf-8")

            def command(mode, *args):
                return [sys.executable, "-X", "utf8", "-B", "-c", WORKER, mode, str(gate),
                        *map(str, args)]

            def run(*args):
                return subprocess.run(command("normal", *args), capture_output=True,
                                      encoding="utf-8", timeout=45)

            def current():
                with state_connection(state) as db:
                    return dict(db.execute("SELECT id,state FROM jobs"))

            def digest():
                with state_connection(state) as db:
                    result, = db.execute("SELECT result FROM jobs WHERE id='first'").fetchone()
                return sha256(result.encode()).hexdigest()

            args = ("run", source, "--state", state)
            with (work / "child.log").open("wb") as log:
                with subprocess.Popen(command("pause", *args), stdout=log, stderr=subprocess.STDOUT) as active:
                    try:
                        deadline = monotonic() + 30
                        while not gate.exists() and active.poll() is None and monotonic() < deadline:
                            sleep(.05)
                        self.assertTrue(gate.exists(), (work / "child.log").read_bytes())
                        self.assertEqual(current()["first"], "done")
                        self.assertEqual(current()["interrupted"], "running")
                        original_digest = digest()
                        blocked = run(*args)
                        self.assertEqual(blocked.returncode, 2, blocked.stderr)
                        self.assertIn("已有一个批量进程在写入", blocked.stderr)
                        status = run("status", "--state", state, "--json")
                        self.assertEqual(status.returncode, 0, status.stderr)
                    finally:
                        if active.poll() is None:
                            active.kill()
                        self.assertNotEqual(active.wait(timeout=10), 0)

            resumed = run(*args)
            self.assertEqual(resumed.returncode, 1, resumed.stderr)
            events = [json.loads(line) for line in resumed.stdout.splitlines()]
            self.assertIn({"event": "interrupted", "id": "interrupted"}, events)
            self.assertIn({"event": "skipped", "id": "first", "state": "done"}, events)
            self.assertEqual(current(), {
                "first": "done", "interrupted": "done", "bad": "failed", "after-error": "done",
            })
            self.assertEqual(digest(), original_digest)
            (work / "missing.png").write_bytes(image.read_bytes())
            retry = run(*args, "--retry-failed")
            self.assertEqual(retry.returncode, 0, retry.stderr)
            self.assertEqual([item["id"] for item in map(json.loads, retry.stdout.splitlines())
                              if item["event"] == "started"], ["bad"])
            with state_connection(state) as db:
                rows = db.execute("SELECT job_id,number,outcome FROM attempts ORDER BY rowid").fetchall()
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(rows, [
                ("first", 1, "done"), ("interrupted", 1, "interrupted"),
                ("interrupted", 2, "done"), ("bad", 1, "failed"),
                ("after-error", 1, "done"), ("bad", 2, "done"),
            ])
            self.assertEqual(digest(), original_digest)
            jobs[0]["task"]["fields"][0]["anchor"] = "changed"
            source.write_text(json.dumps({"version": 1, "jobs": jobs}), encoding="utf-8")
            changed = run(*args)
            self.assertEqual(changed.returncode, 2, changed.stderr)
            self.assertIn("清单已变化", changed.stderr)
            self.assertEqual(digest(), original_digest)
            print("Batch acceptance: second writer exit=2, read-only status exit=0, "
                  f"force-kill exit={active.returncode}, resume exit=1 with isolated failure, "
                  "retry exit=0, changed manifest exit=2, committed SHA-256 unchanged.", flush=True)
