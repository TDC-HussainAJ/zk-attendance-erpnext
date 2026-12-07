from datetime import date, datetime, time
from pathlib import Path

from zk_attendance import ClockCorrection, build_records, evaluate_day, parse_file, parse_lines
from zk_attendance.config import load_config
from zk_attendance.erpnext import plan_sync, to_doc
from zk_attendance.parser import Punch

ROOT = Path(__file__).resolve().parents[1]
D = date(2026, 3, 1)


def P(hhmm, state=None, uid="1", day=D):
    h, m = map(int, hhmm.split(":"))
    return Punch(datetime.combine(day, time(h, m)), uid, state)


def test_clean_four_punch_day_is_net_hours():
    r = evaluate_day("1", D, [P("08:00", 0), P("12:30", 1), P("13:30", 0), P("17:00", 1)])
    assert r.working_hours == 8.0
    assert r.break_minutes == 60
    assert r.flag == "4-punch ✓ net hours"
    assert r.status == "Present"


def test_double_tap_is_deduped_but_counted_raw():
    r = evaluate_day("1", D, [P("08:00"), P("08:01"), P("12:30"), P("13:30"), P("17:00")])
    assert r.punches == 4 and r.raw_punches == 5
    assert r.working_hours == 8.0


def test_gap_ending_at_evening_checkout_is_not_a_break():
    # 14:00 -> 15:10 looks like a break, but 15:10 is the last punch (evening out)
    r = evaluate_day("1", D, [P("08:00"), P("14:00"), P("15:10")])
    assert r.flag == "3 punches — gross hours"
    assert r.working_hours == 7.17


def test_missing_evening_checkout_counts_morning_only():
    r = evaluate_day("1", D, [P("08:00", 0), P("12:10", 1), P("13:05", 0)])
    assert r.flag == "no evening check-out — morning hours only"
    assert r.out_time is None
    assert r.working_hours == 4.17


def test_two_punches_gross():
    r = evaluate_day("1", D, [P("08:15"), P("17:45")])
    assert r.flag == "no break punched — gross hours"
    assert r.working_hours == 9.5


def test_device_states_pick_the_right_break():
    # two candidate gaps; the shorter one is confirmed by OUT -> IN states
    ps = [P("08:00", 0), P("12:00", 0), P("13:40", 0), P("14:00", 1), P("14:30", 0), P("17:00", 1)]
    r = evaluate_day("1", D, ps)
    assert r.break_minutes == 30


def test_single_evening_punch_goes_in_out_column():
    r = evaluate_day("1", D, [P("18:28", 1)])
    assert r.in_time is None and r.out_time.hour == 18
    assert r.flag == "evening punch only — morning in missing"


def test_single_morning_punch():
    r = evaluate_day("1", D, [P("07:30")])
    assert r.in_time.hour == 7 and r.out_time is None
    assert r.working_hours == 0 and r.status == "Present"


def test_short_day_is_half_day():
    r = evaluate_day("1", D, [P("08:01"), P("09:30")])
    assert r.status == "Half Day"
    assert r.flag == "last punch 09:30 — no evening check-out"


def test_clock_correction():
    lines = ["1\t2026-01-10 04:00:00\t1\t0", "1\t2026-02-10 08:00:00\t1\t0"]
    ps = list(parse_lines(lines, [ClockCorrection(datetime(2026, 1, 15), 240)]))
    assert ps[0].timestamp.hour == 8 and ps[1].timestamp.hour == 8


def test_sample_file_end_to_end():
    cfg = load_config(ROOT / "examples" / "config.example.toml")
    recs = build_records(parse_file(ROOT / "examples" / "sample_attlog.dat"), cfg.policy)
    assert len(recs) == 7
    by = {(r.user_id, r.day.day): r for r in recs}
    assert by[("101", 1)].working_hours == 8.07  # 07:58:12-17:02:10 minus 59m39s break
    assert by[("102", 2)].flag == "4-punch ✓ net hours"


def test_plan_sync_create_update_skip_locked():
    recs = build_records([P("08:00", uid="1"), P("17:00", uid="1"),
                          P("08:00", uid="2"), P("16:00", uid="2"),
                          P("08:00", uid="3"), P("17:00", uid="3"),
                          P("08:00", uid="4"), P("17:00", uid="4")])
    emp = {"1": "E1", "2": "E2", "3": "E3", "4": "E4"}
    docs = [to_doc(r, emp[r.user_id]) for r in recs]
    existing = [
        {"name": "A-2", "employee": "E2", "attendance_date": "2026-03-01", "status": "Present",
         "working_hours": 8.0, "in_time": "2026-03-01 08:00:00", "out_time": "2026-03-01 16:00:00", "docstatus": 0},
        {"name": "A-3", "employee": "E3", "attendance_date": "2026-03-01", "status": "Present",
         "working_hours": 5.0, "in_time": "2026-03-01 08:00:00", "out_time": None, "docstatus": 0},
        {"name": "A-4", "employee": "E4", "attendance_date": "2026-03-01", "status": "Present",
         "working_hours": 4.0, "in_time": "2026-03-01 08:00:00", "out_time": None, "docstatus": 1},
    ]
    plan = plan_sync(docs, existing)
    assert [d["employee"] for d in plan.create] == ["E1"]
    assert plan.unchanged == 1
    assert plan.update[0][0] == "A-3" and set(plan.update[0][1]) == {"working_hours", "out_time"}
    assert plan.locked == ["A-4"]
