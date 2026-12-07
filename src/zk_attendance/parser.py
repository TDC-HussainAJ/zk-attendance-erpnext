"""Parse ZKTeco ``attlog.dat`` exports.

Each line is tab-separated::

    <device user id>\t<YYYY-MM-DD HH:MM:SS>\t<verify>\t<state>\t<workcode>\t...

Only the first two columns are required. The 4th column (index 3) is the
device in/out state (0 = IN, 1 = OUT on most firmware). It is kept as a hint
only: people press the wrong key, so the rules never trust it on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator

TS_FORMAT = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True, order=True)
class Punch:
    timestamp: datetime
    user_id: str
    state: int | None = None


@dataclass(frozen=True)
class ClockCorrection:
    """Shift punches recorded before ``until`` by ``add_minutes``.

    Useful when the device clock was wrong for a period and fixed later.
    """

    until: datetime
    add_minutes: int


def parse_lines(lines: Iterable[str], corrections: Iterable[ClockCorrection] = ()) -> Iterator[Punch]:
    corrections = list(corrections)
    for lineno, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) < 2:
            raise ValueError(f"line {lineno}: expected at least 2 tab-separated columns: {raw!r}")
        user_id = cols[0]
        try:
            ts = datetime.strptime(cols[1], TS_FORMAT)
        except ValueError as exc:
            raise ValueError(f"line {lineno}: bad timestamp {cols[1]!r}") from exc
        state = None
        if len(cols) > 3 and cols[3].lstrip("-").isdigit():
            state = int(cols[3])
        for c in corrections:
            if ts < c.until:
                ts = ts + timedelta(minutes=c.add_minutes)
        yield Punch(ts, user_id, state)


def parse_file(path: str | Path, corrections: Iterable[ClockCorrection] = ()) -> list[Punch]:
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        return sorted(parse_lines(fh, corrections))
