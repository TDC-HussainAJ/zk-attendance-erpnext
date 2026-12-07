"""Command line: ``zk-attendance report`` and ``zk-attendance sync``."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date

from . import __version__
from .config import Config, load_config
from .erpnext import ERPNextClient, plan_sync, to_doc
from .parser import parse_file
from .rules import build_records


def _load(args) -> tuple[Config, list]:
    cfg = load_config(args.config) if args.config else Config()
    punches = parse_file(args.attlog, cfg.corrections)
    if args.date_from:
        punches = [p for p in punches if p.timestamp.date() >= args.date_from]
    if args.date_to:
        punches = [p for p in punches if p.timestamp.date() <= args.date_to]
    punches = [p for p in punches if p.user_id not in cfg.skip]
    return cfg, build_records(punches, cfg.policy)


def cmd_report(args) -> int:
    cfg, records = _load(args)
    out = open(args.csv, "w", newline="", encoding="utf-8") if args.csv else sys.stdout
    w = csv.writer(out)
    w.writerow(["device_id", "employee", "date", "weekday", "in", "out", "break_min",
                "punches", "raw_punches", "hours", "status", "flag"])
    for r in records:
        w.writerow([r.user_id, cfg.employees.get(r.user_id, ""), r.day.isoformat(), f"{r.day:%a}",
                    f"{r.in_time:%H:%M}" if r.in_time else "", f"{r.out_time:%H:%M}" if r.out_time else "",
                    r.break_minutes, r.punches, r.raw_punches, r.working_hours, r.status, r.flag])
    if args.csv:
        out.close()
        print(f"Wrote {len(records)} day records to {args.csv}", file=sys.stderr)
    return 0


def cmd_sync(args) -> int:
    cfg, records = _load(args)
    url = args.url or cfg.erpnext_url
    if not url:
        print("No ERPNext URL: pass --url or set [erpnext] url in the config.", file=sys.stderr)
        return 2
    unmapped = sorted({r.user_id for r in records if r.user_id not in cfg.employees}, key=str)
    docs = [to_doc(r, cfg.employees[r.user_id]) for r in records if r.user_id in cfg.employees]
    if not docs:
        print("Nothing to sync (no mapped employees in range).")
        return 0
    client = ERPNextClient(url)
    start = min(d["attendance_date"] for d in docs)
    end = max(d["attendance_date"] for d in docs)
    existing = client.list_attendance(date.fromisoformat(start), date.fromisoformat(end),
                                      sorted(set(cfg.employees.values())))
    plan = plan_sync(docs, existing)

    print(f"Period {start} → {end}: {len(plan.create)} to create, {len(plan.update)} to update, "
          f"{plan.unchanged} unchanged, {len(plan.locked)} submitted records differ (left alone).")
    if unmapped:
        print(f"Unmapped device IDs (not written): {', '.join(unmapped)}")
    for name, changes, _ in plan.update:
        print(f"  update {name}: {changes}")
    for name in plan.locked:
        print(f"  locked {name}: submitted, differs from the device — review by hand")

    if not args.apply:
        print("Dry run. Re-run with --apply to write draft Attendance records.")
        return 0
    for doc in plan.create:
        client.create_attendance(doc)
    for name, changes, _ in plan.update:
        client.update_attendance(name, changes)
    print("Done. New records are drafts: review, then submit in ERPNext.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="zk-attendance", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, helptext in [("report", cmd_report, "compute daily hours and print/write CSV"),
                               ("sync", cmd_sync, "diff against ERPNext Attendance and write drafts")]:
        p = sub.add_parser(name, help=helptext)
        p.add_argument("attlog", help="path to attlog.dat")
        p.add_argument("-c", "--config", help="TOML config (mapping, policy, clock fixes)")
        p.add_argument("--from", dest="date_from", type=date.fromisoformat)
        p.add_argument("--to", dest="date_to", type=date.fromisoformat)
        p.set_defaults(fn=fn)
        if name == "report":
            p.add_argument("--csv", help="write CSV here instead of stdout")
        else:
            p.add_argument("--url", help="ERPNext site URL")
            p.add_argument("--apply", action="store_true", help="actually write (default is a dry run)")
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
