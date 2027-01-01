# 8. Adopt released coding standards

Date: 2027-01-01

## Status

Accepted

## Intent and Documentation Posture

This decision records the initial adoption of a verified external standards
release and establishes its role in repository governance.  Adoption does not
assert that every existing implementation or GitHub setting conforms to the
newly adopted requirements.  Verification of implementation conformance is
separate from verification of the imported snapshot.

## Context

HTTP-to-SMTP is a deterministic gateway that accepts email submission requests
from authorized callers, including automation and agent tool adapters.  The
project's architecture and security boundaries are recorded in
[ARCHITECTURE.md](../../ARCHITECTURE.md).  The repository also has formal
template-derived ADRs addressing epistemic honesty and distributed rulesets.

Shared coding standards provide a repeatable way to govern future work,
including security, testing, documentation, development, and release
practices, while avoiding a project-specific copy of each individual standard.
The existing application architecture remains deliberate local policy.

## Decision Drivers

- Establish reproducible provenance and inspectable, version-specific governance.
- Make applicable requirements discoverable to contributors and coding agents.
- Preserve accepted local decisions and the service's stateless security boundary.
- Avoid adding update machinery or implicitly changing the development workflow.
- Distinguish adoption from evidence of implementation compliance.

## Decision

Adopt the complete verified `coding_standards@v3.2.2` release as an externally
managed snapshot at `doc/standards/`.  Record the source, concrete version,
release-archive digest, and destination in `.codingstandardrc`.  Future updates
replace that snapshot as a unit through review; repository-specific exceptions
must not be implemented by editing the imported standards.

Applicable shared standards are governing requirements.  General and
cross-cutting standards apply where relevant, and language-specific standards
apply to maintained content in that language.  Examples are illustrative
unless an applicable standard states otherwise.  Accepted local ADRs and
explicit repository policies refine or supersede shared requirements where
necessary.  Existing decisions in [ARCHITECTURE.md](../../ARCHITECTURE.md)
remain application policy, not a claim of project-wide compliance.

The opt-in three-phase development profile is not activated by this adoption.
The baseline development workflow remains applicable; the maintainer may
separately opt in through a reviewed governance change.  No branch protections
or other GitHub settings are changed by committing the snapshot.

### Existing deployment boundaries

The existing deployment policy uses HTTPS for network-accessible API traffic
at the reverse proxy and permits direct HTTP for trusted loopback testing.
Loopback HTTP is a documented narrow exception for local development and health
checks; the preferred stronger control is authenticated HTTPS.  Binding local
test endpoints to loopback, avoiding real credentials and message contents in
tests, and requiring encrypted transport at external trust boundaries limit
exposure.  A compromised host or misconfigured proxy can still expose plaintext
traffic or credentials.  Any additional plaintext hop across a network trust
boundary requires a separately reviewed exception and compensating controls.

The existing operator-configured unauthenticated mode is restricted to
deliberately controlled deployments with equivalent access controls or trusted
loopback testing, not a recommendation for unrestricted network access.  The
SMTP plaintext mode remains limited to a trusted internal relay when
transport encryption is not needed, and SMTP authentication without TLS
remains prohibited.  A network observer could otherwise read or alter
unencrypted messages, and topology alone does not establish authority.
Reconsider these compromises when network exposure, infrastructure trust,
credential use, or the threat model changes.  Review and acceptance of this
ADR do not verify actual deployment controls.

## Considered Alternatives

- Refer to the upstream default branch without importing the release.  This
  would make governing requirements change independently of reviewed project
  history and would weaken reproducibility.
- Import only currently applicable documents.  This would require a local
  selection mechanism and risk omitting cross-cutting requirements or future
  applicability.
- Automatically fetch or update standards during builds or CI.  This
  would add network and update dependencies to the consuming repository
  and could change governing requirements outside the review boundary.

## Consequences

- Contributors have the complete release available for review without a
  network fetch during ordinary development.
- Updates require a deliberate review of the complete snapshot and provenance.
- Local decisions remain reviewable and do not silently change imported files.
- Existing implementation compliance, including complete security review,
  dependency pinning, CI gates, and ADR history outside the formal ADR directory,
  is not established by this adoption.

## Open Questions and Follow-Ups

Evaluate applicable implementation and security requirements separately when
the maintainer authorizes a conformance review.  Review the deployment
compromises when their documented review triggers occur.

## Related Decisions

- [ADR-000](ADR-000-capability-scope-and-epistemic-honesty.md) governs capability,
  evidence, and epistemic integrity.
- [ADR-001](ADR-001-distribute-repository-rulesets.md) distinguishes checked-in
  ruleset recipes from installed GitHub enforcement.
- [Application architecture](../../ARCHITECTURE.md) records the existing
  service-specific decisions.
