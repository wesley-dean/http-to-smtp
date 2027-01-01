"""Exercise the real HTTP handler and SMTP submission logic with a mocked transport."""
from email import policy
from email.parser import BytesParser
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from email_api.app import create_app
from tests.common import TOKEN, config


class IntegrationTests(unittest.TestCase):
    def test_http_to_mock_smtp_without_leaking_content_in_logs(self):
        smtp = Mock()
        smtp.mail.return_value = (250, b"ok")
        smtp.rcpt.return_value = (250, b"ok")
        smtp.data.return_value = (250, b"ok")
        cfg = config()
        body = "Unique private message text"
        with patch("email_api.smtp_client.smtplib.SMTP", return_value=smtp) as transport:
            with TestClient(create_app(cfg)) as client, self.assertLogs("uvicorn.error", level="INFO") as logs:
                result = client.post("/v1/messages", headers={"Authorization": f"Bearer {TOKEN}"},
                                     json={"recipient": "WES", "subject": "Reminder", "body": body})
        self.assertEqual(result.status_code, 200)
        transport.assert_called_once()
        smtp.data.assert_called_once()
        msg = BytesParser(policy=policy.default).parsebytes(smtp.data.call_args.args[0])
        self.assertEqual(msg.get_content().strip(), body)
        self.assertEqual(str(msg["To"]), cfg.recipients["wes"])
        self.assertNotIn(body, "\n".join(logs.output))
        self.assertNotIn(cfg.smtp_password, "\n".join(logs.output))
        self.assertNotIn(TOKEN, "\n".join(logs.output))
        self.assertNotIn(cfg.recipients["wes"], "\n".join(logs.output))
