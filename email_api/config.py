"""Validate configuration once at process startup."""
from dataclasses import dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import re
from types import MappingProxyType
from typing import Mapping


class ConfigError(ValueError):
    """Invalid configuration; messages never include configured values."""


ALIAS = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}", re.ASCII)
LOCAL = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*", re.ASCII)
LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9._~+/-]{32,256}={0,2}", re.ASCII)


def valid_domain(value: str) -> bool:
    return bool(
        1 <= len(value) <= 253
        and "." in value
        and all(LABEL.fullmatch(part) for part in value.split("."))
    )


def valid_address(value: str) -> bool:
    if not isinstance(value, str) or len(value) > 254 or value.count("@") != 1:
        return False
    local, domain = value.split("@")
    return bool(len(local) <= 64 and LOCAL.fullmatch(local) and valid_domain(domain))


def header_text(value: str, maximum: int) -> bool:
    # Reject controls, including CR/LF, and lone Unicode surrogates.
    return len(value) <= maximum and all(ch.isprintable() for ch in value)


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property")
        result[key] = value
    return result


def boolean(env: Mapping[str, str], key: str, default: str) -> bool:
    value = env.get(key, default).lower()
    if value not in {"true", "false"}:
        raise ConfigError(f"{key} must be true or false")
    return value == "true"


def integer(env: Mapping[str, str], key: str, default: int, low: int, high: int) -> int:
    value = env.get(key, str(default))
    if not re.fullmatch(r"[0-9]{1,10}", value) or not low <= int(value) <= high:
        raise ConfigError(f"{key} must be an integer in [{low}, {high}]")
    return int(value)


def secret(env: Mapping[str, str], key: str) -> str | None:
    file_key = key + "_FILE"
    if key in env and file_key in env:
        raise ConfigError(f"{key} and {file_key} are mutually exclusive")
    if file_key in env:
        try:
            with Path(env[file_key]).open("rb") as handle:
                raw = handle.read(8193)
            if len(raw) > 8192:
                raise ValueError
            value = raw.decode("utf-8").rstrip("\r\n")
        except (OSError, UnicodeError, ValueError):
            raise ConfigError(f"Cannot read {file_key}") from None
    else:
        value = env.get(key)
    if value is not None and (not value or len(value) > 8192 or not header_text(value, 8192)):
        raise ConfigError(f"{key} is empty or invalid")
    return value


@dataclass(frozen=True, slots=True)
class Config:
    smtp_host: str
    smtp_port: int
    smtp_tls_mode: str
    smtp_timeout: int
    smtp_username: str | None = field(repr=False)
    smtp_password: str | None = field(repr=False)
    from_address: str
    from_name: str
    reply_to: str | None
    recipients: Mapping[str, str] = field(repr=False)
    allow_explicit: bool
    allowed_domains: frozenset[str] | None
    api_token: str | None = field(repr=False)
    max_request_bytes: int
    max_subject_chars: int
    max_body_chars: int
    max_attachment_count: int
    max_attachment_bytes: int
    max_total_attachment_bytes: int

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        host = env.get("SMTP_HOST", "")
        # DNS hostname or IP literal (without brackets); reject URLs and whitespace.
        try:
            ipaddress.ip_address(host)
            host_valid = "%" not in host
        except ValueError:
            host_valid = bool(host and len(host) <= 253 and
                              all(LABEL.fullmatch(p) for p in host.split(".")))
        if not host_valid:
            raise ConfigError("SMTP_HOST must be a hostname or IP address")
        tls_mode = env.get("SMTP_TLS_MODE", "starttls")
        ports = {"starttls": 587, "implicit": 465, "none": 25}
        if tls_mode not in ports:
            raise ConfigError("SMTP_TLS_MODE must be starttls, implicit, or none")
        username = env.get("SMTP_USERNAME")
        password = secret(env, "SMTP_PASSWORD")
        if username is not None and (not username or not username.isascii() or not header_text(username, 512)):
            raise ConfigError("SMTP_USERNAME is empty or invalid")
        if password is not None and not password.isascii():
            raise ConfigError("SMTP_PASSWORD must use ASCII for SMTP login")
        if (username is None) != (password is None):
            raise ConfigError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
        if tls_mode == "none" and username is not None:
            raise ConfigError("SMTP authentication requires TLS")
        sender = env.get("SMTP_FROM_ADDRESS", "")
        if not valid_address(sender):
            raise ConfigError("SMTP_FROM_ADDRESS must be a valid email address")
        name = env.get("SMTP_FROM_NAME", "")
        if not header_text(name, 128):
            raise ConfigError("SMTP_FROM_NAME is invalid")
        reply = env.get("SMTP_REPLY_TO")
        if reply is not None and not valid_address(reply):
            raise ConfigError("SMTP_REPLY_TO must be a valid email address")

        try:
            parsed = json.loads(env.get("EMAIL_RECIPIENTS", "{}"), object_pairs_hook=unique_object)
            if not isinstance(parsed, dict):
                raise ValueError
            aliases = {}
            for key, address in parsed.items():
                alias = key.lower()
                if not ALIAS.fullmatch(alias) or not key.isascii() or alias in aliases or not valid_address(address):
                    raise ValueError
                aliases[alias] = address
        except (ValueError, RecursionError):
            raise ConfigError("EMAIL_RECIPIENTS must be a JSON object of unique aliases and valid addresses") from None

        explicit = boolean(env, "EMAIL_ALLOW_EXPLICIT_RECIPIENTS", "false")
        domains = None
        if "EMAIL_ALLOWED_RECIPIENT_DOMAINS" in env:
            values = [d.strip().lower() for d in env["EMAIL_ALLOWED_RECIPIENT_DOMAINS"].split(",")]
            if not all(valid_domain(d) for d in values):
                raise ConfigError("EMAIL_ALLOWED_RECIPIENT_DOMAINS must be a nonempty comma-separated domain list")
            domains = frozenset(values)
        if not aliases and not explicit:
            raise ConfigError("No recipients authorized; configure aliases or enable explicit recipients")

        api_token = secret(env, "API_TOKEN")
        if api_token is not None and not TOKEN.fullmatch(api_token):
            raise ConfigError("API_TOKEN must be a 32-256 character bearer-token value")
        return cls(
            smtp_host=host,
            smtp_port=integer(env, "SMTP_PORT", ports[tls_mode], 1, 65535),
            smtp_tls_mode=tls_mode,
            smtp_timeout=integer(env, "SMTP_TIMEOUT", 30, 1, 300),
            smtp_username=username, smtp_password=password,
            from_address=sender, from_name=name, reply_to=reply,
            recipients=MappingProxyType(aliases), allow_explicit=explicit,
            allowed_domains=domains, api_token=api_token,
            max_request_bytes=integer(env, "EMAIL_MAX_REQUEST_BYTES", 8388608, 1024, 33554432),
            max_subject_chars=integer(env, "EMAIL_MAX_SUBJECT_CHARS", 200, 1, 998),
            max_body_chars=integer(env, "EMAIL_MAX_BODY_CHARS", 16000, 1, 262144),
            max_attachment_count=integer(env, "EMAIL_MAX_ATTACHMENT_COUNT", 5, 0, 25),
            max_attachment_bytes=integer(env, "EMAIL_MAX_ATTACHMENT_BYTES", 5242880, 1, 25165824),
            max_total_attachment_bytes=integer(env, "EMAIL_MAX_TOTAL_ATTACHMENT_BYTES", 5242880, 1, 25165824),
        )
