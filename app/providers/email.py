import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as SmtpMessage
from typing import Protocol

from fastapi import Depends

from app.core.config import Settings
from app.core.config import get_settings


class EmailDeliveryError(Exception):
    pass


@dataclass(frozen=True)
class EmailMessage:
    recipient: str
    subject: str
    body: str


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None:
        ...


class DevelopmentEmailSender:
    """In-memory delivery for development and tests only."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.messages: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.messages.append(message)


class UnavailableEmailSender:
    def send(self, message: EmailMessage) -> None:
        raise EmailDeliveryError("Email delivery is not configured")


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        if settings.email_smtp_host is None:
            raise EmailDeliveryError("SMTP email delivery is not configured")
        self._settings = settings

    def send(self, message: EmailMessage) -> None:
        settings = self._settings
        smtp_message = SmtpMessage()
        smtp_message["From"] = settings.email_from
        smtp_message["To"] = message.recipient
        smtp_message["Subject"] = message.subject
        smtp_message.set_content(message.body)

        if settings.email_smtp_use_tls:
            smtp = smtplib.SMTP(
                settings.email_smtp_host,
                settings.email_smtp_port,
                timeout=10,
            )
        else:
            smtp = smtplib.SMTP_SSL(
                settings.email_smtp_host,
                settings.email_smtp_port,
                timeout=10,
                context=ssl.create_default_context(),
            )

        with smtp:
            if settings.email_smtp_use_tls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.email_smtp_username:
                password = settings.email_smtp_password
                smtp.login(
                    settings.email_smtp_username,
                    password.get_secret_value() if password else "",
                )
            smtp.send_message(smtp_message)


def get_email_sender(
    settings: Settings = Depends(get_settings),
) -> EmailSender:
    if settings.environment in {"development", "test"}:
        return DevelopmentEmailSender(settings)
    if settings.email_smtp_host:
        return SmtpEmailSender(settings)
    return UnavailableEmailSender()
