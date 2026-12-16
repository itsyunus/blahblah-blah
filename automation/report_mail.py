"""Email a single combined report to the configured internal recipients."""

import os
import smtplib
import ssl
from email.errors import MessageError
from email.headerregistry import HeaderRegistry
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path


def _address(name):
    """Accept one mailbox per secret, including an optional display name."""
    try:
        value = os.environ[name].strip()
        if "\r" in value or "\n" in value:
            raise ValueError
        header = HeaderRegistry()("To", value)
        if header.defects or len(header.addresses) != 1 or header.groups[0].display_name:
            raise ValueError
        address = header.addresses[0]
        if not address.username or not address.domain:
            raise ValueError
        return address
    except (ValueError, MessageError, IndexError):
        raise SystemExit(f"{name} must contain one valid email address.") from None


def send_report(subject, summary, document, attachment=None):
    """Send an email-safe body and a standalone HTML file for the browser."""
    required = ("REPORT_TO", "MAIL_HOST", "MAIL_PORT", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_FROM")
    missing = [key for key in required if not os.getenv(key, "").strip()]
    if missing:
        raise SystemExit("Missing email settings: " + ", ".join(missing))
    try:
        port = int(os.environ["MAIL_PORT"])
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise SystemExit("MAIL_PORT must be a valid port number.") from None

    sender = _address("MAIL_FROM")
    primary = _address("REPORT_TO")
    recipients = [primary.addr_spec]
    if os.getenv("REPORT_TO_2", "").strip():
        extra = _address("REPORT_TO_2")
        if extra.addr_spec.casefold() != primary.addr_spec.casefold():
            recipients.append(extra.addr_spec)

    message = EmailMessage()
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=sender.domain)
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = primary if len(recipients) == 1 else "undisclosed-recipients:;"
    message.set_content(summary, cte="quoted-printable")
    message.add_alternative(document, subtype="html", cte="quoted-printable")
    browser_report = document if attachment is None else attachment
    message.add_attachment(
        browser_report.encode("utf-8"), maintype="text", subtype="html",
        params={"charset": "utf-8"}, filename="daily-report.html",
    )

    try:
        with smtplib.SMTP(os.environ["MAIL_HOST"], port, timeout=30) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(os.environ["MAIL_USERNAME"], os.environ["MAIL_PASSWORD"])
            refused = server.send_message(message, from_addr=sender.addr_spec, to_addrs=recipients)
            # send_message returns only if at least one recipient was accepted.
            # Record this before QUIT, including partial acceptance, to avoid repeat sends.
            if sent_file := os.getenv("REPORT_SENT_FILE"):
                Path(sent_file).write_text("submitted\n", encoding="ascii")
    except (OSError, ValueError) as error:
        # The SMTP server's error text can contain addresses or other private data.
        raise SystemExit(f"Email submission failed ({type(error).__name__}).") from None
    if refused:
        raise SystemExit(
            f"SMTP refused {len(refused)} of {len(recipients)} recipients. "
            "Resending the report may duplicate delivery for accepted recipients."
        )
    print(f"SMTP accepted the report for {len(recipients)} recipient(s).")
