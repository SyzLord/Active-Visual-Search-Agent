"""Only the environment holds the original image. OCR receives one raster at a time."""

from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryFile
from threading import Event, Timer


SOURCE = Path(__file__).with_name("ocr.cjs")
ROOT = SOURCE.parent
BASELINE_MODEL = (Path(__file__).resolve().parents[2] / "archive/studies/materialized/outputs"
                  / "document-evidence-agent-v3.2/data/ocr/eng.traineddata")


class ReaderRuntime:
    def __init__(self):
        self.model = Path(os.environ.get("AVSA_TESSERACT_MODEL", BASELINE_MODEL)).resolve()
        bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node"
        self.node = os.environ.get("VISUAL_SEARCH_NODE") or shutil.which("node")
        if not self.node and (bundled / "bin/node").is_file():
            self.node = str(bundled / "bin/node")
        if not self.node:
            raise RuntimeError("请安装 Node.js 18 或以上，或设置 VISUAL_SEARCH_NODE。")
        self.env = os.environ.copy()
        modules = [p for p in [self.env.get("NODE_PATH"), str(bundled / "node_modules")] if p]
        self.env["NODE_PATH"] = os.pathsep.join(modules)
        version = subprocess.run(
            [self.node, "-p", "require('tesseract.js/package.json').version + '/' + require('tesseract.js-core/package.json').version"],
            cwd=ROOT, env=self.env, text=True, capture_output=True, timeout=15,
        )
        if version.returncode:
            raise RuntimeError("缺少 Tesseract.js。请在项目目录执行 npm install。")
        if not self.model.is_file():
            raise RuntimeError("缺少兼容 OCR 权重。请恢复归档或设置 AVSA_TESSERACT_MODEL。")
        self.version = version.stdout.strip()
        self.model_hash = sha256(self.model.read_bytes()).hexdigest()
        self.identifier = f"tesseract-js-{self.version}-{self.model_hash[:12]}-{sha256(SOURCE.read_bytes()).hexdigest()[:12]}"


    def open(self):
        return OCR(self)


class OCR:
    def __init__(self, runtime, timeout=45):
        if timeout <= 0:
            raise ValueError("OCR timeout must be positive")
        self.timeout = timeout
        self.closed = False
        self.log = TemporaryFile()
        try:
            self.process = subprocess.Popen(
                [runtime.node, str(SOURCE), str(runtime.model)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self.log, text=True, encoding="utf-8", bufsize=1, env=runtime.env, cwd=ROOT,
            )
        except OSError:
            self.log.close()
            raise

    def diagnostics(self):
        end = self.log.seek(0, os.SEEK_END)
        self.log.seek(max(0, end - 1600))
        return self.log.read().decode("utf-8", errors="replace").strip()

    def recognize(self, encoded, size, mode="page"):
        if self.closed or self.process.poll() is not None:
            raise RuntimeError("OCR 进程已退出，请重新开始请求")
        payload = {"image": b64encode(encoded).decode("ascii"), "size": size, "mode": mode}
        expired = Event()

        def abort():
            expired.set()
            try:
                self.process.kill()
            except ProcessLookupError:
                pass

        timer = Timer(self.timeout, abort)
        timer.daemon = True
        timer.start()
        try:
            self.process.stdin.write(json.dumps(payload) + "\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
        except BrokenPipeError as exc:
            if expired.is_set():
                raise RuntimeError("OCR 超时，进程已终止，可重新提交任务") from exc
            raise RuntimeError(f"OCR 进程提前退出。{self.diagnostics()}") from exc
        finally:
            timer.cancel()
            timer.join()
        if expired.is_set():
            raise RuntimeError("OCR 超时，进程已终止，可重新提交任务")
        if not line:
            raise RuntimeError(f"OCR 进程退出，未返回识别结果。{self.diagnostics()}")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(f"OCR 识别失败：{reply['error']}")
        return reply["lines"]

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        finally:
            self.process.stdout.close()
            self.log.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
