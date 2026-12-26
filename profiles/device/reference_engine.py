#!/usr/bin/env python3
"""Reference evaluator for the inert device-adopter Policy DSL profile.

The evaluator maps a closed request to facts and returns a closed descriptive
decision with the candidate set, the allowed menu and the denied effects. It
never scans BLE, connects to a device, updates firmware or executes a policy
directive. Runtime, browser and firmware consumers must repeat the same checks
behind their own authorization boundary.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "profiles/device/device.policy"
CHECKER_PATH = ROOT / "tests/policy_dsl_check.py"

POLICY_IDENTITY = {"name": "DEVICE_ADOPTER", "version": 1, "policy": "device.adopter/policy/v1"}
REQUEST_SCHEMA = "device.adopter/request/v1"
DECISION_SCHEMA = "device.adopter/decision/v1"

TRUST_VALUES = ("TRUSTED", "UNTRUSTED", "UNKNOWN")
CONSENT_VALUES = ("GRANTED", "DENIED", "MISSING")
EFFECTS = ("BLE_CONNECT", "BLE_PAIR", "BLE_SCAN", "DEVICE_CONFIG", "FIRMWARE_UPDATE")
WINDOW_SECONDS = 10
SCAN_TTL_MIN_SECONDS = 1
SCAN_TTL_MAX_SECONDS = 10
# Upper bound of both time facts in schemas/device-request.schema.json.
FACT_MAX_SECONDS = 3600
INTEGER_FACTS = ("scan_ttl_seconds", "window_seconds")

# Request fact -> policy symbol.
FACT_SYMBOLS = {
    "ble_trust": "BLE_TRUST",
    "scan_ttl_seconds": "SCAN_TTL_SECONDS",
    "window_seconds": "WINDOW_SECONDS_OBSERVED",
    "operation_effect": "OPERATION_EFFECT",
    "local_authority": "LOCAL_AUTHORITY",
    "consent": "CONSENT",
}

SYMBOLS = set(FACT_SYMBOLS.values())
LITERALS = {
    *TRUST_VALUES,
    *CONSENT_VALUES,
    "GRANTED",
    "FAIL_CLOSED",
    SCAN_TTL_MIN_SECONDS,
    SCAN_TTL_MAX_SECONDS,
    WINDOW_SECONDS,
}
RULES = {
    "DEVICE-TRUST-TRUSTED",
    "DEVICE-TRUST-UNTRUSTED",
    "DEVICE-TRUST-UNKNOWN",
    "DEVICE-SCAN-TTL",
    "DEVICE-WINDOW",
    "DEVICE-LOCAL-AUTHORITY",
    "DEVICE-CONSENT",
}
RECORDS = {
    "ADOPTION_STATUS": {"FAIL_CLOSED"},
}
REQUIRE_VALUES = {
    "VALID_SCAN_TTL",
    "FRESH_TEN_SECOND_WINDOW",
    "LOCAL_AUTHORITY",
    "EXPLICIT_CONSENT",
}


class DevicePolicyError(ValueError):
    """Raised when the device profile cannot produce a deterministic decision."""


def _load_policy_checker() -> Any:
    spec = importlib.util.spec_from_file_location("policy_dsl_check_device", CHECKER_PATH)
    if spec is None or spec.loader is None:
        raise DevicePolicyError(f"cannot load Policy DSL checker from {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load_policy_checker()


def _exact_keys(value: Any, expected: Iterable[str], label: str) -> None:
    if not isinstance(value, dict):
        raise DevicePolicyError(f"{label} must be an object")
    actual, wanted = set(value), set(expected)
    if actual != wanted:
        raise DevicePolicyError(
            f"closed {label}: unknown={sorted(map(str, actual - wanted))}, missing={sorted(wanted - actual)}"
        )


def _integer(value: Any, label: str) -> int:
    """Return the integer that JSON Schema would accept here; 5.0 is the integer 5."""

    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= FACT_MAX_SECONDS:
        raise DevicePolicyError(f"{label} must be an integer from 0 to {FACT_MAX_SECONDS}")
    return value


def validate_request(request: Any) -> None:
    """Accept only a complete, closed request; unknown values fail closed."""

    _exact_keys(request, ("schema", "request_id", "facts"), "request")
    if request["schema"] != REQUEST_SCHEMA:
        raise DevicePolicyError("incompatible request schema")
    if not isinstance(request["request_id"], str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9-]{0,63}", request["request_id"]
    ):
        raise DevicePolicyError("invalid request_id")
    _exact_keys(request["facts"], FACT_SYMBOLS, "facts")
    facts = request["facts"]
    if facts["ble_trust"] not in TRUST_VALUES:
        raise DevicePolicyError(f"unknown ble_trust: {facts['ble_trust']!r}")
    if facts["consent"] not in CONSENT_VALUES:
        raise DevicePolicyError(f"unknown consent: {facts['consent']!r}")
    if facts["operation_effect"] not in EFFECTS:
        raise DevicePolicyError(f"unknown operation_effect: {facts['operation_effect']!r}")
    if not isinstance(facts["local_authority"], bool):
        raise DevicePolicyError("local_authority must be a boolean")
    for name in INTEGER_FACTS:
        _integer(facts[name], name)


def _canonical_facts(request: Mapping[str, Any]) -> dict[str, Any]:
    """Return the facts in policy order; equal requests give byte-equal decisions."""

    facts = request["facts"]
    return {
        name: _integer(facts[name], name) if name in INTEGER_FACTS else facts[name]
        for name in FACT_SYMBOLS
    }


def map_facts(request: Mapping[str, Any]) -> dict[str, Any]:
    """Map a valid request to the only symbols that the policy may read."""

    facts = _canonical_facts(request)
    return {symbol: facts[name] for name, symbol in FACT_SYMBOLS.items()}


def _check_operand(node: Mapping[str, Any]) -> None:
    if node["node"] == "symbol":
        if node["name"] not in SYMBOLS:
            raise DevicePolicyError(f"unknown symbol: {node['name']}")
    elif node["node"] != "literal":
        raise DevicePolicyError(f"unsupported operand: {node['node']}")
    elif not isinstance(node["value"], (str, int)) or isinstance(node["value"], bool):
        raise DevicePolicyError(f"unknown literal: {node['value']!r}")
    elif node["value"] not in LITERALS:
        raise DevicePolicyError(f"unknown literal: {node['value']!r}")


def _check_condition(node: Mapping[str, Any]) -> None:
    if node["node"] == "unary" and node["operator"] == "NOT":
        operand = node["operand"]
        if operand["node"] == "symbol":
            if operand["name"] not in SYMBOLS:
                raise DevicePolicyError(f"unknown symbol: {operand['name']}")
        else:
            _check_condition(operand)
    elif node["node"] == "binary" and node["operator"] in {"AND", "OR"}:
        _check_condition(node["left"])
        _check_condition(node["right"])
    elif node["node"] == "binary" and node["operator"] in {"=", "!=", "<", "<=", ">", ">="}:
        _check_operand(node["left"])
        _check_operand(node["right"])
    else:
        raise DevicePolicyError(f"unsupported condition: {node['node']} {node.get('operator')}")


def _descriptor(payload: Mapping[str, Any] | None, allowed: Iterable[str], opcode: str) -> str:
    if payload is None or payload["node"] != "symbol" or payload["name"] not in allowed:
        raise DevicePolicyError(f"unsupported {opcode} descriptor")
    return payload["name"]


def _record(payload: Mapping[str, Any] | None) -> tuple[str, str]:
    items = payload["items"] if payload is not None and payload["node"] == "sequence" else []
    if len(items) == 2 and items[0]["node"] == "symbol" and items[1]["node"] == "literal":
        key, value = items[0]["name"], items[1]["value"]
        if isinstance(value, str) and value in RECORDS.get(key, ()):
            return key, value
    raise DevicePolicyError("unsupported RECORD")


def validate_policy(ir: Mapping[str, Any]) -> None:
    """Check every rule, also a rule that the current request does not match."""

    if any(ir["document"].get(key) != value for key, value in POLICY_IDENTITY.items()):
        raise DevicePolicyError("policy document identity is incompatible")
    for section in ("environment", "bindings", "assertions", "states", "transitions"):
        if ir[section]:
            raise DevicePolicyError(f"the profile does not use {section}")
    if {rule["id"] for rule in ir["rules"]} != RULES:
        raise DevicePolicyError(f"the profile requires rules {sorted(RULES)}")
    for rule in ir["rules"]:
        if rule["assertions"] or rule["next"]:
            raise DevicePolicyError(f"unsupported block in {rule['id']}")
        _check_condition(rule["condition"])
        for action in [*rule["actions"], *rule["forbidden"]]:
            if action["guard"] is not None:
                raise DevicePolicyError(f"unsupported guard in {rule['id']}")
        for action in rule["actions"]:
            if action["opcode"] == "ALLOW":
                _descriptor(action["payload"], EFFECTS, "ALLOW")
            elif action["opcode"] == "RECORD":
                _record(action["payload"])
            elif action["opcode"] == "REQUIRE":
                _descriptor(action["payload"], REQUIRE_VALUES, "REQUIRE")
            else:
                raise DevicePolicyError(f"unsupported opcode: {action['opcode']}")
        for action in rule["forbidden"]:
            if action["opcode"] not in EFFECTS:
                raise DevicePolicyError(f"unsupported forbidden opcode: {action['opcode']}")
            if action["payload"] is not None:
                raise DevicePolicyError(f"unsupported forbidden payload: {action['opcode']}")


def _evaluate(node: Mapping[str, Any], scope: Mapping[str, Any]) -> Any:
    """Evaluate a condition that validate_policy accepted."""

    if node["node"] == "literal":
        return node["value"]
    if node["node"] == "symbol":
        return scope[node["name"]]
    if node["node"] == "unary":
        return not _evaluate(node["operand"], scope)
    left, right = _evaluate(node["left"], scope), _evaluate(node["right"], scope)
    operator = node["operator"]
    if operator == "AND":
        return left and right
    if operator == "OR":
        return left or right
    if operator == "=":
        return left == right
    if operator == "!=":
        return left != right
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


def decide(request: Any) -> dict[str, Any]:
    """Return one inert decision for a closed request."""

    validate_request(request)
    try:
        ir = CHECK.parse(POLICY_PATH.read_text(encoding="utf-8"))
    except (OSError, CHECK.PolicyError) as error:
        raise DevicePolicyError(f"device policy is invalid: {error}") from error
    validate_policy(ir)

    scope = map_facts(request)
    candidates: set[str] = set()
    denied: set[str] = set()
    records: dict[str, str] = {}
    matched: list[str] = []
    required: list[str] = []
    for rule in ir["rules"]:
        if not _evaluate(rule["condition"], scope):
            continue
        matched.append(rule["id"])
        for action in rule["actions"]:
            if action["opcode"] == "ALLOW":
                candidates.add(action["payload"]["name"])
            elif action["opcode"] == "REQUIRE":
                required.append(action["payload"]["name"])
            else:
                key, value = _record(action["payload"])
                if key in records:
                    raise DevicePolicyError(f"more than one rule records {key}")
                records[key] = value
        denied.update(action["opcode"] for action in rule["forbidden"])

    fail_closed = records.get("ADOPTION_STATUS") == "FAIL_CLOSED"
    if scope["BLE_TRUST"] == "UNKNOWN" and not fail_closed:
        raise DevicePolicyError("the policy did not mark unknown BLE trust as FAIL_CLOSED")
    allowed_menu = sorted(candidates - denied) if not fail_closed else []
    requested = request["facts"]["operation_effect"]
    if fail_closed:
        decision = "FAIL_CLOSED"
    elif requested in denied:
        decision = "DENY"
    elif requested in allowed_menu:
        decision = "ALLOW"
    else:
        decision = "DENY"

    return {
        "schema": DECISION_SCHEMA,
        "input": {
            "request_id": request["request_id"],
            "facts": _canonical_facts(request),
        },
        "decision": decision,
        "allowed_menu": allowed_menu,
        "candidates": sorted(candidates),
        "denied": sorted(denied),
        "policy": {
            "document": ir["document"]["name"],
            "version": ir["document"]["version"],
            "matched_rules": matched,
            "required": required,
            "forbidden": sorted(denied),
        },
    }


def validate_decision(decision: Any) -> None:
    """Accept a decision only when its own input gives the same decision again."""

    _exact_keys(
        decision,
        ("schema", "input", "decision", "allowed_menu", "candidates", "denied", "policy"),
        "decision",
    )
    if not isinstance(decision["input"], dict) or "schema" in decision["input"]:
        raise DevicePolicyError("invalid decision input")
    if decide({"schema": REQUEST_SCHEMA, **decision["input"]}) != decision:
        raise DevicePolicyError("the decision does not match its input and the current policy")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise DevicePolicyError("duplicate key in JSON object")
    return result


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    decide_parser = commands.add_parser("decide", help="evaluate one request file")
    decide_parser.add_argument("--request", type=Path, required=True)
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        output = _json(decide(_read_json(args.request)))
    except (OSError, ValueError) as error:
        sys.stderr.write(f"DEVICE-ADOPTER-001: {error}\n")
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
