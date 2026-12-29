# Plan: ticket-052

Close the 3 non-closed `outputSchema` definitions in `profiles/dockuri.json` (`parse_policy`, `audit_policy_dsl_compaction`, `decide_service_composition`) while preserving `authority: "catalog_only_no_execution_grant"`, `grants_execution_authority: false`, and all 5 operation IDs/URIs/`inputSchema` definitions.

Add recursive `_assert_closed_schema` validation and live return-shape parity checks in `tests/test_dockuri_manifest.py` with zero skips and zero changes to `tests/policy_dsl_check.py` or `profiles/service-composition/reference_engine.py`.
