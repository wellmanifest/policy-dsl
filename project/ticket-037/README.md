# Ticket 037: Validation path of a domain profile (P-02)

- **ID**: ticket-037
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-23

## Goal and scope

Scope task P-02 from the package `Scope-Ecosystem-2026-12-23`: document the path parse →
`validate_candidate` → domain validation → evaluation, and pin the checker version.

The task lists one path. The code has two: `validate_candidate` is the boundary for
generated policies and rejects every published policy of this repository. The document
states both paths and the tests keep them apart. No behavior changes.

## Acceptance criteria

- [x] AC-01: Separate tests prove syntax, rejection of unknown names, the business matrix and the absence of effects.
- [x] AC-02: The document says how an external profile pins the checker.
- [x] AC-03: The checker and the profiles are unchanged.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
