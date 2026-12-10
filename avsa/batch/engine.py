"""Validate and execute version-one manifests against the shared runtime."""

from hashlib import sha256
from importlib.metadata import version
import os
from pathlib import Path
import platform
import stat

from ..core import documents
from ..core.task import parse_task
from ..plugins import stamp
from ..query import run_query


BUDGET = 1_000_000


def runtime_identity():
    package = Path(__file__).resolve().parents[1]
    fingerprint = sha256()
    for path in sorted(package.rglob("*.py")):
        fingerprint.update(path.relative_to(package).as_posix().encode() + b"\0")
        fingerprint.update(sha256(path.read_bytes()).digest())
    return {
        "code": fingerprint.hexdigest(),
        "python": platform.python_version(),
        "python_dependencies": {name: version(name) for name in ("Pillow", "numpy", "pypdfium2")},
    }


def bounded_source(path, limit):
    if not path.is_file():
        raise ValueError(f"只能读取普通文件：{path.name}")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"只能读取普通文件：{path.name}")
        if info.st_size > limit:
            raise ValueError(f"输入超出单文件 16 MiB 或总计 32 MiB 的限制：{path.name}")
        data = handle.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f"输入读取时超出大小限制：{path.name}")
        return data


class Engine:
    def __init__(self, runtime=None):
        self.runtime = runtime

    def configure(self):
        if self.runtime is None:
            from ..readers.tesseract_js import ReaderRuntime

            self.runtime = ReaderRuntime()
        return {"ocr": self.runtime.identifier, **runtime_identity()}

    def check(self, job, root):
        kind = job.get("kind")
        shared = {"id", "kind", "files", "pages", "pixel_budget"}
        if type(job.get("pixel_budget", BUDGET)) is not int or job.get("pixel_budget", BUDGET) != BUDGET:
            raise ValueError("每项 pixel_budget 固定为 1000000")
        if kind == "stamp":
            if set(job) - shared - {"date", "text", "policy"}:
                raise ValueError("收件章任务含未知字段")
            policy = job.get("policy", "month-routed-stamp")
            if not isinstance(policy, str) or policy not in stamp.POLICIES:
                raise ValueError("收件章 policy 应为 month-routed-stamp 或 spare-stamp")
            if not all(isinstance(job.get(key), str) for key in ("date", "text")):
                raise ValueError("收件章任务需要 date 和 text")
            task = stamp.make_task(job["date"], job["text"])
        elif kind == "document":
            if set(job) - shared - {"task"}:
                raise ValueError("文档任务含未知字段")
            policy = "audited"
            task = parse_task(job.get("task"))
        else:
            raise ValueError("kind 应为 stamp 或 document")
        paths = job.get("files")
        if not isinstance(paths, list) or not 1 <= len(paths) <= documents.MAX_PAGES or not all(
            isinstance(path, str) and path.strip() and "\0" not in path and not Path(path).anchor
            for path in paths
        ):
            raise ValueError("files 须包含 1–24 个相对于任务清单的文件路径")
        selected = job.get("pages")
        if selected is not None and (not isinstance(selected, str) or not selected.strip()):
            raise ValueError("pages 使用 2,5-8 格式")
        numbers = documents.page_range(selected)
        items, sources = [], []
        left = documents.MAX_TOTAL_FILE
        for entry in paths:
            path = root / entry
            try:
                data = bounded_source(path, min(documents.MAX_FILE, left))
            except OSError as exc:
                raise ValueError(f"{entry}：{exc.strerror}") from exc
            left -= len(data)
            items.append((path.name, data))
            sources.append({"path": entry, "bytes": len(data), "sha256": sha256(data).hexdigest()})
        fields = task.fields if kind == "document" else ()
        pages = documents.load_files(items, numbers, fields)
        available = {page.key for page in pages}
        if any(set(field.pages) - available for field in task.fields):
            raise ValueError("字段 pages 包含不在输入中的页面 ID")
        return task, policy, pages, sources

    def execute(self, job, prepared):
        task, policy, pages, sources = prepared
        # A fresh reader per task isolates process exits and recognition timeouts.
        with self.runtime.open() as reader:
            if job["kind"] == "stamp":
                base = stamp.run_query("horizontal-footer", task, pages, reader)
                trace = stamp.POLICIES[policy](base, task, pages, reader)
                decision = stamp.source_checked(trace, {p.key: p.size for p in pages},
                                                stamp.requested_date(job["date"]))
            else:
                trace = run_query(task, pages, BUDGET, reader, policy)
                decision = {key: trace[key] for key in ("status", "answer", "evidence", "field_assessments")}
                decision["cost"] = {"preview": 0, "ocr": trace["spent"], "total": trace["spent"]}
        return {
            "id": job["id"], "kind": job["kind"], "policy": policy,
            "ocr": self.runtime.identifier, "sources": sources,
            "pages": [{"id": p.key, "name": p.name, "size": list(p.size), "fingerprint": p.digest}
                      for p in pages],
            "decision": decision, "trace": trace,
        }
