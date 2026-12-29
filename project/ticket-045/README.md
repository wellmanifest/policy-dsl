# Ticket 045: Add read-only DockURI catalog manifest for Policy DSL and service composition

- **ID**: ticket-045
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: VALIDATION
- **Created**: 2026-12-29

## Goal and scope

Add `profiles/dockuri.json` (`wellmanifest.dockuri/manifest/v1`,
`catalog_only_no_execution_grant`, `grants_execution_authority: false`)
declaring 5 pure Policy DSL and inert service-composition callables, plus
zero-skip conformance tests in `tests/test_dockuri_manifest.py`. Does not touch
`dsl-manifest.json`, `VERSION`, `tests/policy_dsl_check.py`, or foreign
worktrees (`ticket-030`, `ticket-040`).

## Acceptance criteria

- [x] AC-01: `profiles/dockuri.json` declares 5 unique closed pure operations with `grants_execution_authority: false`.
- [x] AC-02: `tests/test_dockuri_manifest.py` verifies strict JSON, secret-freedom, parameter-name parity, callable resolution, and smoke parse of `service-composition.policy`.
- [x] AC-03: `ruff check`, `unittest discover`, `policy_dsl_check.py self-test`, and `./project/governance-check.sh` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
