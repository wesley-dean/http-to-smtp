# Validation record: v0.2.0

Executed in Python 3.12.16 using the included pinned dependency versions.

- 54 offline tests passed (36 original tests retained and 18 new tests).  They cover environment configuration, optional bearer authentication, alias authorization, strict HTTP JSON validation, message construction, attachment validation, count/individual/aggregate size limits, binary MIME encoding, SMTP TLS modes, mocked SMTP outcomes, and end-to-end HTTP-to-mocked-SMTP submission with attachments.
- Live loopback Uvicorn smoke test passed in both authentication modes: health returned 200; an unauthenticated invalid request returned 401 with a configured token and 422 without one.  No SMTP connection was attempted.
- Compose YAML parsed successfully; Docker-specific schema and Swarm deployment were not validated.
- The example environment configuration rejected the placeholder token and accepted an intentionally omitted token.
- The test suite was rerun from a clean extraction of the release archive.

Limitations:

- The environment had no Docker or Podman executable; no image was built or started.
- No fresh dependency installation from a package registry was attempted.  The requirements record the locally installed versions.
- The test suite passed with a Starlette warning that its httpx-backed test client is deprecated in favor of httpx2.  This is a test-only dependency; migration was not attempted.
- Gmail delivery, including provider-side attachment policy, was not tested.  No live SMTP credentials were supplied or used.
- No formal penetration test, dependency vulnerability scan, load/memory benchmark, or base-image digest verification was performed.
