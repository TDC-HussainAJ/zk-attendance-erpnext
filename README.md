# zk-attendance-erpnext

Import **ZKTeco fingerprint terminal** exports (`attlog.dat`) into **ERPNext / Frappe HR** Attendance, with working hours that make sense for offices where staff punch a lunch break.

Most ZKTeco → ERPNext integrations push raw check-ins and leave you to sort out double taps, wrong IN/OUT keys and missing punches. This tool works from the USB export instead, turns each person's day into **one Attendance record with net hours**, and tells you *why* each day came out the way it did.

- **No dependencies.** Pure Python 3.11+ standard library.
- **Safe by default.** `sync` is a dry run until you pass `--apply`, only writes **draft** records, and never touches submitted ones.
- **Re-runnable.** Exports are rolling, so the same days come back again and again. The tool diffs against what's already in ERPNext and only creates or updates what changed.
- **Explains every day.** Each record gets a flag such as `4-punch ✓ net hours`, `no evening check-out — morning hours only` or `evening punch only — morning in missing`.

## Install

```bash
pip install git+https://github.com/TDC-HussainAJ/zk-attendance-erpnext
```

## Quick start

```bash
cp examples/config.example.toml config.toml   # map device IDs to Employee IDs

# 1. See what the rules make of your file (no ERPNext needed)
zk-attendance report attlog.dat -c config.toml --csv march.csv

# 2. Dry run against ERPNext
export ERPNEXT_API_KEY=... ERPNEXT_API_SECRET=...
zk-attendance sync attlog.dat -c config.toml --from 2026-03-01 --to 2026-03-31

# 3. Write draft Attendance records, then review and submit them in ERPNext
zk-attendance sync attlog.dat -c config.toml --from 2026-03-01 --to 2026-03-31 --apply
```

Create the API key and secret under **User → Settings → API Access** for a user who can create Attendance.

## How hours are counted

The default policy assumes a four-punch day: **morning in → break out → break in → evening out**.

1. **Double taps are merged.** Punches less than 3 minutes apart count as one. The device IN/OUT states from every tap in the group are kept.
2. **The break is found from the times.** A break is a gap of 20 min to 2 h that starts between 12:00 and 15:29. The device IN/OUT key is only used to choose between candidate gaps, never trusted alone, because people press the wrong key.
3. **The last punch is the evening check-out**, so a gap ending at it is not a break. The exception is when the last punch is before 15:00: then it was the break-in and the evening check-out is missing, so only the morning is counted.
4. **Clean break found:** hours = last − first − break (**net**).
   **No clean break:** hours = last − first (**gross**), flagged.
5. **Single punch:** Present with 0 hours. A morning punch fills *In*, an evening punch fills *Out*, so the record never reads as if someone arrived at 18:28.
6. **Status:** Present at 4 h or more, Half Day below that. The tool never creates Absent records; leave those to your leave and holiday setup.

All thresholds are configurable in `[policy]`. If your device clock was wrong for a period, add a `[[clock_corrections]]` entry and those punches are shifted before anything else runs.

## Example output

| date | in | out | break | punches | hours | status | flag |
|---|---|---|---|---|---|---|---|
| Sun 1 Mar | 07:58 | 17:02 | 59 | 4 (5 raw) | 8.07 | Present | 4-punch ✓ net hours |
| Sun 1 Mar | 08:05 | | 55 | 3 | 4.08 | Present | no evening check-out — morning hours only |
| Sun 1 Mar | | 18:28 | 0 | 1 | 0 | Present | evening punch only — morning in missing |

## The attlog.dat format

Tab-separated, one punch per line:

```
<device user id>  <YYYY-MM-DD HH:MM:SS>  <verify mode>  <state 0=IN 1=OUT>  <work code>  ...
```

Export it from the terminal menu (USB Manager → Download → Attendance Data). Tested with ZKTeco firmware that writes this layout; open an issue with a sample if yours differs.

## Development

```bash
pip install -e '.[test]'
pytest
```

## Background

Built at an engineering consultancy in Saudi Arabia to replace manual attendance spreadsheets, then generalised for any office running ZKTeco terminals with ERPNext. Contributions, especially other shift patterns and firmware samples, are welcome.

## License

MIT
