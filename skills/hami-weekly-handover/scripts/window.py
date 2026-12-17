"""Reporting windows, independent of the manual invocation time."""
import argparse
import json
from datetime import date, datetime, time, timedelta, timezone

CST = timezone(timedelta(hours=8), 'Asia/Shanghai')


def resolve_window(end_date, *, now=None, allow_future=False):
    day = date.fromisoformat(end_date)
    if day.isoformat() != end_date or day.weekday() != 4:
        raise ValueError('End must be a Friday in YYYY-MM-DD format')
    end = datetime.combine(day, time(12), CST)
    start = end - timedelta(days=7)
    if end_date == '2026-12-18':
        start = start.replace(hour=15)
    if not allow_future and end > (now or datetime.now(timezone.utc)):
        raise ValueError('Window has not ended; preview the window or choose an explicit past Friday')
    return start, end


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', required=True)
    args = ap.parse_args()
    start, end = resolve_window(args.end, allow_future=True)
    print(json.dumps({'start': start.isoformat(), 'end_exclusive': end.isoformat(),
                      'hours': (end-start).total_seconds()/3600,
                      'comparison': 'transition: unequal windows' if args.end == '2026-12-18' else 'check baseline window'}, indent=2))
