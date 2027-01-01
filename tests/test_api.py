import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from email_api.app import create_app
from email_api.smtp_client import ACCEPTED, REJECTED, FAILED, TIMEOUT, UNCERTAIN, UNCERTAIN_TIMEOUT
from tests.common import TOKEN, config


class APITests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(create_app(config(EMAIL_MAX_REQUEST_BYTES="65536"))))
        self.send = self.enterContext(patch("email_api.app.submit", return_value=ACCEPTED))
        self.headers = {"Authorization": f"Bearer {TOKEN}"}
        self.data = {"recipient": "wes", "subject": "Reminder", "body": "Trash"}

    def post(self, **kwargs):
        return self.client.post("/v1/messages", headers=self.headers, **kwargs)

    def test_success_and_fixed_recipient(self):
        response = self.post(json=self.data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "accepted")
        self.assertEqual(set(response.json()), {"status", "code", "request_id"})
        self.send.assert_called_once()
        cfg, msg, recipient = self.send.call_args.args
        self.assertEqual(recipient, cfg.recipients["wes"])
        self.assertEqual(msg["Subject"], "Reminder")
        self.assertIn(response.json()["request_id"], msg["Message-ID"])

    def test_authentication(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic test"}):
            with self.subTest(headers=headers):
                response = self.client.post("/v1/messages", headers=headers, json=self.data)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.send.assert_not_called()

    def test_reject_unauthorized_recipient_and_unknown_fields(self):
        for payload, status in [
            (self.data | {"recipient": "someone@example.com"}, 403),
            (self.data | {"recipient": "unknown"}, 403),
            (self.data | {"recipient": "bad@@example.com"}, 422),
            (self.data | {"from": "attacker@example.com"}, 422),
            (self.data | {"smtp_host": "attacker.example.com"}, 422),
            (self.data | {"subject": "Hi\r\nBcc: x@example.com"}, 422),
        ]:
            with self.subTest(payload=payload):
                response = self.post(json=payload)
                self.assertEqual(response.status_code, status)
        self.send.assert_not_called()

    def test_content_type_invalid_json_and_duplicate_fields(self):
        self.assertEqual(self.post(content="hi").status_code, 415)
        for payload in (b"{bad", b"\xff", b'{"recipient":"wes","recipient":"other","subject":"x","body":"y"}'):
            response = self.client.post("/v1/messages", headers=self.headers | {"Content-Type": "application/json"},
                                        content=payload)
            self.assertEqual(response.status_code, 400)
        self.send.assert_not_called()

    def test_body_size_before_and_during_stream(self):
        self.assertEqual(self.post(json=self.data | {"body": "x" * 66000}).status_code, 413)
        def chunks():
            yield b"x" * 33000
            yield b"x" * 33000
        response = self.client.post("/v1/messages", headers=self.headers | {"Content-Type": "application/json"},
                                    content=chunks())
        self.assertEqual(response.status_code, 413)
        self.send.assert_not_called()

    def test_smtp_outcomes_and_no_retries(self):
        for outcome in (REJECTED, FAILED, TIMEOUT, UNCERTAIN, UNCERTAIN_TIMEOUT):
            with self.subTest(outcome=outcome):
                self.send.reset_mock()
                self.send.return_value = outcome
                response = self.post(json=self.data)
                self.assertEqual(response.status_code, outcome.http_status)
                self.assertEqual(response.json()["status"], outcome.status)
                self.send.assert_called_once()

    def test_health_and_openapi(self):
        self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})
        schema = self.client.get("/openapi.json").json()
        operation = schema["paths"]["/v1/messages"]["post"]
        self.assertEqual(operation["operationId"], "send_email")
        self.assertIn("security", operation)
        self.assertEqual(operation["requestBody"]["content"]["application/json"]["schema"]["required"],
                         ["recipient", "subject", "body"])
        self.send.assert_not_called()
