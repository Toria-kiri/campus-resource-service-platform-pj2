"""One SMTP handoff per D18 event. No mail credentials or diagnostics in receipts."""

import os
import smtplib
import ssl
from contextlib import closing
from dataclasses import dataclass, field
from email.message import EmailMessage

from .identity_api import checked_email


@dataclass(frozen=True)
class Mailbox:
    host: str
    port: int
    sender: str
    username: str
    password: str = field(repr=False)
    local_test: bool = False


def configured_mailbox(environment):
    host = os.getenv("D_SMTP_HOST", "").strip()
    local_test = environment == "test"
    username = os.getenv("D_SMTP_USERNAME", "")
    password = os.getenv("D_SMTP_PASSWORD", "")
    if local_test:
        # Even when a developer has exported real SMTP settings, tests stay local.
        if host != "127.0.0.1" or username or password:
            return None
    elif not host or bool(username) != bool(password):
        return None
    try:
        sender = checked_email(os.getenv("D_SMTP_FROM", ""))
        port = int(os.getenv("D_SMTP_PORT", "465"))
    except ValueError:
        return None
    if 1 <= port <= 65535:
        return Mailbox(host, port, sender, username, password, local_test)
    return None


def deliver(config, recipient, title, content):
    sending = False
    try:
        message = EmailMessage()
        message["From"] = config.sender
        message["To"] = checked_email(recipient)
        message["Subject"] = title
        message.set_content(content)
        if config.local_test:
            smtp = smtplib.SMTP(config.host, config.port, timeout=5)
        else:
            smtp = smtplib.SMTP_SSL(
                config.host,
                config.port,
                timeout=5,
                context=ssl.create_default_context(),
            )
        with closing(smtp):
            if config.username:
                smtp.login(config.username, config.password)
            sending = True
            smtp.send_message(message, from_addr=config.sender, to_addrs=[recipient])
            return "ACCEPTED"
    except (
        smtplib.SMTPResponseException,
        smtplib.SMTPRecipientsRefused,
        smtplib.SMTPNotSupportedError,
        ValueError,
    ):
        return "FAILED"
    except OSError:
        # A dropped connection during DATA may hide an actual acceptance.
        return "DELIVERY_UNKNOWN" if sending else "FAILED"
