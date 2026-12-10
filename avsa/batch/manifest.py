"""Parse a strict version-one task manifest and hash canonical JSON."""

from hashlib import sha256
import json
import re


MAX_MANIFEST_BYTES = 4 * 1024 * 1024


def unique_object(pairs):
    result = {}
    for name,value in pairs:
        if name in result:
            raise ValueError(f"JSON 字段重复：{name}")
        result[name] = value
    return result


def invalid_constant(value):
    raise ValueError(f"JSON 不支持 {value}")


def manifest(path):
    with path.open("rb") as handle:
        encoded = handle.read(MAX_MANIFEST_BYTES+1)
    if len(encoded)>MAX_MANIFEST_BYTES:
        raise ValueError("任务清单最多 4 MiB")
    root = json.loads(encoded,object_pairs_hook=unique_object,parse_constant=invalid_constant)
    if not isinstance(root,dict) or set(root)!={"version","jobs"} or type(root["version"]) is not int or root["version"]!=1:
        raise ValueError("清单根对象须包含 version=1 和 jobs")
    jobs = root["jobs"]
    if not isinstance(jobs,list) or not jobs:
        raise ValueError("jobs 必须是非空列表")
    ids = set()
    for index,job in enumerate(jobs,1):
        key = job.get("id") if isinstance(job,dict) else None
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",key) or key in ids:
            raise ValueError(f"第 {index} 项缺少有效的唯一 ID")
        ids.add(key)
    canonical = json.dumps(root,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)
    return jobs,sha256(canonical.encode()).hexdigest()
