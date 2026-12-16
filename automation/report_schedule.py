"""Choose the report window from the runner's actual start time in India."""

import datetime as dt
import json
import os
import subprocess
import time
from zoneinfo import ZoneInfo


TZ = ZoneInfo("Asia/Kolkata")


def cutoff_on(date):
    return dt.datetime.combine(date, dt.time(21), TZ)


def latest_cutoff(now):
    today = cutoff_on(now.astimezone(TZ).date())
    return today if now >= today else today - dt.timedelta(days=1)


def scheduled_cutoff(now):
    """An early check can wait. Delayed checks can catch up until 9 AM IST."""
    today = cutoff_on(now.astimezone(TZ).date())
    if now >= today - dt.timedelta(minutes=70):
        return today
    if now < today - dt.timedelta(hours=12):
        return today - dt.timedelta(days=1)
    return None


def already_sent(marker):
    """The API filters by exact name. Errors must abort rather than permit a resend."""
    repo = os.environ["GITHUB_REPOSITORY"]
    result = subprocess.check_output(
        ["gh", "api", f"repos/{repo}/actions/artifacts?name={marker}"],
        timeout=30,
    )
    return json.loads(result)["total_count"] > 0


def main():
    now = dt.datetime.now(TZ)
    scheduled = os.environ["GITHUB_EVENT_NAME"] == "schedule"
    end = scheduled_cutoff(now) if scheduled else latest_cutoff(now)
    if end is None:
        print("Outside the automatic delivery window.")
        return

    date = end.date().isoformat()
    marker = f"fleet-report-sent-{date}"
    if os.environ["PREVIEW_ONLY"].lower() != "true" and already_sent(marker):
        print(f"SMTP submission already recorded for {date}.")
        return

    # The workflow concurrency lock covers the check, wait, send and marker upload.
    while (seconds := (end - dt.datetime.now(TZ)).total_seconds()) > 0:
        print(f"Waiting for the {end.isoformat()} cutoff.", flush=True)
        time.sleep(seconds)

    print(f"Report window ending {end.isoformat()}.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"end_date={date}", file=output)
        print(f"marker={marker}", file=output)


if __name__ == "__main__":
    main()
