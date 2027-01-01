# Email Submission API

A small, self-hosted, stateless HTTP-to-SMTP gateway intended for automation and agentic systems.  It accepts one plain-text message with optional binary attachments, resolves an authorized recipient, submits the message to a configured SMTP server once, and returns the outcome.  The SMTP server handles further delivery.

## Architecture

    LLM -> trusted tool adapter -> HTTPS /v1/messages -> gateway -> SMTP provider -> recipient MX

The LLM supplies recipient, subject, body, and optionally attachment intent.  A trusted adapter obtains authorized file bytes and injects the API bearer token when configured; the service holds the SMTP credentials.  Neither set of credentials belongs in a model prompt.  The service has no AI functionality, database, persistent volumes, runtime configuration mutation, background workers, queue, deferred retries, inbound mail, MX lookup, or bounce processing.  Its configuration is read once at startup from the process environment.  Optional secret files are read-only infrastructure inputs, not application storage.

Gmail acceptance is **not** proof of delivery to a mailbox.

## Quick start

Requires Python 3.12 or Docker.  Build locally:

```bash
cp email-api.env.example email-api.env
chmod 600 email-api.env
# Edit email-api.env; replace the token, sender account, password, and aliases.
# Generate a random API token:
openssl rand -hex 32
docker build -t email-api:0.2.0 .
docker compose up -d
docker compose ps
curl --fail http://127.0.0.1:8080/healthz
```

