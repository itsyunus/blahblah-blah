# Cautio daily footage report

GitHub Actions reads the existing view-only Issues – Realtime CSV. The report covers the 24 hours from 9 PM IST on the previous day (inclusive) to 9 PM IST on the report date (exclusive). Only customer footage requests are included. AI camera issues are excluded. Rows with dates but no times are counted separately because they cannot be assigned to a window reliably.

Each email includes the full grouped report and a self-contained **daily-report.html** attachment. Download the attachment and open it in a browser on a laptop. Select a client, search by vehicle or issue, filter by status and priority, or print the visible requests. Summary totals always describe the full day. Section counts reflect the filters. The file works offline.

Clients appear alphabetically. Differences in case, extra whitespace and spaces around hyphens are ignored. Each client has one section, with critical issues first. Within each priority group, pending issues appear first, then the newest requests. A resolution other than Yes or No keeps its original label and counts as Other.

## Mail settings

Set these repository secrets under **Settings → Secrets and variables → Actions**.

| Secret | Value |
| --- | --- |
| REPORT_TO | One approved internal recipient |
| REPORT_TO_2 | Optional second internal recipient |
| MAIL_FROM | Sender address authorized by the SMTP account |
| MAIL_HOST | SMTP server hostname |
| MAIL_PORT | STARTTLS submission port, usually 587 |
| MAIL_USERNAME | SMTP account username |
| MAIL_PASSWORD | SMTP app password or credential |

The combined report contains multiple clients’ data. Both recipients must be authorized to see it. With two distinct addresses, the SMTP envelope includes both and the visible To header hides their addresses. Duplicate addresses are sent only once. Remove REPORT_TO_2 to return to single-recipient delivery.

The source CSV URL in the public workflow is link-accessible. The job does not modify the tracker or publish its rows or reports. Use a private sheet and authenticated read-only export if link access is unsuitable.

## Cloud delivery

The workflow runs on GitHub-hosted runners. No personal computer needs to be online. An hourly check at minute 17 UTC normally reaches the runner at minute 47 IST. The actual clock in Asia/Kolkata determines what happens.

- From 7:50 PM until 9 PM, the first eligible run waits until the cutoff before downloading the sheet.
- From 9 PM until 9 AM the next day, a late run can deliver the same closed window if it was missed.
- At other times, scheduled checks exit without downloading the sheet or sending mail.

GitHub serializes the workflow. After SMTP accepts any delivery, the job uploads a small **fleet-report-sent-YYYY-MM-DD** artifact containing only a submission flag. Later checks skip that date. The flag expires after three days. A failed marker lookup stops delivery. A partial refusal fails the job and records the flag to avoid resending to an accepted recipient. Check the mail provider before retrying if a run stops between SMTP acceptance and flag upload.

The target is submission just after the 9 PM cutoff. GitHub may [delay or drop scheduled runs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) or disable scheduling after 60 days without activity in a public repository. Sheet downloads and email providers also affect arrival time.

## Verification

Under **Actions → Daily fleet issue report → Run workflow**, keep the preview box checked to build the latest closed report without mail credentials. The preview logs aggregate counts only. Unchecking the box requests delivery of the most recently closed window, subject to the same duplicate check.

For a local preview with a tracker export, run these commands from the repository root using Python 3.12. Replace the paths with your private input and output locations. Set REPORT_END_DATE to YYYY-MM-DD to preview a specific past cutoff.

```sh
ISSUES_CSV=/path/to/issues.csv REPORT_HTML=/path/to/report.html python3 automation/daily_issue_report.py --preview
python3 -B -m unittest discover -s automation -v
```
