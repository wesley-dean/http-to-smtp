from email_api.config import Config

TOKEN = "a" * 48
BASE = {
    "API_TOKEN": TOKEN,
    "SMTP_HOST": "smtp.example.com",
    "SMTP_FROM_ADDRESS": "agent@example.com",
    "SMTP_FROM_NAME": "Test Agent",
    "SMTP_USERNAME": "agent@example.com",
    "SMTP_PASSWORD": "test-password",
    "EMAIL_RECIPIENTS": '{"wes":"wesley.dean@example.com","me":"wesley.dean@example.com"}',
}


def config(**overrides):
    return Config.from_env(BASE | overrides)
