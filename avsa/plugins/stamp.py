"""Receipt stamp policies and source checks used by the batch engine."""

from ..core.task import parse_task
from ._stamp.dates import requested_date
from ._stamp.evidence import source_checked
from ._stamp.refine import refine
from ._stamp.routing import route
from ._stamp.search import run_query


POLICIES = {"spare-stamp": refine, "month-routed-stamp": route}


def make_task(date, text):
    if not requested_date(date) or requested_date(text):
        raise ValueError("请输入完整英式月份日期与英文正文短语")
    return parse_task({"op": "verify", "fields": [{"anchor": date}, {"anchor": text}]})
