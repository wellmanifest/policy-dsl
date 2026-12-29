# Ticket 044: Add inert service-composition Policy DSL profile for multi-stage scheduling

- **ID**: ticket-044
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29

## Goal and scope

Deliver the Atlas r6.49 **Service-Composition (`Fabless / CoTutorial — złożona usługa i czas`)**
inert Policy DSL profile (`walidacja/r649/adoption/Service-Composition/PLAN.md`
and `source/kitchen-example.json`) following the `profiles/offer-studio`
convention, with exact SHA-256 digests registered in `dsl-manifest.json`.

Non-goals:
- No provider booking, payment collection, shipping, insurance purchase, or
  execution authority (`execution_authority: false`, `auto_book: false`).
- No Policy DSL grammar or existing schema changes.
- No edits to `tests/policy_dsl_check.py`, `tests/test_policy_dsl.py`, or
  `.governance/*`.
- No new canonical Atlas IDs.

## Acceptance criteria

- [x] AC-01: `profiles/service-composition/service-composition.policy` passes
  `policy_dsl_check.py validate` and forbids `BOOK_PROVIDER` and
  `COLLECT_PAYMENT`.
- [x] AC-02: `profiles/service-composition/reference_engine.py` evaluates DAG
  handoffs, partial orders, half-open UTC + IANA DST/holiday windows, parallel
  stages, provider capacity, quote TTL, optional add-ons, and revision/price
  reapproval deterministically.
- [x] AC-03: Zero-skip tests in `tests/test_service_composition_profile.py`
  cover all 9 Atlas r6.49 Etap 1 scenarios; `dsl-manifest.json`,
  `tests/test_manifest.py`, and `tests/test_validation_path.py` stay aligned.

## Verification commands

- `ruff check profiles/service-composition/reference_engine.py tests/test_service_composition_profile.py`
- `PYTHONDONTWRITEBYTECODE=1 python3 tests/policy_dsl_check.py validate profiles/service-composition/service-composition.policy`
- `PYTHONDONTWRITEBYTECODE=1 python3 tests/policy_dsl_check.py self-test`
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v`
- `PYTHONDONTWRITEBYTECODE=1 ./project/governance-check.sh`
