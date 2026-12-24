# Ticket 040: Replace placeholder adoption records with verifiable ones

- **ID**: ticket-040
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-24

## Goal and scope

Scope task `wellmanifest/policy-dsl/np-pin-01`. `.governance/standard-adoption.json` claimed seven
standards, up to S4, at the placeholder revision `aaaa…`, for which GitHub answers 422. The managed lock
already has the right pin: new-project 0.20.32, `b6ba9c21`, the commit of tag `v0.20.32`.
Record only the standards with a managed lock, at the level that local files prove. No pin moves.

## Acceptance criteria

- [x] AC-01: Every recorded revision and version equals a managed lock and exists upstream.
- [x] AC-02: No S3 or S4 claim rests on a local file; missing standards are reported by the audit.
- [x] AC-03: A test refuses placeholder revisions and digests that differ from the files.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
