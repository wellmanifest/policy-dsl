# Ticket 036: Reject malformed Policy DSL scalars and duplicate normative documents

- **ID**: ticket-036
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION: the owner requested autonomous execution of
idle Planfile tasks (`PDSL-003`, `wellmanifest/policy-dsl#40`). In
`tests/policy_dsl_check.py`, `validate_expression` and `validate_ir` raise
unhandled `TypeError` on unhashable malformed scalar fields (such as
`{"node": []}` or `{"node": "unary", "operator": [], ...}`), and
`extract_markdown` silently drops a second normative Policy DSL `DOCUMENT`
fence (even with `SCHEMA "wellmanifest.policy/v1"` or invalid content). Reject
malformed scalars deterministically with `PolicyError("POLICY-SEMANTIC-001")`,
reject duplicate normative Policy DSL documents with
`PolicyError("POLICY-SYNTAX-001")`, update `spec/POLICY_DSL.md` §3.2 to reflect
that rule, preserve intentional independent non-policy documents and
placeholder metadata, and refresh the affected artifact integrity digests in
`dsl-manifest.json`.

## Acceptance criteria

- [x] AC-01: Unhashable/malformed IR scalar fields in `validate_expression`,
      `validate_ir`, `_validate_environment_name_type`, and `_node_uses_v1_1`
      fail deterministically with `PolicyError("POLICY-SEMANTIC-001")` instead
      of `TypeError`.
- [x] AC-02: `extract_markdown` rejects duplicate normative Policy DSL `DOCUMENT`
      fences and mixed policy/external `SCHEMA` declarations while preserving
      independent external-schema `DOCUMENT` fences and `DOCUMENT <...>`
      placeholders; `spec/POLICY_DSL.md` §3.2 and `dsl-manifest.json`
      artifact digests match.
- [x] AC-03: `policy_dsl_check.py self-test`, `unittest discover -s tests`,
      `./project/governance-check.sh`, and `wellman check` pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
