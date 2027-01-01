"""One synchronous SMTP submission, with explicit outcome classification."""
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
import smtplib
import ssl

from .config import Config


@dataclass(frozen=True, slots=True)
class Outcome:
    status: str
    http_status: int
    code: str


ACCEPTED = Outcome("accepted", 200, "smtp_accepted")
REJECTED = Outcome("rejected", 502, "smtp_rejected")
FAILED = Outcome("failed", 502, "smtp_connection_error")
TIMEOUT = Outcome("failed", 504, "smtp_timeout")
UNCERTAIN = Outcome("uncertain", 502, "smtp_outcome_uncertain")
UNCERTAIN_TIMEOUT = Outcome("uncertain", 504, "smtp_outcome_uncertain")


def submit(config: Config, message: EmailMessage, recipient: str) -> Outcome:
    client = None
    data_started = False
    try:
        if config.smtp_tls_mode == "implicit":
            client = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port,
                                      timeout=config.smtp_timeout, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=config.smtp_timeout)
        client.ehlo_or_helo_if_needed()
        if config.smtp_tls_mode == "starttls":
            client.starttls(context=ssl.create_default_context())
            client.ehlo_or_helo_if_needed()
        if config.smtp_username is not None:
            client.login(config.smtp_username, config.smtp_password)
        # Serialize before any DATA is sent; never call sendmail or reconnect/retry.
        wire = message.as_bytes(policy=SMTP)
        code, _ = client.mail(config.from_address)
        if code != 250:
            return REJECTED
        code, _ = client.rcpt(recipient)
        if code not in (250, 251, 252):
            return REJECTED
        data_started = True
        code, _ = client.data(wire)
        if code == 250:
            return ACCEPTED
        if 400 <= code <= 599:
            return REJECTED
        return UNCERTAIN
    except smtplib.SMTPResponseException as exc:
        if data_started and not 400 <= exc.smtp_code <= 599:
            return UNCERTAIN
        return REJECTED
    except TimeoutError:
        return UNCERTAIN_TIMEOUT if data_started else TIMEOUT
    except (OSError, smtplib.SMTPException) as exc:
        # smtplib may wrap a socket read timeout as SMTPServerDisconnected.
        if isinstance(exc.__cause__ or exc.__context__, TimeoutError):
            return UNCERTAIN_TIMEOUT if data_started else TIMEOUT
        return UNCERTAIN if data_started else FAILED
    finally:
        if client is not None:
            # A teardown error must never replace the authoritative DATA response.
            try:
                client.close()
            except (OSError, smtplib.SMTPException):
                pass
