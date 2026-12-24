# Ticket 038: Offer studio profile (P-01)

- **ID**: ticket-038
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-24

## Goal and scope

Scope task P-01 from the package `Scope-Ecosystem-2026-12-24-r5.2`: a separate
`offer-studio` profile with a closed request and decision, a fact mapping and decision
tests.

Two decisions differ from the package fixture. The fixture returns `WAITING_INPUT` for a
missing fact and for a negative one; here a negative fact returns `BLOCKED`, so
`WAITING_INPUT` always means missing data. The rules also forbid payment and publication
explicitly, instead of only leaving them out.

## Acceptance criteria

- [x] AC-01: Missing data has its own code `WAITING_INPUT`.
- [x] AC-02: A changed revision requires a new customer approval.
- [x] AC-03: Unknown symbols and directives are rejected.
- [x] AC-04: No decision allows a payment or a publication.
- [x] AC-05: The full test suite passes.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
