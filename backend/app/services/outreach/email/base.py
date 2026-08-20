from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass
class SendResult:
    provider_message_id: str
    message_id: str
    sent_at: datetime


@dataclass
class InboundEmail:
    message_id: str
    sender: str
    subject: str
    body: str
    received_at: datetime
    in_reply_to: str | None = None
    references: str | None = None


class EmailSender(Protocol):
    def send(self, account, recipient: str, subject: str, body: str,
             in_reply_to: str | None = None, references: str | None = None) -> SendResult: ...
