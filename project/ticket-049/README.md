# Ticket 049: Pin P-02 validation evidence to source merge

- **ID**: ticket-049
- **Owner**: tom-sapletta-com (delegated: agent:gemini)
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29

## Goal and scope

Pin `docs/evidence/PR-45.json` `fixture_files["tests/test_validation_path.py"]` to the exact historical blob SHA-256 at reviewed merge commit `a2c506aa4987f884d441635da3915345443564f2` (`ef2d589144a1f8da2fdc58cf703998a59b8328db818e93f90b1ba5bf15e979e4`, instead of the later PR #53 digest `4501a946...`), and add `tests/test_pr45_evidence.py` to enforce exact merge-commit blob pinning without modifying manifest-pinned tests or granting acceptance/execution authority.

## Acceptance criteria

- [x] AC-01: `docs/evidence/PR-45.json` matches exact historical blob SHA-256 digests at merge commit `a2c506aa4987f884d441635da3915345443564f2`, verified by `tests/test_pr45_evidence.py` and full unit test suite.
- [x] AC-02: `./project/governance-check.sh` passes (`GOV-PASS`) and `wellman check` reports `0` errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
