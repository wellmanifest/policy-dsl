# Ticket 034: Add Policy DSL v1.1 declarative blocks, named args, and registry operators

- **ID**: ticket-034
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-14

## Goal and scope

Extend `wellmanifest/policy-dsl` with backward-compatible v1.1 grammar and IR
(`wellmanifest.policy/ir/v1.1`) supporting `SOURCE`/`PROJECTION`/`PROFILE`/`DEFAULTS`
`... END` declarative blocks, named directive arguments (`KEY = expr`), `NULL`
literals, deterministic match operators (`STARTS_WITH`, `ENDS_WITH`, `GLOB`,
`SUBSET`), and closed pure built-in functions (`COUNT`, `UNIQUE`, `HAS_FIELDS`,
`ALL_HAVE`, `LEN`). Keep existing `wellmanifest.policy/ir/v1` unchanged for all v1
documents.

## Acceptance criteria

- [x] AC-01: `spec/policy-dsl.ebnf`, `spec/POLICY_DSL.md`, `schemas/policy-ir.v1_1.schema.json`, and `spec/policy-dsl-registry-candidate.v1.gbnf` define closed, inert v1.1 semantics while preserving v1 untouched.
- [x] AC-02: `tests/policy_dsl_check.py` and `tests/test_policy_dsl.py` validate v1.1 fixtures, reject invalid blocks/unknown calls/duplicate args, and pass all existing v1 tests.
- [x] AC-03: `dsl-manifest.json` digests and conformance examples match all artifacts and `./project/governance-check.sh` passes.
