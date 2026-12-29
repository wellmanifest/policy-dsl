"""Reference evaluator for the inert service-composition Policy DSL profile.

Qualifies multi-stage service compositions, half-open UTC + IANA DST/holiday
windows, DAG handoffs, partial orders, provider capacity, quote TTL, optional
add-ons, and customer reapproval. Never books providers, collects payments,
issues policies, or executes directives.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "profiles/service-composition/service-composition.policy"
CHECKER_PATH = ROOT / "tests/policy_dsl_check.py"

POLICY_IDENTITY = {
    "name": "SERVICE_COMPOSITION",
    "version": 1,
    "policy": "service.composition/policy/v1",
}
REQUEST_SCHEMA = "service.composition/request/v1"
DECISION_SCHEMA = "service.composition/decision/v1"
AVAILABILITY_STATES = frozenset({"ESTIMATED", "PRELIMINARY", "CONFIRMED", "EXECUTED", "UNKNOWN"})
ADDON_KINDS = frozenset({"product", "service", "insurance"})

REQUEST_FIELDS = (
    "schema",
    "composition_id",
    "current_revision",
    "approved_revision",
    "approved_total",
    "currency",
    "timezone",
    "evaluated_at",
    "cost_limit",
    "holidays",
    "partial_order",
    "declared_external_inputs",
    "time_range",
    "stages",
    "addons",
    "customer_acceptance_required",
)
TIME_RANGE_FIELDS = ("start", "end", "semantics", "availability_status")
WINDOW_FIELDS = ("start", "end")
STAGE_FIELDS = (
    "id",
    "depends_on",
    "provider_ref",
    "duration_minutes",
    "lead_time_minutes",
    "buffer_minutes",
    "window",
    "inputs",
    "outputs",
    "acceptance",
    "price",
    "quote_expires_at",
    "availability_status",
    "capacity_available",
)
ADDON_FIELDS = ("id", "kind", "provider_ref", "price", "accepted", "terms_ref")

FACT_SYMBOLS = {
    "handoff_complete": "HANDOFF_COMPLETE",
    "time_coverage": "TIME_COVERAGE",
    "availability_state": "AVAILABILITY_STATE",
    "cost_within_limit": "COST_WITHIN_LIMIT",
    "capacity_ok": "CAPACITY_OK",
    "quote_fresh": "QUOTE_FRESH",
    "price_changed": "PRICE_CHANGED",
}
SYMBOLS = {*FACT_SYMBOLS.values(), "CURRENT_REVISION", "APPROVED_REVISION"}
LITERALS = {
    "CONFIRMED",
    "MISSING",
    "REJECTED",
    "CONFLICT",
    "UNKNOWN",
    "EXCEEDED",
    "STALE",
    "YES",
    "NO",
    "",
}
RULES = {
    "COMPOSITION-WAITING",
    "COMPOSITION-ALTERNATIVE",
    "COMPOSITION-READY",
    "APPROVAL-NONE",
    "APPROVAL-CURRENT",
    "APPROVAL-REAPPROVAL",
}
RECORDS = {
    "COMPOSITION_STATUS": {"WAITING_INPUT", "ALTERNATIVE_REQUIRED", "READY_FOR_CUSTOMER_APPROVAL"},
    "APPROVAL_STATUS": {"NOT_APPROVED", "CURRENT", "REAPPROVAL_REQUIRED"},
}
REQUIRE_VALUES = {
    "CONFIRMED_SCHEDULE_AND_QUOTES",
    "ALTERNATIVE_VARIANT",
    "CUSTOMER_APPROVAL",
    "CUSTOMER_REAPPROVAL",
}
FORBIDDEN_OPCODES = ["BOOK_PROVIDER", "COLLECT_PAYMENT"]

CONFLICT_ALTERNATIVES = {
    "slot_conflict": "reschedule_slot",
    "holiday_conflict": "reschedule_slot",
    "no_provider": "select_backup_provider",
    "capacity_exceeded": "select_backup_provider",
    "stale_quote": "refresh_stale_quote",
    "missing_handoff": "supply_missing_handoff",
    "cost_limit_exceeded": "adjust_budget_or_addons",
}

_REVISION_RE = re.compile(r"sha256:[0-9a-f]{64}")
_ID_RE = re.compile(r"[a-z0-9][a-z0-9._:-]{0,63}")
_CURRENCY_RE = re.compile(r"[A-Z]{3}")
_UTC_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class ServiceCompositionError(ValueError):
    """Raised when a service-composition request or policy is invalid."""


def _load_policy_checker() -> Any:
    spec = importlib.util.spec_from_file_location("policy_dsl_check_service_comp", CHECKER_PATH)
    if spec is None or spec.loader is None:
        raise ServiceCompositionError(f"cannot load Policy DSL checker from {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CHECK = _load_policy_checker()


def _exact_keys(value: Any, expected: Iterable[str], label: str) -> None:
    if not isinstance(value, dict):
        raise ServiceCompositionError(f"{label} must be an object")
    actual, wanted = set(value), set(expected)
    if actual != wanted:
        raise ServiceCompositionError(
            f"closed {label}: unknown={sorted(map(str, actual - wanted))}, "
            f"missing={sorted(wanted - actual)}"
        )


def _revision(value: Any, label: str) -> None:
    if not isinstance(value, str) or not _REVISION_RE.fullmatch(value):
        raise ServiceCompositionError(f"{label} must be sha256:<64 hex>")


def _parse_utc(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not _UTC_RE.fullmatch(value):
        raise ServiceCompositionError(f"{label} must be RFC3339 UTC timestamp ending in Z")
    return datetime.fromisoformat(value)


def _parse_decimal(value: Any, label: str) -> Decimal:
    if not isinstance(value, str) or not value.strip():
        raise ServiceCompositionError(f"{label} must be a non-negative decimal string")
    try:
        dec = Decimal(value)
    except InvalidOperation as exc:
        raise ServiceCompositionError(f"invalid decimal for {label}: {value!r}") from exc
    if not dec.is_finite() or dec < 0:
        raise ServiceCompositionError(f"{label} must be a finite non-negative decimal")
    return dec


def _non_empty_str(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ServiceCompositionError(f"{label} must be a non-empty string")


def _non_negative_int(value: Any, label: str) -> None:
    if type(value) is not int or value < 0:
        raise ServiceCompositionError(f"{label} must be a non-negative integer")


def _str_list(value: Any, label: str) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ServiceCompositionError(f"{label} must be a list of non-empty strings")


def _validate_window(value: Any, label: str) -> tuple[datetime, datetime]:
    _exact_keys(value, WINDOW_FIELDS, label)
    start = _parse_utc(value["start"], f"{label}.start")
    end = _parse_utc(value["end"], f"{label}.end")
    if start >= end:
        raise ServiceCompositionError(f"{label} must satisfy start < end")
    return start, end


def validate_request(request: Any) -> None:
    """Validate a closed ``service.composition/request/v1`` payload."""
    _exact_keys(request, REQUEST_FIELDS, "request")
    if request["schema"] != REQUEST_SCHEMA:
        raise ServiceCompositionError("incompatible request schema")
    if not isinstance(request["composition_id"], str) or not _ID_RE.fullmatch(
        request["composition_id"]
    ):
        raise ServiceCompositionError("invalid composition_id")
    _revision(request["current_revision"], "current_revision")
    if request["approved_revision"] is not None:
        _revision(request["approved_revision"], "approved_revision")
    if request["approved_total"] is not None:
        _parse_decimal(request["approved_total"], "approved_total")
    if not isinstance(request["currency"], str) or not _CURRENCY_RE.fullmatch(request["currency"]):
        raise ServiceCompositionError("currency must be 3 uppercase ISO letters")
    tz_name = request["timezone"]
    if not isinstance(tz_name, str) or not tz_name.strip():
        raise ServiceCompositionError("timezone must be a valid IANA name")
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ServiceCompositionError(f"unknown timezone: {tz_name!r}") from exc
    _parse_utc(request["evaluated_at"], "evaluated_at")
    if request["cost_limit"] is not None:
        _parse_decimal(request["cost_limit"], "cost_limit")
    holidays = request["holidays"]
    if not isinstance(holidays, list):
        raise ServiceCompositionError("holidays must be a list of YYYY-MM-DD strings")
    for entry in holidays:
        if not isinstance(entry, str) or not _DATE_RE.fullmatch(entry):
            raise ServiceCompositionError(f"invalid holiday date: {entry!r}")
        date.fromisoformat(entry)
    if type(request["partial_order"]) is not bool:
        raise ServiceCompositionError("partial_order must be boolean")
    _str_list(request["declared_external_inputs"], "declared_external_inputs")
    if request["customer_acceptance_required"] is not True:
        raise ServiceCompositionError("customer_acceptance_required must be true")

    _exact_keys(request["time_range"], TIME_RANGE_FIELDS, "time_range")
    tr_start = _parse_utc(request["time_range"]["start"], "time_range.start")
    tr_end = _parse_utc(request["time_range"]["end"], "time_range.end")
    if tr_start >= tr_end:
        raise ServiceCompositionError("time_range must satisfy start < end")
    if request["time_range"]["semantics"] != "half_open":
        raise ServiceCompositionError("time_range.semantics must be 'half_open'")
    if request["time_range"]["availability_status"] not in AVAILABILITY_STATES:
        raise ServiceCompositionError("invalid time_range.availability_status")

    stages = request["stages"]
    if not isinstance(stages, list) or not stages:
        raise ServiceCompositionError("stages must be a non-empty list")
    stage_ids: set[str] = set()
    by_id: dict[str, dict[str, Any]] = {}
    for index, stage in enumerate(stages):
        label = f"stages[{index}]"
        _exact_keys(stage, STAGE_FIELDS, label)
        sid = stage["id"]
        if not isinstance(sid, str) or not _ID_RE.fullmatch(sid):
            raise ServiceCompositionError(f"invalid {label}.id")
        if sid in stage_ids:
            raise ServiceCompositionError(f"duplicate stage id: {sid!r}")
        stage_ids.add(sid)
        by_id[sid] = stage
        _str_list(stage["depends_on"], f"{label}.depends_on")
        if stage["provider_ref"] is not None:
            _non_empty_str(stage["provider_ref"], f"{label}.provider_ref")
        _non_negative_int(stage["duration_minutes"], f"{label}.duration_minutes")
        _non_negative_int(stage["lead_time_minutes"], f"{label}.lead_time_minutes")
        _non_negative_int(stage["buffer_minutes"], f"{label}.buffer_minutes")
        if stage["window"] is not None:
            _validate_window(stage["window"], f"{label}.window")
        _str_list(stage["inputs"], f"{label}.inputs")
        _str_list(stage["outputs"], f"{label}.outputs")
        _non_empty_str(stage["acceptance"], f"{label}.acceptance")
        if stage["price"] is not None:
            _parse_decimal(stage["price"], f"{label}.price")
        if stage["quote_expires_at"] is not None:
            _parse_utc(stage["quote_expires_at"], f"{label}.quote_expires_at")
        if stage["availability_status"] not in AVAILABILITY_STATES:
            raise ServiceCompositionError(f"invalid {label}.availability_status")
        if stage["capacity_available"] is not None and type(stage["capacity_available"]) is not bool:
            raise ServiceCompositionError(f"{label}.capacity_available must be boolean or null")

    # Reject cyclic dependencies via DFS.
    color: dict[str, int] = {}

    def visit(node: str) -> None:
        color[node] = 1
        for dep in by_id[node]["depends_on"]:
            if dep not in by_id:
                continue
            state = color.get(dep, 0)
            if state == 1:
                raise ServiceCompositionError(f"cyclic stage dependency involving {dep!r}")
            if state == 0:
                visit(dep)
        color[node] = 2

    for sid in by_id:
        if color.get(sid, 0) == 0:
            visit(sid)

    addons = request["addons"]
    if not isinstance(addons, list):
        raise ServiceCompositionError("addons must be a list")
    addon_ids: set[str] = set()
    for index, addon in enumerate(addons):
        label = f"addons[{index}]"
        _exact_keys(addon, ADDON_FIELDS, label)
        aid = addon["id"]
        if not isinstance(aid, str) or not _ID_RE.fullmatch(aid):
            raise ServiceCompositionError(f"invalid {label}.id")
        if aid in addon_ids:
            raise ServiceCompositionError(f"duplicate addon id: {aid!r}")
        addon_ids.add(aid)
        if addon["kind"] not in ADDON_KINDS:
            raise ServiceCompositionError(f"invalid {label}.kind")
        _non_empty_str(addon["provider_ref"], f"{label}.provider_ref")
        _parse_decimal(addon["price"], f"{label}.price")
        if type(addon["accepted"]) is not bool:
            raise ServiceCompositionError(f"{label}.accepted must be boolean")
        _non_empty_str(addon["terms_ref"], f"{label}.terms_ref")


def _has_dst_transition(start_utc: datetime, end_utc: datetime, tz: ZoneInfo) -> bool:
    start_local = start_utc.astimezone(tz)
    end_local = end_utc.astimezone(tz)
    if start_local.utcoffset() != end_local.utcoffset():
        return True
    last_local = (end_utc - timedelta(microseconds=1)).astimezone(tz)
    prev_offset = start_local.utcoffset()
    cur_date = start_local.date() + timedelta(days=1)
    while cur_date <= last_local.date():
        sample = datetime(cur_date.year, cur_date.month, cur_date.day, 12, 0, tzinfo=tz)
        if sample.utcoffset() != prev_offset:
            return True
        prev_offset = sample.utcoffset()
        cur_date += timedelta(days=1)
    return False


def _window_dates_local(start_utc: datetime, end_utc: datetime, tz: ZoneInfo) -> set[str]:
    start_date = start_utc.astimezone(tz).date()
    end_date = (end_utc - timedelta(microseconds=1)).astimezone(tz).date()
    dates: set[str] = set()
    cur = start_date
    while cur <= end_date:
        dates.add(cur.isoformat())
        cur += timedelta(days=1)
    return dates


def _analyze_request(request: Mapping[str, Any]) -> dict[str, Any]:
    tz = ZoneInfo(request["timezone"])
    holidays = frozenset(request["holidays"])
    evaluated_at = _parse_utc(request["evaluated_at"], "evaluated_at")
    tr_start = _parse_utc(request["time_range"]["start"], "time_range.start")
    tr_end = _parse_utc(request["time_range"]["end"], "time_range.end")
    external_inputs = frozenset(request["declared_external_inputs"])
    partial_order = request["partial_order"]

    by_id = {stage["id"]: stage for stage in request["stages"]}
    conflicts: list[dict[str, str]] = []

    def add_conflict(kind: str, stage_id: str | None, detail: str) -> None:
        item = {"kind": kind, "detail": detail}
        if stage_id is not None:
            item["stage_id"] = stage_id
        conflicts.append(item)

    # 1. Handoff DAG and partial-order inputs.
    handoff_rejected = False
    for stage in request["stages"]:
        sid = stage["id"]
        available_inputs = set(external_inputs)
        for dep in stage["depends_on"]:
            if dep in by_id:
                available_inputs.update(by_id[dep]["outputs"])
            else:
                if not partial_order or not all(inp in external_inputs for inp in stage["inputs"]):
                    handoff_rejected = True
                    add_conflict(
                        "missing_handoff",
                        sid,
                        f"stage {sid!r} depends on external stage {dep!r} without declared inputs",
                    )
        for req_input in stage["inputs"]:
            if req_input not in available_inputs:
                handoff_rejected = True
                add_conflict(
                    "missing_handoff",
                    sid,
                    f"stage {sid!r} missing required handoff input {req_input!r}",
                )
    handoff_complete = "REJECTED" if handoff_rejected else "CONFIRMED"

    # 2. Half-open UTC + IANA DST/holiday time coverage.
    dst_observed = _has_dst_transition(tr_start, tr_end, tz)
    windows: dict[str, tuple[datetime, datetime]] = {}
    any_window_missing = False
    time_conflict = False
    for stage in request["stages"]:
        sid = stage["id"]
        raw_win = stage["window"]
        if raw_win is None:
            any_window_missing = True
            continue
        w_start, w_end = _validate_window(raw_win, f"stage {sid}.window")
        windows[sid] = (w_start, w_end)
        if _has_dst_transition(w_start, w_end, tz):
            dst_observed = True
        if w_start < tr_start or w_end > tr_end:
            time_conflict = True
            add_conflict(
                "slot_conflict",
                sid,
                f"stage {sid!r} window outside composition time_range",
            )
        needed_minutes = (
            stage["duration_minutes"] + stage["lead_time_minutes"] + stage["buffer_minutes"]
        )
        if (w_end - w_start) < timedelta(minutes=needed_minutes):
            time_conflict = True
            add_conflict(
                "slot_conflict",
                sid,
                f"stage {sid!r} window shorter than {needed_minutes} minutes",
            )
        if holidays and (_window_dates_local(w_start, w_end, tz) & holidays):
            time_conflict = True
            add_conflict(
                "holiday_conflict",
                sid,
                f"stage {sid!r} window overlaps local holiday",
            )

    for stage in request["stages"]:
        sid = stage["id"]
        if sid not in windows:
            continue
        w_start, _w_end = windows[sid]
        for dep in stage["depends_on"]:
            if dep in windows and windows[dep][1] > w_start:
                time_conflict = True
                add_conflict(
                    "slot_conflict",
                    sid,
                    f"stage {sid!r} starts before dependency {dep!r} ends",
                )

    if any_window_missing:
        time_coverage = "MISSING"
    elif time_conflict:
        time_coverage = "CONFLICT"
    else:
        time_coverage = "CONFIRMED"

    # 3. Availability state (window alone never confirms booking).
    confirmed_statuses = {"CONFIRMED", "EXECUTED"}
    if request["time_range"]["availability_status"] in confirmed_statuses and all(
        stage["availability_status"] in confirmed_statuses for stage in request["stages"]
    ):
        availability_state = "CONFIRMED"
    else:
        availability_state = "UNKNOWN"

    # 4. Provider assignment & capacity.
    cap_exceeded = False
    cap_missing = False
    for stage in request["stages"]:
        sid = stage["id"]
        if stage["provider_ref"] is None:
            cap_exceeded = True
            add_conflict("no_provider", sid, f"stage {sid!r} has no assigned provider")
        elif stage["capacity_available"] is False:
            cap_exceeded = True
            add_conflict("capacity_exceeded", sid, f"stage {sid!r} provider capacity exceeded")
        elif stage["capacity_available"] is None:
            cap_missing = True
    if cap_exceeded:
        capacity_ok = "EXCEEDED"
    elif cap_missing:
        capacity_ok = "MISSING"
    else:
        capacity_ok = "CONFIRMED"

    # 5. Quote TTL freshness.
    quote_missing = False
    quote_stale = False
    for stage in request["stages"]:
        sid = stage["id"]
        raw_exp = stage["quote_expires_at"]
        if raw_exp is None:
            quote_missing = True
            continue
        if _parse_utc(raw_exp, f"stage {sid}.quote_expires_at") <= evaluated_at:
            quote_stale = True
            add_conflict("stale_quote", sid, f"stage {sid!r} quote expired")
    if quote_missing:
        quote_fresh = "MISSING"
    elif quote_stale:
        quote_fresh = "STALE"
    else:
        quote_fresh = "CONFIRMED"

    # 6. Cost calculation (accepted optional add-ons only; declined never block).
    accepted_addons = [a["id"] for a in request["addons"] if a["accepted"] is True]
    declined_addons = [a["id"] for a in request["addons"] if a["accepted"] is False]
    price_missing = any(stage["price"] is None for stage in request["stages"])
    total_price: Decimal | None = None
    if price_missing:
        cost_within_limit = "MISSING"
    else:
        total_price = sum(
            (Decimal(stage["price"]) for stage in request["stages"]),
            start=Decimal(0),
        ) + sum(
            (Decimal(addon["price"]) for addon in request["addons"] if addon["accepted"] is True),
            start=Decimal(0),
        )
        cost_limit = Decimal(request["cost_limit"]) if request["cost_limit"] is not None else None
        if cost_limit is not None and total_price > cost_limit:
            cost_within_limit = "EXCEEDED"
            add_conflict(
                "cost_limit_exceeded",
                None,
                f"total {total_price} exceeds cost_limit {cost_limit}",
            )
        else:
            cost_within_limit = "CONFIRMED"

    price_changed = "NO"
    if (
        request["approved_total"] is not None
        and total_price is not None
        and Decimal(request["approved_total"]) != total_price
    ):
        price_changed = "YES"

    scope = {
        "HANDOFF_COMPLETE": handoff_complete,
        "TIME_COVERAGE": time_coverage,
        "AVAILABILITY_STATE": availability_state,
        "COST_WITHIN_LIMIT": cost_within_limit,
        "CAPACITY_OK": capacity_ok,
        "QUOTE_FRESH": quote_fresh,
        "PRICE_CHANGED": price_changed,
        "CURRENT_REVISION": request["current_revision"],
        "APPROVED_REVISION": request["approved_revision"] or "",
    }
    return {
        "scope": scope,
        "conflicts": conflicts,
        "dst_transition_observed": dst_observed,
        "total_price": None if total_price is None else format(total_price.normalize(), "f"),
        "accepted_addons": accepted_addons,
        "declined_addons": declined_addons,
    }


def _check_operand(node: Mapping[str, Any]) -> None:
    if node["node"] == "symbol":
        if node["name"] not in SYMBOLS:
            raise ServiceCompositionError(f"unknown symbol: {node['name']}")
    elif node["node"] != "literal":
        raise ServiceCompositionError(f"unsupported operand: {node['node']}")
    elif not isinstance(node["value"], str) or node["value"] not in LITERALS:
        raise ServiceCompositionError(f"unknown literal: {node['value']!r}")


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
        raise ServiceCompositionError(
            f"unsupported condition: {node['node']} {node.get('operator')}"
        )


def _descriptor(payload: Mapping[str, Any] | None, allowed: Iterable[str], opcode: str) -> str:
    if payload is None or payload["node"] != "symbol" or payload["name"] not in allowed:
        raise ServiceCompositionError(f"unsupported {opcode} descriptor")
    return payload["name"]


def _record(payload: Mapping[str, Any] | None) -> tuple[str, str]:
    items = payload["items"] if payload is not None and payload["node"] == "sequence" else []
    if len(items) == 2 and items[0]["node"] == "symbol" and items[1]["node"] == "literal":
        key, value = items[0]["name"], items[1]["value"]
        if isinstance(value, str) and value in RECORDS.get(key, ()):
            return key, value
    raise ServiceCompositionError("unsupported RECORD")


def validate_policy(ir: Mapping[str, Any]) -> None:
    """Validate every rule of the service-composition Policy DSL document."""
    if any(ir["document"].get(key) != value for key, value in POLICY_IDENTITY.items()):
        raise ServiceCompositionError("policy document identity is incompatible")
    for section in ("environment", "bindings", "assertions", "states", "transitions"):
        if ir[section]:
            raise ServiceCompositionError(f"the profile does not use {section}")
    if {rule["id"] for rule in ir["rules"]} != RULES:
        raise ServiceCompositionError(f"the profile requires rules {sorted(RULES)}")
    for rule in ir["rules"]:
        if rule["assertions"] or rule["next"]:
            raise ServiceCompositionError(f"unsupported block in {rule['id']}")
        _check_condition(rule["condition"])
        for action in [*rule["actions"], *rule["forbidden"]]:
            if action["guard"] is not None:
                raise ServiceCompositionError(f"unsupported guard in {rule['id']}")
        for action in rule["actions"]:
            if action["opcode"] == "RECORD":
                _record(action["payload"])
            elif action["opcode"] == "REQUIRE":
                _descriptor(action["payload"], REQUIRE_VALUES, "REQUIRE")
            else:
                raise ServiceCompositionError(f"unsupported opcode: {action['opcode']}")
        for action in rule["forbidden"]:
            if action["opcode"] not in FORBIDDEN_OPCODES:
                raise ServiceCompositionError(f"unsupported forbidden opcode: {action['opcode']}")
            _descriptor(action["payload"], {"COMPOSITION"}, action["opcode"])


def _evaluate(node: Mapping[str, Any], scope: Mapping[str, str]) -> Any:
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
    """Evaluate a closed service-composition request into one inert decision."""
    validate_request(request)
    try:
        ir = CHECK.parse(POLICY_PATH.read_text(encoding="utf-8"))
    except (OSError, CHECK.PolicyError) as error:
        raise ServiceCompositionError(f"service-composition policy is invalid: {error}") from error
    validate_policy(ir)

    analysis = _analyze_request(request)
    scope = analysis["scope"]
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
                raise ServiceCompositionError(f"more than one rule records {key}")
            records[key] = value
        forbidden.update(action["opcode"] for action in rule["forbidden"])
    for key in RECORDS:
        if key not in records:
            raise ServiceCompositionError(f"the policy did not record {key}")
    if forbidden != set(FORBIDDEN_OPCODES):
        raise ServiceCompositionError("the policy lost booking or payment prohibitions")

    comp_status = records["COMPOSITION_STATUS"]
    alternatives: list[str] = []
    if comp_status == "ALTERNATIVE_REQUIRED":
        seen: set[str] = set()
        for conflict in analysis["conflicts"]:
            alt = CONFLICT_ALTERNATIVES.get(conflict["kind"])
            if alt and alt not in seen:
                seen.add(alt)
                alternatives.append(alt)

    return {
        "schema": DECISION_SCHEMA,
        "input": request,
        "composition": {
            "status": comp_status,
            "total_price": analysis["total_price"],
            "currency": request["currency"],
            "dst_transition_observed": analysis["dst_transition_observed"],
            "accepted_addons": analysis["accepted_addons"],
            "declined_addons": analysis["declined_addons"],
            "conflicts": analysis["conflicts"],
            "alternatives": alternatives,
        },
        "approval": {"status": records["APPROVAL_STATUS"]},
        "execution_authority": False,
        "auto_book": False,
        "policy": {
            "document": ir["document"]["name"],
            "version": ir["document"]["version"],
            "matched_rules": matched,
            "required": required,
            "forbidden": list(FORBIDDEN_OPCODES),
        },
    }


def validate_decision(decision: Any) -> None:
    """Accept a decision only when re-evaluating its input matches byte-for-byte."""
    _exact_keys(
        decision,
        ("schema", "input", "composition", "approval", "execution_authority", "auto_book", "policy"),
        "decision",
    )
    if decide(decision["input"]) != decision:
        raise ServiceCompositionError("decision does not match its input and policy")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ServiceCompositionError("duplicate key in JSON object")
    return result


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    decide_parser = commands.add_parser("decide", help="evaluate one request file")
    decide_parser.add_argument("--request", type=Path, required=True)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        output = json.dumps(decide(_read_json(args.request)), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    except (OSError, ValueError) as error:
        sys.stderr.write(f"SERVICE-COMP-001: {error}\n")
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
