"""Turn raw punches into one attendance record per person per day.

The default policy is a four-punch day::

    morning in -> break out -> break in -> evening out

Hours are *net* (break subtracted) when a clean break can be found, and
*gross* otherwise. Every record carries a human-readable flag so HR can see
why the hours came out the way they did.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Iterable

from .parser import Punch

STATE_IN, STATE_OUT = 0, 1


@dataclass(frozen=True)
class Policy:
    dedupe_minutes: int = 3
    break_min_minutes: int = 20
    break_max_minutes: int = 120
    break_window_start: time = time(12, 0)
    break_window_end: time = time(15, 30)  # exclusive
    evening_cutoff: time = time(15, 0)
    half_day_below_hours: float = 4.0


@dataclass
class Cluster:
    """Punches less than ``dedupe_minutes`` apart, treated as one tap."""

    first: datetime
    last: datetime
    states: set[int] = field(default_factory=set)
    raw_count: int = 1


@dataclass
class DayRecord:
    user_id: str
    day: date
    status: str  # "Present" | "Half Day"
    working_hours: float
    in_time: datetime | None
    out_time: datetime | None
    break_minutes: int
    punches: int  # after dedupe
    raw_punches: int
    flag: str


def cluster_punches(punches: list[Punch], policy: Policy) -> list[Cluster]:
    clusters: list[Cluster] = []
    window = timedelta(minutes=policy.dedupe_minutes)
    for p in sorted(punches):
        if clusters and p.timestamp - clusters[-1].last < window:
            c = clusters[-1]
            c.last = p.timestamp
            c.raw_count += 1
        else:
            c = Cluster(p.timestamp, p.timestamp)
            clusters.append(c)
        if p.state is not None:
            c.states.add(p.state)
    return clusters


def _hours(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 2)


def _status(hours: float, policy: Policy) -> str:
    if hours == 0 or hours >= policy.half_day_below_hours:
        return "Present"
    return "Half Day"


def evaluate_day(user_id: str, day: date, punches: list[Punch], policy: Policy = Policy()) -> DayRecord:
    cl = cluster_punches(punches, policy)
    n = len(cl)
    raw = sum(c.raw_count for c in cl)

    def rec(status, hours, tin, tout, brk, flag):
        return DayRecord(user_id, day, status, hours, tin, tout, brk, n, raw, flag)

    if n == 1:
        t = cl[0].first
        if t.time() < policy.evening_cutoff:
            return rec("Present", 0.0, t, None, 0, "morning punch only — no punch-out")
        return rec("Present", 0.0, None, t, 0, "evening punch only — morning in missing")

    first, last = cl[0].first, cl[-1].first
    last_is_early = last.time() < policy.evening_cutoff

    lo = timedelta(minutes=policy.break_min_minutes)
    hi = timedelta(minutes=policy.break_max_minutes)
    candidates = []
    for i in range(n - 1):
        start, end = cl[i].last, cl[i + 1].first
        gap = end - start
        if not (lo <= gap <= hi):
            continue
        if not (policy.break_window_start <= start.time() < policy.break_window_end):
            continue
        ends_at_last = i + 1 == n - 1
        if ends_at_last and not last_is_early:
            continue  # that last punch is the evening check-out, not a break-in
        agrees = STATE_OUT in cl[i].states and STATE_IN in cl[i + 1].states
        candidates.append((agrees, gap, start, ends_at_last))

    if candidates:
        agrees, gap, start, ends_at_last = max(candidates, key=lambda c: (c[0], c[1]))
        brk = int(gap.total_seconds() // 60)
        if ends_at_last:
            hours = _hours(start - first)
            return rec(_status(hours, policy), hours, first, None, brk,
                       "no evening check-out — morning hours only")
        hours = _hours((last - first) - gap)
        flag = "4-punch ✓ net hours" + (f" ({n} taps)" if n > 4 else "")
        return rec(_status(hours, policy), hours, first, last, brk, flag)

    hours = _hours(last - first)
    if last_is_early:
        flag = f"last punch {last:%H:%M} — no evening check-out"
    elif n == 2:
        flag = "no break punched — gross hours"
    elif n == 3:
        flag = "3 punches — gross hours"
    else:
        flag = f"no clean break — gross ({n} punches)"
    return rec(_status(hours, policy), hours, first, last, 0, flag)


def build_records(punches: Iterable[Punch], policy: Policy = Policy()) -> list[DayRecord]:
    groups: dict[tuple[str, date], list[Punch]] = defaultdict(list)
    for p in punches:
        groups[(p.user_id, p.timestamp.date())].append(p)
    return [evaluate_day(uid, d, ps, policy) for (uid, d), ps in sorted(groups.items())]
