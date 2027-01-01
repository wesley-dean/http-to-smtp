"""Test attachment validation and wire-format MIME without filesystem or SMTP I/O."""
import base64
from email import policy
from email.parser import BytesParser
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from email_api.app import create_app
from email_api.message import AttachmentLimitExceeded, InvalidMessage, Submission, build_message
from tests.common import TOKEN, config


MESSAGE = {"recipient": "wes", "subject": "Report", "body": "Attached."}


def attachment(content=b"\x00\xff\x10", filename="report.bin", content_type=None):
    data = {"filename": filename, "content_base64": base64.b64encode(content).decode("ascii")}
    if content_type is not None:
        data["content_type"] = content_type
    return data


class AttachmentTests(unittest.TestCase):
    def test_plain_text_unchanged_with_absent_or_empty_attachment_array(self):
        for data in (MESSAGE, MESSAGE | {"attachments": []}):
            submission = Submission.from_json(data, config())
            message = build_message(config(), submission, "wes@example.com", "id")
            self.assertEqual(submission.attachments, ())
            self.assertEqual(message.get_content_type(), "text/plain")

    def test_roundtrip_multiple_binary_attachments(self):
        payloads = [(bytes(range(256)), "binary.bin", "application/octet-stream"),
                    (b"hello\n", "résumé.txt", "text/plain"),
                    (b"", "empty.pdf", "application/pdf")]
        cfg = config()
        submission = Submission.from_json(MESSAGE | {"attachments": [
            attachment(raw, filename, content_type) for raw, filename, content_type in payloads
        ]}, cfg)
        msg = build_message(cfg, submission, "wes@example.com", "id")
        wire = msg.as_bytes(policy=policy.SMTP)
        self.assertTrue(wire.isascii())
        parsed = BytesParser(policy=policy.default).parsebytes(wire)
        self.assertEqual(parsed.get_content_type(), "multipart/mixed")
        self.assertEqual(parsed.get_body(preferencelist=("plain",)).get_content().strip(), "Attached.")
        for part, (raw, filename, content_type) in zip(parsed.iter_attachments(), payloads, strict=True):
            self.assertEqual(part.get_content_disposition(), "attachment")
            self.assertEqual(part.get_content_type(), content_type)
            self.assertEqual(part.get_filename(), filename)
            self.assertEqual(part.get_payload(decode=True), raw)
            self.assertEqual(part["Content-Transfer-Encoding"], "base64")

    def test_default_content_type(self):
        result = Submission.from_json(MESSAGE | {"attachments": [attachment()]}, config())
        self.assertEqual(result.attachments[0].content_type, "application/octet-stream")

    def test_attachments_invalid_array_or_structure(self):
        cases = [None, {}, "x", [None], [{"filename": "file.txt"}],
                 [{"content_base64": "YQ=="}], [attachment() | {"url": "https://example.com/file"}],
                 [attachment() | {"path": "/etc/passwd"}], [attachment() | {"content_type": None}],
                 [attachment() | {"content_base64": 123}]]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(InvalidMessage):
                Submission.from_json(MESSAGE | {"attachments": value}, config())

    def test_reject_unsafe_filenames(self):
        for filename in ("", ".", "..", "../report.txt", "/etc/passwd", "C:\\file.txt",
                         "name\\file.txt", "name\r\nBcc: x@example.com", "leading ", "é" * 128):
            with self.subTest(filename=filename), self.assertRaises(InvalidMessage):
                Submission.from_json(MESSAGE | {"attachments": [attachment(filename=filename)]}, config())

    def test_reject_invalid_mime_types(self):
        for media_type in ("text", "text/plain; charset=utf-8", "text/plain\r\nBcc: x@example.com",
                           "multipart/mixed", "message/rfc822", "image /png", "text/"):
            with self.subTest(content_type=media_type), self.assertRaises(InvalidMessage):
                Submission.from_json(MESSAGE | {"attachments": [attachment(content_type=media_type)]}, config())

    def test_reject_malformed_or_noncanonical_base64(self):
        for encoded in ("not base64", "YQ", "YQ==\n", "YQ===", "YR==", "é", "YQ-_"):
            with self.subTest(encoded=encoded), self.assertRaises(InvalidMessage):
                Submission.from_json(MESSAGE | {"attachments": [attachment() | {"content_base64": encoded}]}, config())

    def test_count_limit_and_disabled(self):
        for count in (0, 1):
            with self.subTest(count=count), self.assertRaises(AttachmentLimitExceeded):
                Submission.from_json(MESSAGE | {"attachments": [attachment(), attachment()]},
                                     config(EMAIL_MAX_ATTACHMENT_COUNT=str(count)))

    def test_per_attachment_limit(self):
        cfg = config(EMAIL_MAX_ATTACHMENT_BYTES="4")
        for size in (5, 9):
            with self.subTest(size=size), self.assertRaises(AttachmentLimitExceeded):
                Submission.from_json(MESSAGE | {"attachments": [attachment(b"x" * size)]}, cfg)
        result = Submission.from_json(MESSAGE | {"attachments": [attachment(b"1234")]}, cfg)
        self.assertEqual(result.attachments[0].content, b"1234")

    def test_aggregate_limit_and_exact_boundary(self):
        cfg = config(EMAIL_MAX_ATTACHMENT_BYTES="4", EMAIL_MAX_TOTAL_ATTACHMENT_BYTES="5")
        with self.assertRaises(AttachmentLimitExceeded):
            Submission.from_json(MESSAGE | {"attachments": [attachment(b"123"), attachment(b"456")]}, cfg)
        result = Submission.from_json(MESSAGE | {"attachments": [attachment(b"123"), attachment(b"45")]}, cfg)
        self.assertEqual(sum(len(a.content) for a in result.attachments), 5)


