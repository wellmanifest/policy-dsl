# Ticket 041: Device evaluator accepts the same integers as the schema

- **ID**: ticket-041
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-26

## Goal and scope

Scope task `wellmanifest/policy-dsl/p-02`, remaining part. The request schema accepts `5.0` as an integer
and refuses values over 3600. The reference evaluator did the opposite in both cases. It now follows the
schema, and `5` and `5.0` give the same decision bytes. The schema and the policy do not change.

## Acceptance criteria

- [x] AC-01: The evaluator accepts and refuses the same time values as `device-request.schema.json`.
- [x] AC-02: A whole float and the equal integer give byte-equal decisions.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
