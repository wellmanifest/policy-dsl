# Ticket 042: Pin the DSL manifest to a revision it conforms to

- **ID**: ticket-042
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-26

## Goal and scope

Scope task `wellmanifest/policy-dsl/manifest-migration-01`. The manifest names `wellmanifest/dsl@0e088f9e`,
whose schema does not know the field `llm.decisionProtocol` that the manifest carries. Name `c9b44856`, the
current revision, which requires the field. Schema identifiers and namespaces stay as they are.

## Acceptance criteria

- [x] AC-01: The manifest has no errors against the schema revision it names.
- [x] AC-02: `dsl_check.py validate` from that revision passes and every artifact digest is current.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
