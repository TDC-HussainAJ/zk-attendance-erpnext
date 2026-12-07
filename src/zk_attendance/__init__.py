"""ZKTeco attlog.dat → ERPNext Attendance, with break-aware hour rules."""

__version__ = "0.1.0"

from .parser import ClockCorrection, Punch, parse_file, parse_lines  # noqa: E402,F401
from .rules import DayRecord, Policy, build_records, evaluate_day  # noqa: E402,F401
