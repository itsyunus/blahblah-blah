import os
import smtplib
import ssl
import tempfile
from pathlib import Path
import unittest
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

from report_mail import send_report


SETTINGS = {
    "MAIL_HOST": "smtp.example.org",
    "MAIL_PORT": "587",
    "MAIL_USERNAME": "reporter",
    "MAIL_PASSWORD": "test-password",
    "MAIL_FROM": "Reporter <reports@example.org>",
    "REPORT_TO": "primary@example.org",
}
BODY = "<html>Today's requests – 3</html>"


class ReportMailTest(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, SETTINGS, clear=True)
        settings.start()
        self.addCleanup(settings.stop)
        smtp = patch("report_mail.smtplib.SMTP", autospec=True)
        self.smtp = smtp.start()
        self.addCleanup(smtp.stop)
        self.server = self.smtp.return_value.__enter__.return_value
        self.server.send_message.return_value = {}

    def send_and_read(self, attachment=None):
        send_report("Daily report", "Summary", BODY, attachment=attachment)
        self.server.send_message.assert_called_once()
        args, kwargs = self.server.send_message.call_args
        message = BytesParser(policy=policy.default).parsebytes(args[0].as_bytes())
        self.assertEqual(kwargs["from_addr"], "reports@example.org")
        return message, kwargs["to_addrs"]

    def test_single_recipient_and_fallback_attachment(self):
        message, recipients = self.send_and_read()
        self.assertEqual(recipients, [SETTINGS["REPORT_TO"]])
        self.assertEqual(message["To"], SETTINGS["REPORT_TO"])
        self.assertEqual(message["From"], SETTINGS["MAIL_FROM"])
        self.smtp.assert_called_once_with("smtp.example.org", 587, timeout=30)
        context = self.server.starttls.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.server.login.assert_called_once_with("reporter", "test-password")
        attachment, = message.iter_attachments()
        self.assertEqual(attachment.get_content(), BODY)

    def test_two_private_recipients_and_distinct_browser_report(self):
        extra = "extra@example.org"
        os.environ["REPORT_TO_2"] = extra
        browser = "<html>3 requests<script>filterRows()</script></html>"
        message, recipients = self.send_and_read(browser)
        self.assertEqual(recipients, [SETTINGS["REPORT_TO"], extra])
        for address in recipients:
            self.assertNotIn(address, message.as_string())
        self.assertEqual(message.get_body(("plain",)).get_content().strip(), "Summary")
        self.assertEqual(message.get_body(("html",)).get_content().strip(), BODY)
        attachment, = message.iter_attachments()
        self.assertEqual(attachment.get_filename(), "daily-report.html")
        self.assertEqual(attachment.get_content_type(), "text/html")
        self.assertEqual(attachment.get_content(), browser)

    def test_duplicate_address_is_sent_once(self):
        os.environ["REPORT_TO_2"] = "Also Primary <PRIMARY@example.org>"
        _, recipients = self.send_and_read()
        self.assertEqual(recipients, [SETTINGS["REPORT_TO"]])

    def test_bad_secrets_fail_before_connecting_without_echoing_values(self):
        for key, value in [
            ("MAIL_FROM", "no-domain"),
            ("REPORT_TO", ""),
            ("REPORT_TO_2", "foo@example.org, extra@example.org"),
            ("REPORT_TO_2", "foo@example.org\r\nBcc: leak@example.org"),
            ("REPORT_TO_2", "bad@"),
            ("MAIL_PORT", "100000"),
        ]:
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaisesRegex(SystemExit, key) as error:
                    send_report("Daily report", "Summary", BODY)
                if value:
                    self.assertNotIn(value, str(error.exception))
                self.smtp.assert_not_called()

    def test_submission_flag_includes_partial_acceptance(self):
        os.environ["REPORT_TO_2"] = "extra@example.org"
        folder = self.enterContext(tempfile.TemporaryDirectory())
        flag = Path(folder) / "submitted.txt"
        os.environ["REPORT_SENT_FILE"] = str(flag)
        refused = {"extra@example.org": (550, b"Mailbox unavailable")}
        self.server.send_message.side_effect = [
            smtplib.SMTPRecipientsRefused(refused), refused, {},
        ]
        with self.assertRaisesRegex(SystemExit, "SMTPRecipientsRefused"):
            send_report("Daily report", "Summary", BODY)
        self.assertFalse(flag.exists())
        with self.assertRaisesRegex(SystemExit, "1 of 2"):
            send_report("Daily report", "Summary", BODY)
        self.assertEqual(flag.read_text(), "submitted\n")
        flag.unlink()
        send_report("Daily report", "Summary", BODY)
        self.assertEqual(flag.read_text(), "submitted\n")

    def test_refusals_are_reported_without_addresses_or_retries(self):
        os.environ["REPORT_TO_2"] = "extra@example.org"
        refused = {"extra@example.org": (550, b"Mailbox unavailable")}
        for response, reason in [
            (refused, "1 of 2"),
            (smtplib.SMTPRecipientsRefused(refused), "SMTPRecipientsRefused"),
        ]:
            with self.subTest(reason=reason):
                self.server.send_message.reset_mock()
                self.server.send_message.side_effect = [response]
                with self.assertRaisesRegex(SystemExit, reason) as error:
                    send_report("Daily report", "Summary", BODY)
                self.assertNotIn("extra@example.org", str(error.exception))
                self.server.send_message.assert_called_once()


if __name__ == "__main__":
    unittest.main()