Use a Gmail account dedicated to automation, if feasible.  Set the SMTP username and sender to its actual address; use a Google app password if the account permits them.  App passwords require two-step verification and may be unavailable due to account or organization policy.  Remove any presentation spaces from the app password.  See [Google app passwords](https://support.google.com/accounts/answer/185833) and [Gmail SMTP documentation](https://developers.google.com/workspace/gmail/imap/imap-smtp).  Gmail API OAuth is not implemented.

The supplied Compose file binds only to loopback for local use.  For Swarm, publish a versioned image to a registry reachable by all worker nodes, replace the local image tag in your stack, use your existing HTTPS Traefik routing on a private overlay network, and omit the loopback published port.  Keep the same `env_file`.  Compose-only options can differ under Swarm; verify security settings on the deployed service, rather than assuming they are applied.  Configure no persistent volumes.  If using secrets, mount them read-only and replace the corresponding direct environment values with the `_FILE` variables.  Ensure secret files are readable by UID 10001.  Docker administrators can inspect process environment and secrets, so do not grant agents Docker access.

## Configuration

All variables come from the environment, including when Docker populates it via `env_file`.  The application never loads a dotenv file directly.  Boolean settings accept true or false (case-insensitive).  Invalid, contradictory, missing required, or unusable recipient configuration causes startup failure.

| Variable | Default | Meaning |
| --- | --- | --- |
| API_TOKEN | Unset | Random bearer token (32-256 characters from the bearer-token ASCII alphabet, optional trailing padding); use at least 32 random bytes as hex. |
| API_TOKEN_FILE | Unset | Path to read-only secret containing the API token. |
| SMTP_HOST | Required | DNS hostname or IP literal. |
| SMTP_PORT | TLS-dependent | 587 for starttls, 465 for implicit, 25 for none; override 1-65535. |
| SMTP_TLS_MODE | starttls | starttls, implicit, or none. |
| SMTP_TIMEOUT | 30 | Socket timeout seconds, 1-300; not an overall request deadline. |
| SMTP_USERNAME | Unset | ASCII SMTP login. |
| SMTP_PASSWORD | Unset | ASCII SMTP password or app password. |
| SMTP_PASSWORD_FILE | Unset | File alternative to SMTP_PASSWORD. |
| SMTP_FROM_ADDRESS | Required | Fixed envelope sender and From header address. |
| SMTP_FROM_NAME | Empty | Fixed display name, up to 128 printable characters. |
| SMTP_REPLY_TO | Unset | Fixed Reply-To address. |
| EMAIL_RECIPIENTS | {} | JSON object mapping case-insensitive ASCII aliases to email addresses. |
| EMAIL_ALLOW_EXPLICIT_RECIPIENTS | false | Allow explicit addresses in addition to mapped aliases. |
| EMAIL_ALLOWED_RECIPIENT_DOMAINS | Unset | Exact comma-separated domain allowlist for explicit addresses only. |
| EMAIL_MAX_REQUEST_BYTES | 8388608 | Maximum HTTP request body bytes; 1024-33554432.  Includes JSON and Base64 overhead. |
| EMAIL_MAX_SUBJECT_CHARS | 200 | Maximum subject characters; 1-998. |
| EMAIL_MAX_BODY_CHARS | 16000 | Maximum body characters; 1-262144. |
| EMAIL_MAX_ATTACHMENT_COUNT | 5 | Maximum attachments per message; 0-25.  Set to 0 to disable attachments. |
| EMAIL_MAX_ATTACHMENT_BYTES | 5242880 | Maximum decoded bytes per attachment; 1-25165824. |
| EMAIL_MAX_TOTAL_ATTACHMENT_BYTES | 5242880 | Maximum combined decoded bytes per message; 1-25165824. |

A direct secret and its file alternative are mutually exclusive, and empty configured secrets are rejected.  If neither API_TOKEN nor API_TOKEN_FILE is configured, message submission does not require authentication.  If either is configured, the token must be valid and every submission must present it.  Do not set an empty value to disable authentication; explicitly remove both variables.  The example configuration intentionally requires replacement of its placeholder token before startup.  A startup warning identifies unauthenticated deployments.  Secret files are limited to 8192 bytes and trailing CR/LF is removed.  SMTP username and password must both be configured or both omitted.  SMTP authentication without TLS is prohibited.  TLS always uses standard certificate and hostname verification; STARTTLS never falls back to plaintext.  Use mode none only for a trusted internal relay when transport encryption is not needed.

Example recipient policy:

```dotenv
EMAIL_RECIPIENTS={"wes":"wesley.dean@example.com","me":"wesley.dean@example.com"}
EMAIL_ALLOW_EXPLICIT_RECIPIENTS=false
```

Alias names are 1-64 ASCII letters, digits, periods, underscores, or hyphens, beginning with an alphanumeric character.  Duplicate JSON properties and case-insensitive collisions are rejected.  With explicit recipients disabled, even a mapped address supplied directly is rejected.  When enabled, an unset domain list allows any valid explicit address; an explicitly empty list is invalid.  Domain matching is case-insensitive and exact, not wildcard or suffix-based.  Configured aliases are independently authorized.

Mailbox validation intentionally supports common ASCII dot-atom addresses with DNS-style domains, including plus addressing.  Quoted local parts, domain literals, display names, multiple recipients, and Unicode mailbox names are not supported; use ASCII/Punycode domains if appropriate.  Validation does not confirm mailbox existence or DNS records.  Messages support Unicode text, excluding control/format characters other than tabs and line endings in the body; e.g., zero-width-joiner sequences are not supported.  Subjects and sender names must be printable.  The MIME body is encoded as base64 UTF-8 plain text.

Explicit addresses should be disabled unless required.  When enabled, a caller can send to any address that satisfies the configured domain policy.

## API

`GET /healthz` is an unauthenticated local liveness check.  It does not contact SMTP or test credentials.  `GET /openapi.json` is unauthenticated and publishes the tool contract without revealing secret values; it indicates whether bearer authentication is required.  Interactive documentation is disabled.

`POST /v1/messages` requires `Content-Type: application/json`.  If a token is configured, it also requires the matching `Authorization: Bearer <token>` header.  The three original string properties are required; an optional attachments array may be included:

```json
{
  "recipient": "wes",
  "subject": "Reminder: Take out the trash",
  "body": "Please remember to take out the trash."
}
```

An authorized caller can execute the request using a securely injected token (omit the Authorization header only in a deliberately unauthenticated deployment):

```bash
# Set EMAIL_API_TOKEN in the trusted caller environment, not in a prompt.
curl --fail-with-body http://127.0.0.1:8080/v1/messages \
  -H "Authorization: Bearer ${EMAIL_API_TOKEN}" \
  -H 'Content-Type: application/json' \
  --data '{"recipient":"wes","subject":"Reminder","body":"Take out the trash."}'
```

The gateway rejects all other fields, including caller-supplied sender, SMTP server settings, CC, BCC, HTML message bodies, file paths, and external URLs to fetch.  The body is treated strictly as text, never a command.  JSON duplicate keys are rejected at every nesting level.  Each message receives an RFC Message-ID containing the response request UUID and configured sender domain.  No raw SMTP response, resolved address, token, message body, filename, or attachment data is returned.

### Attachments

The optional attachments array supports one or more files.  The contract remains JSON; binary data is standard, canonical Base64:

```json
{
  "recipient": "wes",
  "subject": "A note",
  "body": "Please see the attached file.",
  "attachments": [
    {
      "filename": "note.txt",
      "content_type": "text/plain",
      "content_base64": "SGVsbG8sIFdlcyEK"
    }
  ]
}
```

Each attachment requires filename and content_base64.  The optional content_type defaults to application/octet-stream.  Media types must be parameter-free ASCII type/subtype strings; message and multipart attachments are not supported.  A filename is metadata only and must be a basename without path separators, colons, controls, or leading/trailing whitespace.  It may contain printable Unicode and must fit within 255 UTF-8 bytes.  Unknown attachment fields, invalid Base64, malformed names, or malformed media types are rejected; zero-byte files are permitted.  Omitting attachments or passing an empty array preserves the original plain-text-only MIME format.

For larger files, stream JSON from a trusted client process instead of passing large Base64 strings as command arguments:

```bash
python3 - <<'PYTHON' | curl --fail-with-body http://127.0.0.1:8080/v1/messages \
  -H "Authorization: Bearer ${EMAIL_API_TOKEN}" \
  -H 'Content-Type: application/json' --data-binary @-
import base64
import json
from pathlib import Path

path = Path("report.pdf")
print(json.dumps({
    "recipient": "wes",
    "subject": "Report",
    "body": "Please see the attached report.",
    "attachments": [{
        "filename": path.name,
        "content_type": "application/pdf",
        "content_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
    }],
}))
PYTHON
```

Only the caller reads the file; the gateway never reads a path or downloads a URL supplied by a request.  Attachments are decoded and assembled as MIME parts in memory, then sent in the same SMTP transaction as the message body.  Nothing is written to disk or retained by the gateway.  MIME and HTTP encoding add overhead, so the request, per-attachment, and total limits apply independently.  The defaults allow up to five attachments with up to 5 MiB of decoded data in total and an 8 MiB JSON request.  Operators may increase these limits, subject to available memory and SMTP provider limits.  The application does not scan attachment content for malware or verify the declared content type; authorize file access in the trusted adapter.  The SMTP provider may reject certain file types or oversize messages.

Existing deployments overriding EMAIL_MAX_REQUEST_BYTES to 65536 (the v0.1.0 default) must raise that value to submit larger attachments.  Budget for Base64 and MIME overhead and concurrent requests when setting proxy body limits, rate limits, concurrency limits, and container memory.

Example response after an SMTP 250 acknowledgment of DATA:

```json
{
  "status": "accepted",
  "code": "smtp_accepted",
  "request_id": "a4c175ed-21cd-4e33-8a94-710d1e5b6bc5"
}
```

| HTTP | Status | Code | Meaning |
| --- | --- | --- | --- |
| 200 | accepted | smtp_accepted | SMTP accepted DATA. |
| 400 | rejected | invalid_json / invalid_content_length | Malformed or duplicate-key JSON / malformed length. |
| 401 | rejected | unauthorized | Missing or invalid bearer token. |
| 403 | rejected | recipient_denied | Recipient not authorized. |
| 413 | rejected | request_too_large / attachment_limit_exceeded | JSON body exceeds the byte limit, or attachment count/individual/aggregate decoded size exceeds policy. |
| 415 | rejected | unsupported_media_type | Not application/json. |
| 422 | rejected | invalid_message | Wrong fields, types, or invalid values. |
| 502 | rejected | smtp_rejected | SMTP returned a definitive rejection. |
| 502 | failed | smtp_connection_error | Transport or TLS failed before DATA. |
| 504 | failed | smtp_timeout | Detected timeout before DATA. |
| 502 / 504 | uncertain | smtp_outcome_uncertain | No reliable acceptance or rejection after DATA attempt. |
| 500 | failed / uncertain | internal_error / smtp_outcome_uncertain | Unexpected internal error; delivery may be uncertain during submission. |

The gateway makes no submission retries.  A timeout or disconnect after entering DATA is conservatively uncertain, even in some cases where no body was transmitted.  A caller-side/proxy timeout can also be uncertain.  Do not automatically retry such requests.  A response generated by the reverse proxy or HTTP server itself (e.g. 503 at concurrency limit) may not follow the JSON schema.  HTTP connection shutdown does not guarantee cancellation of an in-progress SMTP operation.

## Security and deployment

- Require a bearer token for any agent-accessible or network-accessible deployment unless equivalent access controls are intentionally enforced upstream.  Without a configured token, anyone with network access to the endpoint can submit mail under the configured recipient policy.  Never expose an unauthenticated instance directly to the public internet.  Use TLS at the reverse proxy; direct local HTTP is intended only for trusted loopback testing.
- Restrict callers and outbound connections at the infrastructure layer.  In a Gmail deployment allow the required SMTP endpoint and DNS, not arbitrary network access.  Secrets are visible to privileged host operators, not intended for the model.
- Put request-rate limits, request deadlines, and body limits on the proxy or another trusted upstream component; the gateway has no durable cross-replica state.  In particular, disable automatic proxy retries on POST requests.
- The image runs as UID/GID 10001, has no writable application state, and includes a local health check.  Compose drops capabilities and uses a read-only root filesystem.  Uvicorn limits concurrent connections and disables access logs.
- The application's event logs go to stderr through Uvicorn and include only the generated request ID, outcome status, and fixed code.  Container/proxy logging is operator-managed and may persist outside the application.  Do not log authorization headers, request bodies, or attachment data at the proxy.
- No idempotency store: a repeated valid request sends a new message.  No application queue, retries, or delivery tracking.  Gmail or the configured relay owns downstream delivery.
- The health check is liveness only, not assurance that SMTP is operational.
- For strict reproducibility, pin the base image by a verified registry digest when adopting the project and perform dependency/image vulnerability and license review before deploying.  No license is assigned by this scaffold; choose one as repository owner.

## Coding standards and governance

This repository adopts released standards from
[wesley-dean/coding_standards](https://github.com/wesley-dean/coding_standards).
The complete, committed snapshot is under [doc/standards/](doc/standards/);
[.codingstandardrc](.codingstandardrc) records the exact release and archive
SHA-256 digest.  Applicable standards are governing requirements, subject to
accepted repository-specific ADRs and explicit local policy.  The complete
library includes language-specific material that may not apply to this project,
and its examples are illustrative unless an applicable standard says otherwise.

Read the [current decisions](doc/adr/README.md), relevant ADRs, and applicable
standards before making changes.  Do not alter the imported standards locally;
record project-specific refinements through the repository's governance process.

## Agent integrations

See [Agent integrations](doc/integrations/README.md) for configuring Open WebUI
with Open Terminal and OpenClaw, including a shared command, example skill,
credential isolation, and verification procedures.

## Development and testing

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -v
```

Tests use unittest, FastAPI's in-process test client, and mocked SMTP transports.  Tests cover optional bearer authentication, MIME attachment byte round-trips, malformed inputs, size/count limits, and transmission through one mocked SMTP DATA command.  No real mailbox, SMTP credentials, network service, or Docker daemon is required to run the tests.  Run them before every change.  A live Gmail integration test should use a dedicated test account and authorized destination; none is required for the default suite.

To run outside Docker, populate the environment using a trusted external mechanism and execute:

```bash
uvicorn email_api.app:app_from_env --factory --host 127.0.0.1 --port 8080 --no-access-log
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for decisions and scope.
