import os
from pathlib import Path
import tempfile
import unittest

from email_api.config import Config, ConfigError, valid_address
from tests.common import BASE, config


class ConfigurationTests(unittest.TestCase):
    def test_defaults_and_alias_immutability(self):
        cfg = config()
        self.assertEqual((cfg.smtp_tls_mode, cfg.smtp_port, cfg.smtp_timeout), ("starttls", 587, 30))
        self.assertFalse(cfg.allow_explicit)
        self.assertEqual(cfg.recipients["wes"], "wesley.dean@example.com")
        with self.assertRaises(TypeError):
            cfg.recipients["x"] = "x@example.com"

    def test_tls_modes_and_no_auth_relay(self):
        self.assertEqual(config(SMTP_TLS_MODE="implicit").smtp_port, 465)
        env = BASE.copy()
        del env["SMTP_USERNAME"], env["SMTP_PASSWORD"]
        cfg = Config.from_env(env | {"SMTP_TLS_MODE": "none"})
        self.assertEqual(cfg.smtp_port, 25)
        self.assertIsNone(cfg.smtp_username)

    def test_missing_required(self):
        for key in ("SMTP_HOST", "SMTP_FROM_ADDRESS"):
            with self.subTest(key=key), self.assertRaises(ConfigError):
                Config.from_env({k: v for k, v in BASE.items() if k != key})

    def test_rejected_configuration(self):
        cases = [
            {"SMTP_HOST": "https://smtp.example.com"}, {"SMTP_TLS_MODE": "invalid"},
            {"SMTP_TLS_MODE": "none"}, {"SMTP_PORT": "0"}, {"SMTP_PORT": "65536"},
            {"SMTP_TIMEOUT": "NaN"}, {"SMTP_TIMEOUT": "0"}, {"SMTP_USERNAME": ""},
            {"SMTP_PASSWORD": ""}, {"SMTP_PASSWORD": "é"}, {"SMTP_FROM_ADDRESS": "bad"},
            {"SMTP_FROM_NAME": "bad\nname"}, {"SMTP_REPLY_TO": "invalid"},
            {"EMAIL_RECIPIENTS": "null"}, {"EMAIL_RECIPIENTS": "[]"},
            {"EMAIL_RECIPIENTS": '{"wes":1}'}, {"EMAIL_RECIPIENTS": "{}"},
            {"EMAIL_RECIPIENTS": '{"wes":"a@example.com","WES":"b@example.com"}'},
            {"EMAIL_RECIPIENTS": '{"wes":"a@example.com","wes":"b@example.com"}'},
            {"EMAIL_RECIPIENTS": '{"bad@alias":"a@example.com"}'},
            {"EMAIL_ALLOWED_RECIPIENT_DOMAINS": ""}, {"EMAIL_ALLOWED_RECIPIENT_DOMAINS": "example.com,"},
            {"EMAIL_ALLOW_EXPLICIT_RECIPIENTS": "yes"}, {"API_TOKEN": "short"},
            {"EMAIL_MAX_BODY_CHARS": "-1"}, {"EMAIL_MAX_REQUEST_BYTES": "999999999"},
            {"SMTP_PASSWORD_FILE": "/not/read", "SMTP_PASSWORD": "both"},
        ]
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(ConfigError):
                config(**overrides)

    def test_missing_half_of_authentication(self):
        for key in ("SMTP_USERNAME", "SMTP_PASSWORD"):
            with self.subTest(key=key), self.assertRaises(ConfigError):
                Config.from_env({k: v for k, v in BASE.items() if k != key})

    def test_file_secrets_and_no_value_disclosure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "secret"
            path.write_text("test-password\n")
            env = {k: v for k, v in BASE.items() if k != "SMTP_PASSWORD"}
            cfg = Config.from_env(env | {"SMTP_PASSWORD_FILE": str(path)})
            self.assertEqual(cfg.smtp_password, "test-password")
            self.assertNotIn(cfg.smtp_password, repr(cfg))
            self.assertNotIn(cfg.api_token, repr(cfg))
            with self.assertRaises(ConfigError) as cm:
                Config.from_env(env | {"SMTP_PASSWORD_FILE": str(path) + "-missing"})
            self.assertNotIn(str(path), str(cm.exception))

    def test_addresses(self):
        for address in ("test+tag@example.com", "a.b@example.net", "X@EXAMPLE.COM"):
            with self.subTest(address=address):
                self.assertTrue(valid_address(address))
        for address in ("a..b@example.com", "a@example", "a@-bad.example", "a@example.com\n",
                        "Name <a@example.com>", "a@example.com,b@example.com", "a@exämple.com"):
            with self.subTest(address=address):
                self.assertFalse(valid_address(address))
