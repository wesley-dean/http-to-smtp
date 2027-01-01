import smtplib
import ssl
import unittest
from unittest.mock import Mock, patch

from email_api.config import Config
from email_api.message import Submission, build_message
from email_api.smtp_client import (
    submit, ACCEPTED, REJECTED, FAILED, TIMEOUT, UNCERTAIN, UNCERTAIN_TIMEOUT,
)
from tests.common import BASE, config


class SMTPTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.mail.return_value = (250, b"ok")
        self.client.rcpt.return_value = (250, b"ok")
        self.client.data.return_value = (250, b"ok")
        self.mock_smtp = self.enterContext(patch("email_api.smtp_client.smtplib.SMTP", return_value=self.client))
        self.mock_ssl = self.enterContext(patch("email_api.smtp_client.smtplib.SMTP_SSL", return_value=self.client))
        self.cfg = config()

    def send(self, cfg=None):
        cfg = cfg or self.cfg
        msg = build_message(cfg, Submission("wes", "Subject", "Body"), "wesley.dean@example.com", "id")
        return submit(cfg, msg, "wesley.dean@example.com")

    def test_starttls_then_auth_and_data_once(self):
        self.assertEqual(self.send(), ACCEPTED)
        self.mock_smtp.assert_called_once_with("smtp.example.com", 587, timeout=30)
        self.mock_ssl.assert_not_called()
        names = [call[0] for call in self.client.method_calls]
        self.assertEqual(names, ["ehlo_or_helo_if_needed", "starttls", "ehlo_or_helo_if_needed",
                                 "login", "mail", "rcpt", "data", "close"])
        context = self.client.starttls.call_args.kwargs["context"]
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.client.login.assert_called_once_with("agent@example.com", "test-password")
        self.client.mail.assert_called_once_with("agent@example.com")
        self.client.rcpt.assert_called_once_with("wesley.dean@example.com")
        self.client.data.assert_called_once()
        self.assertIn(b"Subject: Subject", self.client.data.call_args.args[0])

    def test_implicit_tls(self):
        self.assertEqual(self.send(config(SMTP_TLS_MODE="implicit")), ACCEPTED)
        self.mock_ssl.assert_called_once()
        self.assertEqual(self.mock_ssl.call_args.args, ("smtp.example.com", 465))
        self.assertTrue(self.mock_ssl.call_args.kwargs["context"].check_hostname)
        self.client.starttls.assert_not_called()
        self.mock_smtp.assert_not_called()

    def test_plain_relay_no_authentication(self):
        env = BASE.copy()
        del env["SMTP_USERNAME"], env["SMTP_PASSWORD"]
        self.assertEqual(self.send(Config.from_env(env | {"SMTP_TLS_MODE": "none"})), ACCEPTED)
        self.client.starttls.assert_not_called()
        self.client.login.assert_not_called()

    def test_starttls_failure_never_falls_back(self):
        self.client.starttls.side_effect = smtplib.SMTPNotSupportedError("no tls")
        self.assertEqual(self.send(), FAILED)
        self.client.login.assert_not_called()
        self.client.data.assert_not_called()
        self.client.close.assert_called_once()

    def test_auth_rejection(self):
        self.client.login.side_effect = smtplib.SMTPAuthenticationError(535, b"secret echo")
        self.assertEqual(self.send(), REJECTED)
        self.client.data.assert_not_called()

    def test_recipient_rejected_no_data(self):
        self.client.rcpt.return_value = (550, b"rejected")
        self.assertEqual(self.send(), REJECTED)
        self.client.data.assert_not_called()

    def test_sender_rejected_no_rcpt(self):
        self.client.mail.return_value = (550, b"rejected")
        self.assertEqual(self.send(), REJECTED)
        self.client.rcpt.assert_not_called()

    def test_explicit_data_rejection(self):
        self.client.data.return_value = (451, b"temporary rejection")
        self.assertEqual(self.send(), REJECTED)
        self.client.data.assert_called_once()

    def test_data_command_rejected(self):
        self.client.data.side_effect = smtplib.SMTPDataError(554, b"rejected")
        self.assertEqual(self.send(), REJECTED)

    def test_disconnect_before_and_after_data(self):
        self.client.mail.side_effect = smtplib.SMTPServerDisconnected("disconnect")
        self.assertEqual(self.send(), FAILED)
        self.client.mail.side_effect = None
        self.client.data.side_effect = smtplib.SMTPServerDisconnected("disconnect")
        self.assertEqual(self.send(), UNCERTAIN)
        self.client.data.assert_called_once()

    def test_timeouts(self):
        self.mock_smtp.side_effect = TimeoutError
        self.assertEqual(self.send(), TIMEOUT)
        self.mock_smtp.side_effect = None
        self.client.data.side_effect = TimeoutError
        self.assertEqual(self.send(), UNCERTAIN_TIMEOUT)
        self.client.data.assert_called_once()

    def test_wrapped_timeout(self):
        def wrapped(*_args):
            try:
                raise TimeoutError
            except TimeoutError:
                raise smtplib.SMTPServerDisconnected("timeout")
        self.client.data.side_effect = wrapped
        self.assertEqual(self.send(), UNCERTAIN_TIMEOUT)

    def test_cleanup_does_not_override_acceptance(self):
        self.client.close.side_effect = OSError
        self.assertEqual(self.send(), ACCEPTED)

    def test_unexpected_data_response_is_uncertain(self):
        self.client.data.return_value = (354, b"unexpected")
        self.assertEqual(self.send(), UNCERTAIN)
