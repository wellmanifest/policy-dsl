# ticket-039: Add inert device Policy DSL profile and reference evaluator (SEC-006)

- **ID**: ticket-039
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION

## Goal and scope

An inert device Policy DSL profile and reference evaluator compute deterministic allowed menu, candidate sets, and deny-precedence decisions for BLE trust, scan TTL, 10s window, operation effects, local authority, and consent.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-40739; Willman request b8bdb589-0214-40f2-bbbd-e970276040dc; protected publication only.

## Acceptance criteria

- [x] AC-01: Closed device policy and reference evaluator encode BLE trust, scan TTL, 10s window, operation effects, local authority, and consent without executing side effects.
- [x] AC-02: Denied rules take precedence over allow rules and any unknown symbol, value, opcode, descriptor, or missing request field fails closed.
- [x] AC-03: Verified policies deterministically generate allowed menu and candidate sets matching test fixtures.
- [x] AC-04: Closed request and decision JSON schemas validate all valid and invalid device profile inputs and outputs.
- [x] AC-05: Manifest artifact digests, validation path count, and full unit test suite pass.

## Evidence

- `python3 tests/policy_dsl_check.py validate profiles/device/device.policy` -> `POLICY-VALIDATION-PASS`.
- `python3 -m unittest discover -s tests -p 'test_device_profile.py'` -> 17 tests pass, including every closed trust/consent/window/TTL/authority/effect combination, deny precedence and fail-closed tables.
- `python3 -m unittest discover -s tests -p 'test_manifest.py'` -> artifact digests and the published device profile pass.
- `python3 -m unittest discover -s tests -p 'test_validation_path.py'` -> four reviewed profiles parse and are not candidates.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
