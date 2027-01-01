# Architecture decisions (initial scaffold)

## ADR-001: HTTP-to-SMTP boundary

The service accepts intent and message content, not delivery authority.  The trusted tool adapter sends JSON (with bearer authentication when configured); the API validates all input under operator-defined policy.  Sender identity, SMTP endpoint, credentials, and recipient rules cannot be changed via requests.

## ADR-002: Stateless Twelve-Factor deployment

Read configuration once at startup from environment.  Optional injected secrets are strictly read-only.  Use a disposable container, a port-bound HTTP service, no data volume, no database, no filesystem writes for application data, no queue, and event logs on the process stream.  Multiple replicas do not need to coordinate.  Configuration changes require replacing or restarting instances.

## ADR-003: One SMTP transaction per request

The SMTP provider owns downstream routing, retry, and delivery.  The gateway makes one attempt and returns acceptance, rejection, failure before DATA, or uncertain outcome.  It does not automatically retry; uncertain outcomes must not be treated as definite failures.  Duplicate suppression cannot be guaranteed without shared persistent state.

## ADR-004: Secure defaults and narrow scope

Explicit recipients disabled by default; aliases double as an allowlist.  Optional explicit domains are exact matches.  In v0.2.0 bearer authentication is conditional on the presence of an operator-configured token and uses constant-time comparison when enabled.  An explicitly blank or malformed configured token is rejected at startup; authentication is strongly recommended for network-accessible deployments.  Authentication with an unencrypted SMTP connection is prohibited; STARTTLS or implicit TLS validates remote certificates and names.  Input is bounded; no caller-controlled sender, SMTP host, arbitrary headers, inbound processing, shell execution, or AI dependencies.  Network policy and upstream rate limiting are infrastructure responsibilities.

## ADR-005: Implementation

Python 3.12, FastAPI and Uvicorn for HTTP, Python's standard email/ssl/smtplib modules for SMTP submission, and unittest with test doubles for offline validation.  SMTP work runs on a thread rather than blocking the HTTP event loop.  Runtime and test requirements are pinned to versions present in the development environment.  The container uses a version-tagged Python slim image; a digest pin, dependency refresh process, vulnerability scans, and live Gmail smoke test are deferred to repository adoption.

No user account, Gmail credentials, or external delivery service was used to validate this scaffold.

## ADR-006: In-memory attachments (v0.2.0)

Keep the existing JSON request and add an optional attachments array.  Transport file bytes as canonical Base64; the gateway decodes and uses the standard email library to create MIME attachment parts.  Existing messages without attachments remain plain text.  Enforce the raw HTTP request limit, decoded bytes per attachment, aggregate decoded bytes, and attachment count before SMTP submission.  No paths, URL downloads, disk spooling, or content-type parameters are accepted.  A trusted caller must authorize access to any files it supplies.  The gateway does not perform malware scanning.  SMTP providers retain their normal attachment and message-size policy.  Request limits and infrastructure concurrency controls bound memory pressure.

## ADR-007: Optional bearer authentication (v0.2.0)

When neither API_TOKEN nor API_TOKEN_FILE is present, allow message submissions without an authorization header.  A configured token is required on every submission and validated before consuming the request body.  Reject empty, invalid, unreadable, or mutually exclusive token configuration at startup rather than silently disabling authentication.  Keep health and OpenAPI metadata unauthenticated, and advertise optional authentication in the OpenAPI schema only when disabled.  The deployment example continues to encourage a secure random token; any anonymous deployment must have suitable infrastructure access controls.
