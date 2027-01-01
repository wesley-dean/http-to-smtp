"""Validate message and attachments; resolve operator-authorized addresses."""
import base64
import binascii
from dataclasses import dataclass, field
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
import re
import unicodedata

from .config import Config, header_text, valid_address


class InvalidMessage(ValueError):
    pass


class AttachmentLimitExceeded(ValueError):
    pass


class RecipientDenied(ValueError):
    pass


# A parameter-free media-type token; no caller-controlled MIME headers.
MEDIA_TYPE = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+/[A-Za-z0-9!#$%&'*+.^_`|~-]+", re.ASCII)


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    content_type: str
    content: bytes = field(repr=False)

    @classmethod
    def from_json(cls, item: object, remaining: int, maximum: int) -> "Attachment":
        required = {"filename", "content_base64"}
        if (not isinstance(item, dict) or not required <= set(item)
                or not set(item) <= required | {"content_type"}
                or not all(isinstance(value, str) for value in item.values())):
            raise InvalidMessage("Invalid attachment structure")

        filename = item["filename"]
        if (not filename or not header_text(filename, 255)
                or len(filename.encode("utf-8")) > 255 or filename != filename.strip()
                or filename in (".", "..") or any(ch in filename for ch in "/\\:")):
            raise InvalidMessage("Invalid attachment filename")
        raw_media_type = item.get("content_type", "application/octet-stream")
        media_type = raw_media_type.lower()
        if (not raw_media_type.isascii() or len(media_type) > 127 or "*" in media_type
                or not MEDIA_TYPE.fullmatch(media_type)
                or media_type.split("/", 1)[0] in {"multipart", "message"}):
            raise InvalidMessage("Invalid attachment media type")

        encoded = item["content_base64"]
        limit = min(remaining, maximum)
        # Reject over-limit encoded input before allocating decoded bytes.
        if len(encoded) > 4 * ((limit + 2) // 3):
            raise AttachmentLimitExceeded("Attachment size limit exceeded")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise InvalidMessage("Invalid Base64 attachment content") from None
        if len(raw) > limit:
            raise AttachmentLimitExceeded("Attachment size limit exceeded")
        # Require canonical standard Base64 (including correct padding).
        if base64.b64encode(raw).decode("ascii") != encoded:
            raise InvalidMessage("Invalid Base64 attachment content")
        return cls(filename, media_type, raw)


@dataclass(frozen=True, slots=True)
class Submission:
    recipient: str
    subject: str
    body: str = field(repr=False)
    attachments: tuple[Attachment, ...] = ()

    @classmethod
    def from_json(cls, data: object, config: Config) -> "Submission":
        required = {"recipient", "subject", "body"}
        if (not isinstance(data, dict) or not required <= set(data)
                or not set(data) <= required | {"attachments"}):
            raise InvalidMessage("Expected recipient, subject, body, and optional attachments")
        if not all(isinstance(data[k], str) for k in required):
            raise InvalidMessage("Recipient, subject and body must be strings")
        recipient, subject, body = (data[k] for k in ("recipient", "subject", "body"))
        if not recipient or not header_text(recipient, 254):
            raise InvalidMessage("Invalid recipient")
        if not subject.strip() or not header_text(subject, config.max_subject_chars):
            raise InvalidMessage("Invalid subject")
        if not body.strip() or len(body) > config.max_body_chars or any(
            unicodedata.category(ch).startswith("C") and ch not in "\r\n\t" for ch in body
        ):
            raise InvalidMessage("Invalid body")

        items = data.get("attachments", [])
        if not isinstance(items, list):
            raise InvalidMessage("Attachments must be an array")
        if len(items) > config.max_attachment_count:
            raise AttachmentLimitExceeded("Attachment count limit exceeded")
        attachments = []
        remaining = config.max_total_attachment_bytes
        for item in items:
            attachment = Attachment.from_json(item, remaining, config.max_attachment_bytes)
            attachments.append(attachment)
            remaining -= len(attachment.content)
        return cls(recipient, subject, body, tuple(attachments))


def resolve_recipient(config: Config, value: str) -> str:
    if value.isascii() and value.lower() in config.recipients:
        return config.recipients[value.lower()]
    if "@" in value:
        if not valid_address(value):
            raise InvalidMessage("Invalid email address")
        if config.allow_explicit and (
            config.allowed_domains is None or value.rsplit("@", 1)[1].lower() in config.allowed_domains
        ):
            return value
    raise RecipientDenied("Recipient is not authorized")


def build_message(config: Config, submission: Submission, recipient: str, request_id: str) -> EmailMessage:
    message = EmailMessage(policy=SMTP)
    message["From"] = Address(display_name=config.from_name, addr_spec=config.from_address)
    message["To"] = Address(addr_spec=recipient)
    if config.reply_to:
        message["Reply-To"] = Address(addr_spec=config.reply_to)
    message["Subject"] = submission.subject
    message["Date"] = formatdate(localtime=False, usegmt=True)
    message["Message-ID"] = f"<{request_id}@{config.from_address.rsplit('@', 1)[1]}>"
    # Encode non-ASCII text without requiring 8BITMIME or SMTPUTF8.
    message.set_content(submission.body, subtype="plain", charset="utf-8", cte="base64")
    for attachment in submission.attachments:
        maintype, subtype = attachment.content_type.split("/", 1)
        message.add_attachment(attachment.content, maintype=maintype, subtype=subtype,
                               filename=attachment.filename, cte="base64",
                               disposition="attachment")
    return message
