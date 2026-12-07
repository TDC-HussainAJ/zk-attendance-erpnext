"""Load the TOML config: device-ID mapping, policy and clock corrections."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path

from .parser import ClockCorrection
from .rules import Policy


@dataclass
class Config:
    employees: dict[str, str] = field(default_factory=dict)  # device id -> ERPNext Employee
    skip: set[str] = field(default_factory=set)
    policy: Policy = field(default_factory=Policy)
    corrections: list[ClockCorrection] = field(default_factory=list)
    erpnext_url: str | None = None


def _t(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def load_config(path: str | Path) -> Config:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    pol = data.get("policy", {})
    policy = Policy(
        dedupe_minutes=pol.get("dedupe_minutes", 3),
        break_min_minutes=pol.get("break_min_minutes", 20),
        break_max_minutes=pol.get("break_max_minutes", 120),
        break_window_start=_t(pol.get("break_window_start", "12:00")),
        break_window_end=_t(pol.get("break_window_end", "15:30")),
        evening_cutoff=_t(pol.get("evening_cutoff", "15:00")),
        half_day_below_hours=float(pol.get("half_day_below_hours", 4)),
    )
    corrections = [
        ClockCorrection(datetime.fromisoformat(c["until"]), int(c["add_minutes"]))
        for c in data.get("clock_corrections", [])
    ]
    return Config(
        employees={str(k): v for k, v in data.get("employees", {}).items()},
        skip={str(s) for s in data.get("skip", [])},
        policy=policy,
        corrections=corrections,
        erpnext_url=data.get("erpnext", {}).get("url"),
    )
