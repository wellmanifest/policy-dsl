#!/usr/bin/env python3
"""Reference evaluator for the inert offer-studio Policy DSL profile.

The evaluator maps a closed request to facts and returns a closed descriptive
decision. It never publishes an offer, collects a payment, records an approval
or executes a policy directive.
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
POLICY_PATH = ROOT / "profiles/offer-studio/offer-studio.policy"
CHECKER_PATH = ROOT / "tests/policy_dsl_check.py"

POLICY_IDENTITY = {"name": "OFFER_STUDIO", "version": 1, "policy": "offer.studio/policy/v1"}
REQUEST_SCHEMA = "offer.studio/request/v1"
DECISION_SCHEMA = "offer.studio/decision/v1"

# Request fact -> policy symbol, and request value -> policy value.
FACT_SYMBOLS = {
    "client_data_confirmed": "CLIENT_DATA",
    "staging_ready": "STAGING",
    "capacity_confirmed": "CAPACITY",
}
FACT_VALUES = {True: "CONFIRMED", False: "REJECTED", None: "MISSING"}

SYMBOLS = {*FACT_SYMBOLS.values(), "CURRENT_REVISION", "APPROVED_REVISION"}
LITERALS = {*FACT_VALUES.values(), ""}
RULES = {
    "OFFER-WAITING",
    "OFFER-BLOCKED",
    "OFFER-READY",
    "APPROVAL-NONE",
    "APPROVAL-CURRENT",
    "APPROVAL-CHANGED",
}
RECORDS = {
    "OFFER_STATUS": {"WAITING_INPUT", "BLOCKED", "READY_FOR_HUMAN_REVIEW"},
    "APPROVAL_STATUS": {"NOT_APPROVED", "CURRENT", "REAPPROVAL_REQUIRED"},
}
REQUIRE_VALUES = {
    "CONFIRMED_INPUT",
    "BLOCKER_RESOLVED",
    "HUMAN_REVIEW",
    "CUSTOMER_APPROVAL",
    "CUSTOMER_REAPPROVAL",
}
FORBIDDEN_OPCODES = ["COLLECT_PAYMENT", "PUBLISH_OFFER"]


class OfferStudioError(ValueError):
    """Raised when the profile cannot produce a deterministic decision."""


def _load_policy_checker() -> Any:
    spec = importlib.util.spec_from_file_location("policy_dsl_check_offer_studio", CHECKER_PATH)
    if spec is None or spec.loader is None:
        raise OfferStudioError(f"cannot load Policy DSL checker from {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load_policy_checker()


def _exact_keys(value: Any, expected: Iterable[str], label: str) -> None:
    if not isinstance(value, dict):
        raise OfferStudioError(f"{label} must be an object")
    actual, wanted = set(value), set(expected)
    if actual != wanted:
        raise OfferStudioError(
            f"closed {label}: unknown={sorted(map(str, actual - wanted))}, missing={sorted(wanted - actual)}"
        )


def _revision(value: Any, label: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise OfferStudioError(f"{label} must be sha256:<64 hex>")


def validate_request(request: Any) -> None:
    """Accept only a complete request; an unknown fact is null, never absent."""

    _exact_keys(request, ("schema", "offer_id", "current_revision", "approved_revision", "facts"), "request")
    if request["schema"] != REQUEST_SCHEMA:
        raise OfferStudioError("incompatible request schema")
    if not isinstance(request["offer_id"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", request["offer_id"]):
        raise OfferStudioError("invalid offer_id")
    _revision(request["current_revision"], "current_revision")
    if request["approved_revision"] is not None:
        _revision(request["approved_revision"], "approved_revision")
    _exact_keys(request["facts"], FACT_SYMBOLS, "facts")
    for name, value in request["facts"].items():
        if value is not None and not isinstance(value, bool):
            raise OfferStudioError(f"fact {name} must be true, false or null")


def map_facts(request: Mapping[str, Any]) -> dict[str, str]:
    """Map a valid request to the only symbols that the policy may read."""

    scope = {symbol: FACT_VALUES[request["facts"][name]] for name, symbol in FACT_SYMBOLS.items()}
    scope["CURRENT_REVISION"] = request["current_revision"]
    scope["APPROVED_REVISION"] = request["approved_revision"] or ""
    return scope


def _check_operand(node: Mapping[str, Any]) -> None:
    if node["node"] == "symbol":
        if node["name"] not in SYMBOLS:
            raise OfferStudioError(f"unknown symbol: {node['name']}")
    elif node["node"] != "literal":
        raise OfferStudioError(f"unsupported operand: {node['node']}")
    elif not isinstance(node["value"], str) or node["value"] not in LITERALS:
        raise OfferStudioError(f"unknown literal: {node['value']!r}")


def _check_condition(node: Mapping[str, Any]) -> None:
    if node["node"] == "unary" and node["operator"] == "NOT":
        _check_condition(node["operand"])
    elif node["node"] == "binary" and node["operator"] in {"AND", "OR"}:
        _check_condition(node["left"])
        _check_condition(node["right"])
    elif node["node"] == "binary" and node["operator"] in {"=", "!="}:
        _check_operand(node["left"])
        _check_operand(node["right"])
    else:
        raise OfferStudioError(f"unsupported condition: {node['node']} {node.get('operator')}")


def _descriptor(payload: Mapping[str, Any] | None, allowed: Iterable[str], opcode: str) -> str:
    if payload is None or payload["node"] != "symbol" or payload["name"] not in allowed:
        raise OfferStudioError(f"unsupported {opcode} descriptor")
    return payload["name"]


def _record(payload: Mapping[str, Any] | None) -> tuple[str, str]:
    items = payload["items"] if payload is not None and payload["node"] == "sequence" else []
    if len(items) == 2 and items[0]["node"] == "symbol" and items[1]["node"] == "literal":
        key, value = items[0]["name"], items[1]["value"]
        if isinstance(value, str) and value in RECORDS.get(key, ()):
            return key, value
    raise OfferStudioError("unsupported RECORD")


def validate_policy(ir: Mapping[str, Any]) -> None:
    """Check every rule, also a rule that the current request does not match."""

    if any(ir["document"].get(key) != value for key, value in POLICY_IDENTITY.items()):
        raise OfferStudioError("policy document identity is incompatible")
    for section in ("environment", "bindings", "assertions", "states", "transitions"):
        if ir[section]:
            raise OfferStudioError(f"the profile does not use {section}")
    if {rule["id"] for rule in ir["rules"]} != RULES:
        raise OfferStudioError(f"the profile requires rules {sorted(RULES)}")
    for rule in ir["rules"]:
        if rule["assertions"] or rule["next"]:
            raise OfferStudioError(f"unsupported block in {rule['id']}")
        _check_condition(rule["condition"])
        for action in [*rule["actions"], *rule["forbidden"]]:
            if action["guard"] is not None:
                raise OfferStudioError(f"unsupported guard in {rule['id']}")
        for action in rule["actions"]:
            if action["opcode"] == "RECORD":
                _record(action["payload"])
            elif action["opcode"] == "REQUIRE":
                _descriptor(action["payload"], REQUIRE_VALUES, "REQUIRE")
            else:
                raise OfferStudioError(f"unsupported opcode: {action['opcode']}")
        for action in rule["forbidden"]:
            if action["opcode"] not in FORBIDDEN_OPCODES:
                raise OfferStudioError(f"unsupported forbidden opcode: {action['opcode']}")
            _descriptor(action["payload"], {"OFFER"}, action["opcode"])


def _evaluate(node: Mapping[str, Any], scope: Mapping[str, str]) -> Any:
    """Evaluate a condition that validate_policy accepted."""

    if node["node"] == "literal":
        return node["value"]
    if node["node"] == "symbol":
        return scope[node["name"]]
    if node["node"] == "unary":
        return not _evaluate(node["operand"], scope)
    left, right = _evaluate(node["left"], scope), _evaluate(node["right"], scope)
    if node["operator"] == "AND":
        return left and right
    if node["operator"] == "OR":
        return left or right
    return (left == right) is (node["operator"] == "=")


def decide(request: Any) -> dict[str, Any]:
    """Return one inert decision for a closed request."""

    validate_request(request)
    try:
        ir = CHECK.parse(POLICY_PATH.read_text(encoding="utf-8"))
    except (OSError, CHECK.PolicyError) as error:
        raise OfferStudioError(f"offer-studio policy is invalid: {error}") from error
    validate_policy(ir)

    scope = map_facts(request)
    records: dict[str, str] = {}
    matched: list[str] = []
    required: list[str] = []
    forbidden: set[str] = set()
    for rule in ir["rules"]:
        if not _evaluate(rule["condition"], scope):
            continue
        matched.append(rule["id"])
        for action in rule["actions"]:
            if action["opcode"] == "REQUIRE":
                required.append(action["payload"]["name"])
                continue
            key, value = _record(action["payload"])
            if key in records:
                raise OfferStudioError(f"more than one rule records {key}")
            records[key] = value
        forbidden.update(action["opcode"] for action in rule["forbidden"])
    for key in RECORDS:
        if key not in records:
            raise OfferStudioError(f"the policy did not record {key}")
    if forbidden != set(FORBIDDEN_OPCODES):
        raise OfferStudioError("the policy lost the prohibition of payment or publication")

    facts = request["facts"]
    return {
        "schema": DECISION_SCHEMA,
        "input": {
            "offer_id": request["offer_id"],
            "current_revision": request["current_revision"],
            "approved_revision": request["approved_revision"],
            "facts": {name: facts[name] for name in FACT_SYMBOLS},
        },
        "offer": {
            "status": records["OFFER_STATUS"],
            "missing": [name for name in FACT_SYMBOLS if facts[name] is None],
            "rejected": [name for name in FACT_SYMBOLS if facts[name] is False],
        },
        "approval": {"status": records["APPROVAL_STATUS"]},
        "policy": {
            "document": ir["document"]["name"],
            "version": ir["document"]["version"],
            "matched_rules": matched,
            "required": required,
            "forbidden": list(FORBIDDEN_OPCODES),
        },
    }


def validate_decision(decision: Any) -> None:
    """Accept a decision only when its own input gives the same decision again."""

    _exact_keys(decision, ("schema", "input", "offer", "approval", "policy"), "decision")
    if not isinstance(decision["input"], dict) or "schema" in decision["input"]:
        raise OfferStudioError("invalid decision input")
    if decide({"schema": REQUEST_SCHEMA, **decision["input"]}) != decision:
        raise OfferStudioError("the decision does not match its input and the current policy")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise OfferStudioError("duplicate key in JSON object")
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
        sys.stderr.write(f"OFFER-STUDIO-001: {error}\n")
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
