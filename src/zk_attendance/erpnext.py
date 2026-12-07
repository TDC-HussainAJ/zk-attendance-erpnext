"""Minimal ERPNext / Frappe REST client and the diff-based sync.

Authentication uses an API key and secret (User > API Access in ERPNext),
read from ``ERPNEXT_API_KEY`` and ``ERPNEXT_API_SECRET``. Only the standard
library is used, so there is nothing to install.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime

from .rules import DayRecord

FIELDS = ["name", "employee", "attendance_date", "status", "working_hours", "in_time", "out_time", "docstatus"]


class ERPNextClient:
    def __init__(self, url: str, api_key: str | None = None, api_secret: str | None = None, timeout: int = 30):
        self.url = url.rstrip("/")
        key = api_key or os.environ.get("ERPNEXT_API_KEY")
        secret = api_secret or os.environ.get("ERPNEXT_API_SECRET")
        if not (key and secret):
            raise RuntimeError("Set ERPNEXT_API_KEY and ERPNEXT_API_SECRET")
        self.auth = f"token {key}:{secret}"
        self.timeout = timeout

    def _req(self, method: str, path: str, body: dict | None = None, query: dict | None = None):
        url = f"{self.url}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": self.auth, "Accept": "application/json", "Content-Type": "application/json",
        })
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode())["data"]

    def list_attendance(self, start: date, end: date, employees: list[str]) -> list[dict]:
        filters = [
            ["attendance_date", "between", [start.isoformat(), end.isoformat()]],
            ["docstatus", "<", 2],
            ["employee", "in", employees],
        ]
        return self._req("GET", "/api/resource/Attendance", query={
            "filters": json.dumps(filters), "fields": json.dumps(FIELDS), "limit_page_length": 0,
        })

    def create_attendance(self, doc: dict) -> dict:
        return self._req("POST", "/api/resource/Attendance", body=doc)

    def update_attendance(self, name: str, changes: dict) -> dict:
        return self._req("PUT", f"/api/resource/Attendance/{urllib.parse.quote(name)}", body=changes)


def _fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None


def to_doc(rec: DayRecord, employee: str) -> dict:
    doc = {
        "employee": employee,
        "attendance_date": rec.day.isoformat(),
        "status": rec.status,
        "working_hours": rec.working_hours,
        "in_time": _fmt(rec.in_time),
        "out_time": _fmt(rec.out_time),
    }
    return doc


@dataclass
class SyncPlan:
    create: list[dict] = field(default_factory=list)
    update: list[tuple[str, dict, dict]] = field(default_factory=list)  # (name, changes, new doc)
    unchanged: int = 0
    locked: list[str] = field(default_factory=list)  # submitted records that differ


def _norm(field_name: str, value):
    if value in (None, ""):
        return None
    if field_name == "working_hours":
        return round(float(value), 2)
    return str(value)[:19]


def plan_sync(docs: list[dict], existing: list[dict]) -> SyncPlan:
    """Diff wanted docs against existing ERPNext Attendance on (employee, date)."""
    by_key = {(e["employee"], str(e["attendance_date"])): e for e in existing}
    plan = SyncPlan()
    for doc in docs:
        cur = by_key.get((doc["employee"], doc["attendance_date"]))
        if cur is None:
            plan.create.append({k: v for k, v in doc.items() if v is not None})
            continue
        changes = {
            k: doc[k] for k in ("status", "working_hours", "in_time", "out_time")
            if _norm(k, doc[k]) != _norm(k, cur.get(k))
        }
        if not changes:
            plan.unchanged += 1
        elif int(cur.get("docstatus", 0)) == 1:
            plan.locked.append(cur["name"])
        else:
            plan.update.append((cur["name"], changes, doc))
    return plan
