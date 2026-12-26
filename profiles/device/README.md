# Device adopter profile

Status: experimental Policy DSL v1 profile (SEC-006).

The profile answers one question for one inert device request: which BLE and device
operation effects does the verified policy allow? It never scans BLE, connects to a
device, changes configuration, updates firmware or grants effect authority. Runtime
checks remain independent and must repeat the same decision behind their own
authorization boundary.

## Request

`schemas/device-request.schema.json` is closed. Every field is required.

| Request fact | Policy symbol | Values |
| --- | --- | --- |
| `ble_trust` | `BLE_TRUST` | `TRUSTED`, `UNTRUSTED`, `UNKNOWN` |
| `scan_ttl_seconds` | `SCAN_TTL_SECONDS` | integer from 0 to 3600 |
| `window_seconds` | `WINDOW_SECONDS_OBSERVED` | integer from 0 to 3600 |
| `operation_effect` | `OPERATION_EFFECT` | one closed effect name |
| `local_authority` | `LOCAL_AUTHORITY` | `true`, `false` |
| `consent` | `CONSENT` | `GRANTED`, `DENIED`, `MISSING` |

The closed operation effects are `BLE_SCAN`, `BLE_CONNECT`, `BLE_PAIR`,
`DEVICE_CONFIG` and `FIRMWARE_UPDATE`. A missing field, an unknown fact, an unknown
trust or consent value and an unknown effect are errors, so the profile fails closed
instead of guessing.

## Decision

The evaluator first derives a candidate set from `ALLOW` directives and a denied set
from `FORBID` directives. The allowed menu is `candidates - denied`, so a denied
effect always wins over an allowed one. The decision for the requested
`operation_effect` is `ALLOW`, `DENY` or `FAIL_CLOSED`.

| Condition | Effect |
| --- | --- |
| `BLE_TRUST = "UNKNOWN"` | `FAIL_CLOSED`; candidates, allowed menu and denied stay deterministic |
| `SCAN_TTL_SECONDS < 1` or `> 10` | `BLE_SCAN` is denied and `VALID_SCAN_TTL` is required |
| `WINDOW_SECONDS_OBSERVED != 10` | every effect is denied and `FRESH_TEN_SECOND_WINDOW` is required |
| `LOCAL_AUTHORITY = false` | every effect is denied and `LOCAL_AUTHORITY` is required |
| `CONSENT != "GRANTED"` | every effect is denied and `EXPLICIT_CONSENT` is required |
| `BLE_TRUST = "UNTRUSTED"` | only `BLE_SCAN` is a candidate; every other effect is denied |

A trusted request with a fresh 10s window, valid scan TTL, local authority and consent
candidates every effect. A rule that does not match is still checked, so an unknown
symbol, literal, opcode, descriptor or record value is an error.

## Files

- `device.policy`: the rules.
- `reference_engine.py`: the closed vocabulary, the fact mapping and the evaluator.
- `schemas/device-request.schema.json`, `schemas/device-decision.schema.json`.

This is a reviewed profile; see [`docs/VALIDATION_PATH.md`](../../docs/VALIDATION_PATH.md)
for the steps that apply.

## Use

```bash
python3 profiles/device/reference_engine.py decide --request request.json
```
