"""Build the daily browser report and email from a read-only tracker export."""

import argparse
import csv
import datetime as dt
import os
import re
from dataclasses import dataclass
from pathlib import Path

from report_mail import send_report
from report_schedule import TZ, cutoff_on, latest_cutoff
from report_view import Counts, browser_page, email_body

REQUIRED = {
    "Timestamp Issues Raised", "Clients", "Vehicle Number", "Sub-request",
    "Issue Details", "Remarks (Incident Details)", "Resolved Y/N",
    "Date - Current Status", "Incident Type",
}


def parse_timestamp(value, row_number):
    raw = (value or "").replace("\u00a0", " ").strip()
    if not raw:
        return None, False
    formats = (
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S.%f", "%d/%m/%Y %H:%M",
        "%d/%m/%Y, %H:%M:%S", "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y, %I:%M:%S %p",
        "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S.%f", "%m/%d/%Y %H:%M",
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f",
    )
    for fmt in formats:
        try:
            return dt.datetime.strptime(raw, fmt).replace(tzinfo=TZ), True
        except ValueError:
            pass
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.time() == dt.time.min and len(raw) <= 10:
            return parsed.replace(tzinfo=TZ), False
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=TZ)
        else:
            parsed = parsed.astimezone(TZ)
        return parsed, True
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            day = dt.datetime.strptime(raw, fmt).date()
            return dt.datetime.combine(day, dt.time.min, TZ), False
        except ValueError:
            pass
    if any(ch.isdigit() for ch in raw):
        raise SystemExit(f"Unrecognized Timestamp Issues Raised on CSV row {row_number}; refusing to send an incomplete report")
    return None, False


def is_customer_footage(row):
    sub_request = (row.get("Sub-request") or "").strip().casefold()
    searchable = " ".join((row.get(k) or "") for k in ("Sub-request", "Issue Details", "Remarks (Incident Details)")).casefold()
    if "ai camera" in searchable or "ai-camera" in searchable:
        return False
    return any(term in searchable for term in ("footage", "video request", "customer request", "requested video")) or sub_request in {"footage", "video", "customer footage"}


@dataclass
class Issue:
    raised: dt.datetime
    vehicle: str
    priority: str
    request: str
    details: str
    remarks: str
    status: str
    resolution: str

    @property
    def state(self):
        return {"yes": "completed", "no": "pending"}.get(self.resolution.casefold(), "other")

    @property
    def label(self):
        return self.resolution if self.state == "other" else self.state.title()


@dataclass
class Client:
    name: str
    issues: list[Issue]


def read_requests(source, start, end):
    clients = {}
    date_only = 0
    with source.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED.difference(reader.fieldnames or [])
        if missing:
            raise SystemExit("Missing tracker columns: " + ", ".join(sorted(missing)))
        for number, row in enumerate(reader, start=2):
            raised, timed = parse_timestamp(row["Timestamp Issues Raised"], number)
            if raised is None:
                continue
            if not timed:
                if start.date() <= raised.date() <= end.date():
                    date_only += 1
                continue
            if not start <= raised < end or not is_customer_footage(row):
                continue

            name = " ".join((row["Clients"] or "").split()) or "Client not stated"
            # CF-Mumbai, cf-mumbai and CF - Mumbai belong to the same client.
            name = re.sub(r"\s*-\s*", "-", name)
            client = clients.setdefault(name.casefold(), Client(name, []))
            incident = (row["Incident Type"] or "").strip()
            client.issues.append(Issue(
                raised=raised,
                vehicle=(row["Vehicle Number"] or "").strip() or "Vehicle not stated",
                priority="Critical" if incident.casefold() == "critical" else incident or "Unspecified",
                request=(row["Sub-request"] or "").strip() or "Customer footage request",
                details=(row["Issue Details"] or "").strip(),
                remarks=(row["Remarks (Incident Details)"] or "").strip(),
                status=(row["Date - Current Status"] or "").strip() or "No update recorded",
                resolution=(row["Resolved Y/N"] or "").strip() or "Not stated",
            ))

    for client in clients.values():
        client.issues.sort(key=lambda i: (
            i.priority != "Critical", i.state != "pending", -i.raised.timestamp(), i.vehicle,
        ))
    return [clients[key] for key in sorted(clients)], date_only


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Build the HTML without sending email")
    args = parser.parse_args()
    now = dt.datetime.now(TZ)
    date = os.getenv("REPORT_END_DATE")
    end = cutoff_on(dt.date.fromisoformat(date)) if date else latest_cutoff(now)
    if end > now:
        raise SystemExit("The selected reporting window has not closed yet.")
    start = end - dt.timedelta(days=1)
    clients, skipped = read_requests(Path(os.getenv("ISSUES_CSV", "issues.csv")), start, end)
    output = Path(os.getenv("REPORT_HTML", "daily-report.html"))
    counts = Counts(issue for client in clients for issue in client.issues)
    page = browser_page(clients, start, end, skipped, counts)
    output.write_text(page, encoding="utf-8")
    print(f"Built report ending {end.isoformat()} with {counts.total} requests for {len(clients)} clients.")
    if args.preview:
        return

    subject = f"Cautio customer footage report | {start:%d %b} 9 PM–{end:%d %b} 9 PM IST"
    summary = (
        f"{counts.total} requests across {len(clients)} clients. {counts.completed} completed, "
        f"{counts.pending} pending, {counts.other} other. {counts.critical} critical. "
        "Open daily-report.html in a browser to search and filter requests."
    )
    send_report(subject, summary, email_body(clients, start, end, skipped, counts), attachment=page)


if __name__ == "__main__":
    main()
