# Architecture decisions

## Current Decisions

### ADR-000: Capability Scope, Epistemic Honesty, and Separation of Concerns

The foundational decision requires accuracy and evidence over agreeableness or
convenience.  It requires explicit capability boundaries and treats separation
of concerns as a correctness property.  Report uncertainty and actual
verification evidence instead of implying work or guarantees that are not
established.  See [ADR-000](ADR-000-capability-scope-and-epistemic-honesty.md).

### ADR-001: Distribute repository rulesets with the template

Portable ruleset recipes are kept in version control without source repository
identifiers.  Administrators explicitly install baseline protections and enable
the separate test-gate recipe only when its expected check is available.
Checked-in recipes do not establish effective GitHub enforcement, and the
repository does not embed privileged provisioning credentials.
See [ADR-001](ADR-001-distribute-repository-rulesets.md).

### ADR-008: Adopt released coding standards

The complete released standards snapshot and verified provenance are committed
as reviewed project governance.  Apply applicable standards while respecting
explicit local decisions; do not edit the imported snapshot to encode
exceptions.  The existing application and its documented constraints remain
in force, and adoption does not establish implementation conformance or activate
the optional three-phase workflow.
See [ADR-008](ADR-008-adopt-released-coding-standards.md).

The separate [application architecture](../../ARCHITECTURE.md) records the
service's existing architectural decisions and should be read alongside this
formal ADR corpus when relevant.

<!-- adrctl-generated-footer -->

## Complete ADR inventory

- [ADR-000: Capability Scope, Epistemic Honesty, and Separation of Concerns](ADR-000-capability-scope-and-epistemic-honesty.md)
- [ADR-001: Distribute repository rulesets with the template](ADR-001-distribute-repository-rulesets.md)
- [ADR-008: Adopt released coding standards](ADR-008-adopt-released-coding-standards.md)
