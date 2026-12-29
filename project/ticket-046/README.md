# Ticket 046: Disambiguate Policy DSL compaction audit DockURI ID

- **ID**: ticket-046
- **Owner**: antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: `SESSION_EXECUTION_AUTHORIZATION` (Atlas r6.54 Lane C `kontynuuj`)

## Goal and scope

Resolve the bare logical-name collision on `audit_compaction` between
`wellmanifest/policy-dsl` and `wellmanifest/lifecycle` at the source DockURI
manifest (`profiles/dockuri.json`) by renaming `id`/`name` to
`audit_policy_dsl_compaction` while preserving the already-unique URI
`proc://wellmanifest-policy-dsl/audit-compaction/v1`, `runtimeRef`
(`tests/policy_dsl_check.py:audit_compaction`), closed input schema, and
zero-authority posture. Update `tests/test_dockuri_manifest.py` accordingly.

## Acceptance criteria

- [ ] AC-01: `profiles/dockuri.json` parses strictly, declares `id`/`name` `audit_policy_dsl_compaction` with URI `proc://wellmanifest-policy-dsl/audit-compaction/v1` and tag `canonical-provider-policy-dsl`, removes bare `audit_compaction`, and preserves `grants_execution_authority: false`.
- [ ] AC-02: `tests/test_dockuri_manifest.py` asserts absence of `audit_compaction`, verifies the new metadata, smoke-invokes `audit_policy_dsl_compaction`, and passes with zero skips and zero `ruff` errors; `tests/policy_dsl_check.py self-test` reports `POLICY-CONFORMANCE-PASS`.
- [ ] AC-03: `./project/governance-check.sh` reports `GOV-PASS`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
