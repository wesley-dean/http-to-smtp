# Changelog

## 0.2.0

- API bearer authentication is optional: required when API_TOKEN or API_TOKEN_FILE is configured.  Invalid or empty configured values fail startup.
- Add an optional JSON attachments array with canonical Base64 file content and optional MIME content type.
- Enforce configurable attachment count, per-file decoded size, aggregate decoded size, and encoded request size.  Attachment count zero disables attachments.
- Increase the default HTTP request limit from 64 KiB to 8 MiB.  Existing explicit limits still apply.
- Update OpenAPI, sample environment, documentation, and test coverage.

## 0.1.0

- Initial stateless, policy-constrained HTTP-to-SMTP service.
