"""Test API bearer authentication in configured and intentionally open deployments."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from email_api.app import create_app
from email_api.config import Config, ConfigError
from email_api.smtp_client import ACCEPTED
from tests.common import BASE, TOKEN, config


MESSAGE = {"recipient": "wes", "subject": "Reminder", "body": "Trash"}


class OptionalAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.env = {key: value for key, value in BASE.items() if key != "API_TOKEN"}

    def test_unset_token_disables_authentication_and_schema_reflects_it(self):
        cfg = Config.from_env(self.env)
        self.assertIsNone(cfg.api_token)
        with TestClient(create_app(cfg)) as client, patch("email_api.app.submit", return_value=ACCEPTED) as submit:
            for headers in ({}, {"Authorization": "Bearer unconfigured"}):
                response = client.post("/v1/messages", headers=headers, json=MESSAGE)
                self.assertEqual(response.status_code, 200)
            self.assertEqual(submit.call_count, 2)
            op = client.get("/openapi.json").json()["paths"]["/v1/messages"]["post"]
            self.assertIn({}, op["security"])

    def test_configured_token_required_before_parsing_body(self):
        with TestClient(create_app(config())) as client, patch("email_api.app.submit", return_value=ACCEPTED) as submit:
            for headers in ({}, {"Authorization": "Bearer wrong"},
                            [("Authorization", f"Bearer {TOKEN}"), ("Authorization", "Bearer other")]):
                response = client.post("/v1/messages", headers=headers, content="not json")
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")
            submit.assert_not_called()
            response = client.post("/v1/messages", headers={"Authorization": f"Bearer {TOKEN}"}, json=MESSAGE)
            self.assertEqual(response.status_code, 200)
            submit.assert_called_once()
            op = client.get("/openapi.json").json()["paths"]["/v1/messages"]["post"]
            self.assertNotIn({}, op["security"])

    def test_file_token_optional_and_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "token"
            path.write_text(TOKEN + "\n")
            env = self.env | {"API_TOKEN_FILE": str(path)}
            cfg = Config.from_env(env)
            self.assertEqual(cfg.api_token, TOKEN)
            with TestClient(create_app(cfg)) as client, patch("email_api.app.submit", return_value=ACCEPTED) as submit:
                self.assertEqual(client.post("/v1/messages", json=MESSAGE).status_code, 401)
                submit.assert_not_called()
                self.assertEqual(client.post("/v1/messages", headers={"Authorization": f"Bearer {TOKEN}"},
                                             json=MESSAGE).status_code, 200)
            with self.assertRaises(ConfigError):
                Config.from_env(env | {"API_TOKEN": TOKEN})
            path.write_text("")
            with self.assertRaises(ConfigError):
                Config.from_env(env)
            path.unlink()
            with self.assertRaises(ConfigError):
                Config.from_env(env)

    def test_blank_or_invalid_direct_token_is_not_an_open_deployment(self):
        for value in ("", " ", "too-short", "x" * 257):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                Config.from_env(self.env | {"API_TOKEN": value})

    def test_attachment_limit_configuration(self):
        cfg = Config.from_env(self.env)
        self.assertEqual(cfg.max_request_bytes, 8388608)
        self.assertEqual(cfg.max_attachment_count, 5)
        self.assertEqual(cfg.max_attachment_bytes, 5242880)
        self.assertEqual(cfg.max_total_attachment_bytes, 5242880)
        for overrides in ({"EMAIL_MAX_ATTACHMENT_COUNT": "-1"}, {"EMAIL_MAX_ATTACHMENT_COUNT": "26"},
                          {"EMAIL_MAX_ATTACHMENT_BYTES": "0"}, {"EMAIL_MAX_TOTAL_ATTACHMENT_BYTES": "25165825"},
                          {"EMAIL_MAX_REQUEST_BYTES": "33554433"}):
            with self.subTest(overrides=overrides), self.assertRaises(ConfigError):
                Config.from_env(self.env | overrides)
