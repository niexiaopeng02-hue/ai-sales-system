import imaplib
import os
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from app.services.outreach.email.base import InboundEmail


def _text(message):
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in (part.get("Content-Disposition") or ""):
                return part.get_content()
        return ""
    return message.get_content() if message.get_content_type() == "text/plain" else ""


def fetch_inbox(account, limit=50):
    password = os.getenv(account.imap_password_env_key)
    if not password:
        raise RuntimeError("IMAP Secret 环境变量未配置")
    client_cls = imaplib.IMAP4_SSL if account.imap_use_ssl else imaplib.IMAP4
    with client_cls(account.imap_host, account.imap_port) as client:
        client.login(account.imap_username, password)
        client.select("INBOX", readonly=True)
        status, data = client.search(None, "ALL")
        if status != "OK":
            raise RuntimeError("IMAP 收件箱查询失败")
        rows = []
        for uid in data[0].split()[-limit:]:
            status, raw = client.fetch(uid, "(RFC822)")
            if status != "OK" or not raw or not isinstance(raw[0], tuple):
                continue
            message = message_from_bytes(raw[0][1], policy=policy.default)
            date = parsedate_to_datetime(message.get("Date")) if message.get("Date") else datetime.now(timezone.utc)
            rows.append(InboundEmail(
                message_id=message.get("Message-ID") or f"imap-{uid.decode()}",
                sender=parseaddr(message.get("From") or "")[1].lower(),
                subject=str(make_header(decode_header(message.get("Subject") or ""))),
                body=_text(message)[:10000], received_at=date.astimezone(timezone.utc),
                in_reply_to=message.get("In-Reply-To"), references=message.get("References"),
            ))
        return rows
