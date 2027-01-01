import unittest

from email_api.message import (
    InvalidMessage, RecipientDenied, Submission, build_message, resolve_recipient,
)
from tests.common import config


class RecipientTests(unittest.TestCase):
    def test_aliases(self):
        for alias in ("wes", "WES", "me"):
            self.assertEqual(resolve_recipient(config(), alias), "wesley.dean@example.com")

    def test_explicit_denied_by_default_even_when_mapped(self):
        with self.assertRaises(RecipientDenied):
            resolve_recipient(config(), "wesley.dean@example.com")

    def test_explicit_allowed(self):
        cfg = config(EMAIL_ALLOW_EXPLICIT_RECIPIENTS="true")
        self.assertEqual(resolve_recipient(cfg, "a@EXAMPLE.com"), "a@EXAMPLE.com")

    def test_domain_exact_match_and_alias_exemption(self):
        cfg = config(EMAIL_ALLOW_EXPLICIT_RECIPIENTS="true", EMAIL_ALLOWED_RECIPIENT_DOMAINS="other.com")
        self.assertEqual(resolve_recipient(cfg, "a@OTHER.COM"), "a@OTHER.COM")
        self.assertEqual(resolve_recipient(cfg, "wes"), "wesley.dean@example.com")
        for address in ("a@sub.other.com", "a@evilother.com", "a@example.com", "unknown"):
            with self.subTest(address=address), self.assertRaises(RecipientDenied):
                resolve_recipient(cfg, address)

    def test_address_injection(self):
        with self.assertRaises(InvalidMessage):
            resolve_recipient(config(EMAIL_ALLOW_EXPLICIT_RECIPIENTS="true"), "a@example.com,b@example.net")


class MessageTests(unittest.TestCase):
    def test_message_headers_and_encoding(self):
        cfg = config(SMTP_REPLY_TO="reply@example.com")
        msg = build_message(cfg, Submission("wes", "Résumé", "Hello ☃\n.\nBcc: x@example.com"),
                            "wesley.dean@example.com", "test-id")
        self.assertEqual(msg["From"].addresses[0].addr_spec, "agent@example.com")
        self.assertEqual(msg["To"].addresses[0].addr_spec, "wesley.dean@example.com")
        self.assertEqual(msg["Reply-To"], "reply@example.com")
        self.assertEqual(msg["Message-ID"], "<test-id@example.com>")
        self.assertEqual(msg.get_content_type(), "text/plain")
        self.assertEqual(msg["Content-Transfer-Encoding"], "base64")
        self.assertIsNone(msg["Bcc"])
        self.assertIn("Hello ☃", msg.get_content())
        self.assertTrue(msg.as_bytes().isascii())

    def test_validation(self):
        base = {"recipient": "wes", "subject": "hello", "body": "world"}
        cases = [
            base | {"subject": "hi\r\nBcc: bad@example.com"},
            base | {"recipient": "wes\n"}, base | {"body": "null\x00"},
            base | {"body": "\ud800"}, base | {"subject": ""}, base | {"body": " "},
            base | {"subject": "x" * 201}, base | {"body": "x" * 16001},
            base | {"from": "evil@example.com"}, base | {"body": 1},
            {"subject": "a", "body": "b"}, [], None,
        ]
        for data in cases:
            with self.subTest(data_type=type(data).__name__), self.assertRaises(InvalidMessage):
                Submission.from_json(data, config())
