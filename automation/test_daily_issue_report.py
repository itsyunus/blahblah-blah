import csv
import datetime as dt
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from daily_issue_report import REQUIRED, main, read_requests
from report_schedule import cutoff_on
from report_view import Counts, browser_page, email_body


END = cutoff_on(dt.date(2025, 1, 1))
START = END - dt.timedelta(days=1)


def row(client="CF-Mumbai", vehicle="A1", raised="01/01/2025 20:30", incident="Normal",
        resolved="Yes", request="Customer request for video"):
    return {
        "Clients": client, "Timestamp Issues Raised": raised, "Vehicle Number": vehicle,
        "Sub-request": request, "Incident Type": incident, "Resolved Y/N": resolved,
    }


class DailyReportTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.csv = self.folder / "issues.csv"
        self.page = self.folder / "browser.html"

    def report(self, *rows):
        with self.csv.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=sorted(REQUIRED))
            writer.writeheader()
            writer.writerows(rows)
        clients, skipped = read_requests(self.csv, START, END)
        counts = Counts(issue for client in clients for issue in client.issues)
        return clients, START, END, skipped, counts

    def test_group_by_client_before_priority_or_status(self):
        data = self.report(
            row(vehicle="DONE-1"), row("Zen Transport", "ZEN-2", incident="Critical"),
            row(" cf-MUMBAI ", "OPEN-3", resolved="no"), row("Alpha", "ALPHA-4"),
            row("CF - Mumbai", "URGENT-5", incident="CRITICAL"),
        )
        clients, _, _, _, counts = data
        self.assertEqual([client.name for client in clients], ["Alpha", "CF-Mumbai", "Zen Transport"])
        self.assertEqual(counts.critical, 2)
        self.assertEqual(counts.rate, 80)
        for renderer in (browser_page, email_body):
            output = renderer(*data)
            order = ["ALPHA-4", "URGENT-5", "OPEN-3", "DONE-1", "ZEN-2"]
            self.assertEqual(sorted(order, key=output.index), order)
            for vehicle in order:
                self.assertEqual(output.count(vehicle), 1)
        self.assertIn("3 requests", browser_page(*data))
        self.assertNotIn("<script", email_body(*data))

    def test_half_open_window_timezone_and_exclusions(self):
        data = self.report(
            row(raised="2024-12-31T15:30:00Z"), row(raised="01/01/2025 20:59:59"),
            row(raised="31/12/2024 20:59:59"), row(raised="2025-01-01T15:30:00Z"),
            row(raised="01/01/2025"), row(raised=""), row(request="GPS Antenna"),
            row(request="AI-camera footage"), row(request="AI camera video request"),
        )
        self.assertEqual(data[-1].total, 2)
        self.assertEqual(data[-2], 1)
        for renderer in (browser_page, email_body):
            self.assertIn("date but no time", renderer(*data))

    def test_empty_report(self):
        data = self.report()
        self.assertEqual(data[-1].rate, 0)
        for renderer in (browser_page, email_body):
            self.assertIn("No customer footage requests", renderer(*data))

    def test_escaped_text_and_other_resolution(self):
        data = self.report({
            **row("A & B", resolved="Not required"),
            "Issue Details": '<script>alert("x")</script>',
            "Remarks (Incident Details)": '<img src="test">',
            "Date - Current Status": "One < two",
        })
        self.assertEqual(data[-1].other, 1)
        for renderer in (browser_page, email_body):
            output = renderer(*data)
            self.assertNotIn("<script>alert", output)
            self.assertNotIn("<img", output)
            self.assertIn("A &amp; B", output)
            self.assertIn("One &lt; two", output)
            self.assertIn("Not required", output)

    def test_bad_source_is_rejected(self):
        with self.assertRaisesRegex(SystemExit, "row 2"):
            self.report(row(raised="2025-15-41"))
        self.csv.write_text("Unexpected,columns\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "Missing tracker columns"):
            read_requests(self.csv, START, END)

    @patch("daily_issue_report.send_report")
    def test_preview_and_email_use_identical_closed_window(self, send):
        self.report(row())
        with patch.dict(os.environ, {
            "ISSUES_CSV": str(self.csv), "REPORT_HTML": str(self.page),
            "REPORT_END_DATE": "2025-01-01",
        }, clear=True):
            with patch("sys.argv", ["report", "--preview"]):
                main()
            send.assert_not_called()
            document = self.page.read_text(encoding="utf-8")
            self.assertIn("CF-Mumbai", document)
            with patch("sys.argv", ["report"]):
                main()
                send.assert_called_once()
                self.assertEqual(send.call_args.kwargs["attachment"], document)
                self.assertIn("CF-Mumbai", send.call_args.args[2])
                os.environ["REPORT_END_DATE"] = "2099-01-01"
                with self.assertRaisesRegex(SystemExit, "not closed"):
                    main()
                send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
