import datetime as dt
import os
import subprocess
import unittest
from tempfile import NamedTemporaryFile
from unittest.mock import patch

import report_schedule as schedule


END = dt.datetime(2026, 12, 31, 21, tzinfo=schedule.TZ)


class ReportScheduleTest(unittest.TestCase):
    def test_clock_boundaries_and_new_year(self):
        for minutes, target in [
            (-71, None), (-70, END), (-1, END), (0, END), (180, END),
            (719, END), (720, None), (721, None),
        ]:
            with self.subTest(minutes=minutes):
                now = (END + dt.timedelta(minutes=minutes)).astimezone(dt.timezone.utc)
                self.assertEqual(schedule.scheduled_cutoff(now), target)
        self.assertEqual(schedule.latest_cutoff(END), END)
        self.assertEqual(schedule.latest_cutoff(END - dt.timedelta(seconds=1)),
                         END - dt.timedelta(days=1))

    def setUp(self):
        self.lookup = self.enterContext(patch("report_schedule.subprocess.check_output"))
        self.lookup.return_value = b'{"total_count":0}'
        self.sleep = self.enterContext(patch("report_schedule.time.sleep"))
        self.output = self.enterContext(NamedTemporaryFile(mode="r+"))
        self.enterContext(patch.dict(os.environ, {
            "GITHUB_REPOSITORY": "sample/repo",
            "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_OUTPUT": self.output.name,
            "PREVIEW_ONLY": "false",
        }))

    def check_window(self, now):
        with patch("report_schedule.dt.datetime", wraps=dt.datetime) as clock:
            clock.now.side_effect = [now, now, END]
            schedule.main()
        return self.output.read()

    def test_early_runner_waits_before_downloading(self):
        output = self.check_window(END - dt.timedelta(minutes=13))
        self.lookup.assert_called_once_with(
            ["gh", "api", "repos/sample/repo/actions/artifacts?name=fleet-report-sent-2026-12-31"],
            timeout=30,
        )
        self.sleep.assert_called_once_with(780)
        self.assertEqual(output, "end_date=2026-12-31\nmarker=fleet-report-sent-2026-12-31\n")

    def test_late_runner_after_midnight_uses_previous_date_without_waiting(self):
        self.assertIn("end_date=2026-12-31", self.check_window(END + dt.timedelta(hours=5)))
        self.sleep.assert_not_called()

    def test_outside_window_skips_lookup_and_send(self):
        self.assertEqual(self.check_window(END - dt.timedelta(hours=5)), "")
        self.lookup.assert_not_called()

    def test_automatic_and_manual_resends_are_suppressed(self):
        self.lookup.return_value = b'{"total_count":1}'
        for event in ["schedule", "workflow_dispatch"]:
            os.environ["GITHUB_EVENT_NAME"] = event
            self.assertEqual(self.check_window(END), "")
        self.sleep.assert_not_called()

    def test_lookup_failure_stops_delivery(self):
        self.lookup.side_effect = subprocess.CalledProcessError(1, "gh")
        with self.assertRaises(subprocess.CalledProcessError):
            self.check_window(END)
        self.assertEqual(self.output.read(), "")

    def test_preview_uses_latest_closed_window_even_before_cutoff(self):
        os.environ.update(GITHUB_EVENT_NAME="workflow_dispatch", PREVIEW_ONLY="true")
        self.assertIn("end_date=2026-12-30", self.check_window(END - dt.timedelta(minutes=5)))
        self.lookup.assert_not_called()
        self.sleep.assert_not_called()