class AttachmentAPITests(unittest.TestCase):
    def setUp(self):
        self.headers = {"Authorization": f"Bearer {TOKEN}"}

    def test_attachment_bytes_transmitted_in_single_submission_and_not_logged(self):
        smtp = Mock()
        smtp.mail.return_value = (250, b"ok")
        smtp.rcpt.return_value = (250, b"ok")
        smtp.data.return_value = (250, b"ok")
        raw = b"attachment-private-data\x00\xff"
        filename = "sensitive-report.dat"
        item = attachment(raw, filename)
        with patch("email_api.smtp_client.smtplib.SMTP", return_value=smtp) as transport:
            with TestClient(create_app(config())) as client, self.assertLogs("uvicorn.error", level="INFO") as logs:
                response = client.post("/v1/messages", headers=self.headers,
                                       json=MESSAGE | {"attachments": [item]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "accepted")
        transport.assert_called_once()
        smtp.data.assert_called_once()
        parsed = BytesParser(policy=policy.default).parsebytes(smtp.data.call_args.args[0])
        parts = list(parsed.iter_attachments())
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0].get_payload(decode=True), raw)
        for value in (filename, item["content_base64"], "attachment-private-data"):
            self.assertNotIn(value, "\n".join(logs.output))
            self.assertNotIn(value, response.text)

    def test_invalid_or_oversize_payload_never_connects_to_smtp(self):
        cfg = config(EMAIL_MAX_ATTACHMENT_BYTES="4", EMAIL_MAX_TOTAL_ATTACHMENT_BYTES="5",
                     EMAIL_MAX_ATTACHMENT_COUNT="2")
        with TestClient(create_app(cfg)) as client, patch("email_api.app.submit") as submit:
            for items, expected, code in [
                ([attachment(b"12345")], 413, "attachment_limit_exceeded"),
                ([attachment(b"123"), attachment(b"456")], 413, "attachment_limit_exceeded"),
                ([attachment(), attachment(), attachment()], 413, "attachment_limit_exceeded"),
                ([attachment() | {"content_base64": "invalid"}], 422, "invalid_message"),
                ([attachment(filename="../etc/passwd")], 422, "invalid_message"),
            ]:
                with self.subTest(items=items):
                    response = client.post("/v1/messages", headers=self.headers,
                                           json=MESSAGE | {"attachments": items})
                    self.assertEqual(response.status_code, expected)
                    self.assertEqual(response.json()["code"], code)
            submit.assert_not_called()

    def test_openapi_advertises_attachments(self):
        with TestClient(create_app(config())) as client:
            schema = client.get("/openapi.json").json()
        self.assertEqual(schema["info"]["version"], "0.2.0")
        props = schema["paths"]["/v1/messages"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        self.assertNotIn("attachments", props["required"])
        self.assertEqual(props["properties"]["attachments"]["items"]["required"], ["filename", "content_base64"])
