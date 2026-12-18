# Ticket 035: Allow lifecycle-only ticket closure commits in the governance gate

- **ID**: ticket-035
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-18

SESSION_EXECUTION_AUTHORIZATION: The trusted publication runner requested
implementation of admitted GitHub issue `wellmanifest/policy-dsl#38` for
`PLF-37351` against the frozen base `b0420981931d3260125bf1433136e21364b43997`.

## Goal and scope

Resolve `GOV-MATERIAL-001` carrier-only failures for substantively complete
tickets and reconcile the six stale `IN_PROGRESS` ticket projections so `main`
passes the governance gate again.

- Treat a change as material when every changed path is a
  `project/ticket-<id>/README.md` whose only edit is the status transition from
  an active status to `DONE` or `CANCELLED`.
- Stop the scheduled governance job from synthesizing a carrier-only
  `project/TICKETS.md` change that cannot be material.
- Close `ticket-025`, `ticket-026`, `ticket-027`, `ticket-028`, `ticket-029` and
  `ticket-031`, whose implementation commits are already integrated on `main`.
- Keep the frozen accepted base SHA `b0420981931d3260125bf1433136e21364b43997`
  in the delivery contract.

## Acceptance criteria

- [ ] AC-01: A lifecycle-only ticket closure commit no longer raises
  `GOV-MATERIAL-001`, while any additional README edit or non-ticket carrier
  change still does.
- [ ] AC-02: The six substantively complete tickets are projected as `DONE`, so
  the `integration` workstream active-ticket limit and scope-overlap checks pass.
- [ ] AC-03: A no-range scheduled governance run validates the repository without
  a synthetic carrier-only diff, and `project/governance-check.sh` passes on the
  delivered change.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
