import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from uuid import uuid4

from app.core.config import settings
from app.services.outreach.email.base import SendResult


class MockEmailSender:
    def send(self, account, recipient, subject, body, in_reply_to=None, references=None):
        message_id = make_msgid(domain="mock.local")
        return SendResult(f"mock-{uuid4()}", message_id, datetime.now(timezone.utc))


class SMTPEmailSender:
    def send(self, account, recipient, subject, body, in_reply_to=None, references=None):
        password = os.getenv(account.smtp_password_env_key)
        if not password:
            raise RuntimeError("SMTP Secret 环境变量未配置")
        message = EmailMessage()
        message["From"] = formataddr((account.display_name or "", account.email_address))
        message["To"] = recipient
        message["Subject"] = subject
        message["Message-ID"] = make_msgid(domain=account.email_address.rsplit("@", 1)[-1])
        if in_reply_to:
            message["In-Reply-To"] = in_reply_to
        if references:
            message["References"] = references
        message.set_content(body)
        client_cls = smtplib.SMTP_SSL if account.smtp_port == 465 else smtplib.SMTP
        with client_cls(account.smtp_host, account.smtp_port, timeout=20) as client:
            if account.smtp_use_tls and account.smtp_port != 465:
                client.starttls()
            client.login(account.smtp_username, password)
            provider_id = client.send_message(message)
        return SendResult(str(provider_id or message["Message-ID"]), message["Message-ID"], datetime.now(timezone.utc))


def get_email_sender():
    provider = settings.outreach_provider.lower()
    if provider == "smtp":
        return SMTPEmailSender()
    if provider == "mock":
        return MockEmailSender()
    raise RuntimeError("不支持的邮件发送 Provider")
