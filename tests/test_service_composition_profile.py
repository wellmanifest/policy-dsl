"""Tests for the inert service-composition Policy DSL profile (Atlas r6.49)."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles/service-composition"
POLICY_TEXT = (PROFILE / "service-composition.policy").read_text(encoding="utf-8")


def _load_engine() -> Any:
    spec = importlib.util.spec_from_file_location(
        "service_composition_reference_engine", PROFILE / "reference_engine.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ENGINE = _load_engine()
REV_1 = "sha256:" + "1" * 64
REV_2 = "sha256:" + "2" * 64


def _kitchen_request(**overrides: Any) -> dict[str, Any]:
    req: dict[str, Any] = {
        "schema": ENGINE.REQUEST_SCHEMA,
        "composition_id": "kitchen-synthetic-01",
        "current_revision": REV_1,
        "approved_revision": REV_1,
        "approved_total": "10000",
        "currency": "PLN",
        "timezone": "Europe/Warsaw",
        "evaluated_at": "2027-01-04T12:00:00Z",
        "cost_limit": "15000",
        "holidays": ["2027-01-06"],
        "partial_order": False,
        "declared_external_inputs": ["client_requirements"],
        "time_range": {
            "start": "2027-01-05T07:00:00Z",
            "end": "2027-01-15T16:00:00Z",
            "semantics": "half_open",
            "availability_status": "CONFIRMED",
        },
        "stages": [
            {
                "id": "measure",
                "depends_on": [],
                "provider_ref": "synthetic:measure",
                "duration_minutes": 60,
                "lead_time_minutes": 0,
                "buffer_minutes": 15,
                "window": {"start": "2027-01-05T08:00:00Z", "end": "2027-01-05T10:00:00Z"},
                "inputs": ["client_requirements"],
                "outputs": ["measurements"],
                "acceptance": "dimensions_reviewed",
                "price": "500",
                "quote_expires_at": "2027-01-10T12:00:00Z",
                "availability_status": "CONFIRMED",
                "capacity_available": True,
            },
            {
                "id": "design",
                "depends_on": ["measure"],
                "provider_ref": "synthetic:designer",
                "duration_minutes": 240,
                "lead_time_minutes": 0,
                "buffer_minutes": 30,
                "window": {"start": "2027-01-05T10:00:00Z", "end": "2027-01-05T16:00:00Z"},
                "inputs": ["measurements"],
                "outputs": ["approved_design"],
                "acceptance": "client_approved_revision",
                "price": "1500",
                "quote_expires_at": "2027-01-10T12:00:00Z",
                "availability_status": "CONFIRMED",
                "capacity_available": True,
            },
            {
                "id": "manufacture",
                "depends_on": ["design"],
                "provider_ref": "synthetic:maker",
                "duration_minutes": 480,
                "lead_time_minutes": 60,
                "buffer_minutes": 60,
                "window": {"start": "2027-01-07T07:00:00Z", "end": "2027-01-08T16:00:00Z"},
                "inputs": ["approved_design"],
                "outputs": ["finished_components"],
                "acceptance": "dimensions_match",
                "price": "5500",
                "quote_expires_at": "2027-01-10T12:00:00Z",
                "availability_status": "CONFIRMED",
                "capacity_available": True,
            },
            {
                "id": "transport",
                "depends_on": ["manufacture"],
                "provider_ref": "synthetic:carrier",
                "duration_minutes": 120,
                "lead_time_minutes": 0,
                "buffer_minutes": 30,
                "window": {"start": "2027-01-11T08:00:00Z", "end": "2027-01-11T12:00:00Z"},
                "inputs": ["finished_components"],
                "outputs": ["delivery_receipt"],
                "acceptance": "items_received",
                "price": "800",
                "quote_expires_at": "2027-01-10T12:00:00Z",
                "availability_status": "CONFIRMED",
                "capacity_available": True,
            },
            {
                "id": "install",
                "depends_on": ["transport"],
                "provider_ref": "synthetic:installer",
                "duration_minutes": 180,
                "lead_time_minutes": 0,
                "buffer_minutes": 30,
                "window": {"start": "2027-01-12T08:00:00Z", "end": "2027-01-12T13:00:00Z"},
                "inputs": ["delivery_receipt"],
                "outputs": ["installation_receipt"],
                "acceptance": "client_review",
                "price": "1700",
                "quote_expires_at": "2027-01-10T12:00:00Z",
                "availability_status": "CONFIRMED",
                "capacity_available": True,
            },
        ],
        "addons": [],
        "customer_acceptance_required": True,
    }
    req.update(overrides)
    return req


class ServiceCompositionProfileTests(unittest.TestCase):
    def test_policy_parses_and_fails_candidate_gate(self) -> None:
        ir = ENGINE.CHECK.parse(POLICY_TEXT)
        ENGINE.validate_policy(ir)
        with self.assertRaisesRegex(ENGINE.CHECK.PolicyError, "POLICY-SECURITY-001"):
            ENGINE.CHECK.validate_candidate(ir)

    def test_kitchen_happy_path_and_round_trip_validation(self) -> None:
        decision = ENGINE.decide(_kitchen_request())
        self.assertEqual(decision["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
        self.assertEqual(decision["approval"]["status"], "CURRENT")
        self.assertEqual(decision["composition"]["total_price"], "10000")
        self.assertFalse(decision["execution_authority"])
        self.assertFalse(decision["auto_book"])
        self.assertEqual(decision["policy"]["forbidden"], ["BOOK_PROVIDER", "COLLECT_PAYMENT"])
        ENGINE.validate_decision(decision)

        tampered = copy.deepcopy(decision)
        tampered["execution_authority"] = True
        with self.assertRaises(ENGINE.ServiceCompositionError):
            ENGINE.validate_decision(tampered)

    def test_parallel_independent_stages_allowed(self) -> None:
        req = _kitchen_request()
        # Replace stages with two independent branches running in overlapping windows.
        req["approved_total"] = "2000"
        req["stages"] = [
            {
                **req["stages"][0],
                "id": "measure-room",
                "depends_on": [],
                "window": {"start": "2027-01-05T08:00:00Z", "end": "2027-01-05T11:00:00Z"},
                "price": "1000",
            },
            {
                **req["stages"][0],
                "id": "measure-plumbing",
                "depends_on": [],
                "window": {"start": "2027-01-05T09:00:00Z", "end": "2027-01-05T12:00:00Z"},
                "price": "1000",
            },
        ]
        decision = ENGINE.decide(req)
        self.assertEqual(decision["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
        self.assertEqual(decision["composition"]["conflicts"], [])

    def test_slot_conflict_and_holiday_conflict(self) -> None:
        # Dependent starts before predecessor ends.
        req = _kitchen_request()
        req["stages"][1]["window"]["start"] = "2027-01-05T09:30:00Z"
        decision = ENGINE.decide(req)
        self.assertEqual(decision["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertIn("reschedule_slot", decision["composition"]["alternatives"])

        # Window overlaps local holiday (2027-01-06 in Europe/Warsaw).
        req_hol = _kitchen_request()
        req_hol["stages"][2]["window"] = {
            "start": "2027-01-06T07:00:00Z",
            "end": "2027-01-08T16:00:00Z",
        }
        d_hol = ENGINE.decide(req_hol)
        self.assertEqual(d_hol["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertTrue(
            any(c["kind"] == "holiday_conflict" for c in d_hol["composition"]["conflicts"])
        )
        self.assertIn("reschedule_slot", d_hol["composition"]["alternatives"])

    def test_missing_provider_and_capacity_exceeded(self) -> None:
        req_no_prov = _kitchen_request()
        req_no_prov["stages"][2]["provider_ref"] = None
        d1 = ENGINE.decide(req_no_prov)
        self.assertEqual(d1["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertIn("select_backup_provider", d1["composition"]["alternatives"])

        req_cap = _kitchen_request()
        req_cap["stages"][2]["capacity_available"] = False
        d2 = ENGINE.decide(req_cap)
        self.assertEqual(d2["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertIn("select_backup_provider", d2["composition"]["alternatives"])

    def test_price_change_and_revision_require_reapproval(self) -> None:
        req_price = _kitchen_request()
        req_price["stages"][2]["price"] = "6000"
        d_price = ENGINE.decide(req_price)
        self.assertEqual(d_price["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
        self.assertEqual(d_price["approval"]["status"], "REAPPROVAL_REQUIRED")
        self.assertIn("CUSTOMER_REAPPROVAL", d_price["policy"]["required"])

        req_rev = _kitchen_request(current_revision=REV_2, approved_revision=REV_1)
        d_rev = ENGINE.decide(req_rev)
        self.assertEqual(d_rev["approval"]["status"], "REAPPROVAL_REQUIRED")

    def test_dst_spring_and_fall_transitions(self) -> None:
        for start, end, win_start, win_end in (
            # Spring forward: 2027-03-28 Europe/Warsaw (UTC+1 -> UTC+2).
            (
                "2027-03-27T22:00:00Z",
                "2027-03-29T10:00:00Z",
                "2027-03-28T00:30:00Z",
                "2027-03-28T02:30:00Z",
            ),
            # Fall back: 2027-10-31 Europe/Warsaw (UTC+2 -> UTC+1).
            (
                "2027-10-30T22:00:00Z",
                "2027-11-01T10:00:00Z",
                "2027-10-31T00:30:00Z",
                "2027-10-31T02:30:00Z",
            ),
        ):
            with self.subTest(win_start=win_start):
                req = _kitchen_request(
                    holidays=[],
                    approved_total="500",
                    time_range={
                        "start": start,
                        "end": end,
                        "semantics": "half_open",
                        "availability_status": "CONFIRMED",
                    },
                    stages=[
                        {
                            **_kitchen_request()["stages"][0],
                            "duration_minutes": 90,
                            "lead_time_minutes": 0,
                            "buffer_minutes": 30,
                            "window": {"start": win_start, "end": win_end},
                            "quote_expires_at": "2028-01-01T00:00:00Z",
                        }
                    ],
                )
                decision = ENGINE.decide(req)
                self.assertEqual(decision["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
                self.assertTrue(decision["composition"]["dst_transition_observed"])

    def test_missing_handoff_and_partial_order(self) -> None:
        req_missing = _kitchen_request()
        req_missing["stages"][1]["inputs"] = ["nonexistent_artifact"]
        d_miss = ENGINE.decide(req_missing)
        self.assertEqual(d_miss["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertIn("supply_missing_handoff", d_miss["composition"]["alternatives"])

        # Partial order: transport -> install with external finished_components.
        base = _kitchen_request()
        req_partial = _kitchen_request(
            partial_order=True,
            declared_external_inputs=["finished_components"],
            approved_total="2500",
            stages=base["stages"][3:],
        )
        d_part = ENGINE.decide(req_partial)
        self.assertEqual(d_part["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
        self.assertEqual(d_part["composition"]["total_price"], "2500")

    def test_addons_stale_quote_unknown_availability_and_cli(self) -> None:
        addons = [
            {
                "id": "addon-appliance",
                "kind": "product",
                "provider_ref": "synthetic:shop",
                "price": "2000",
                "accepted": True,
                "terms_ref": "terms://appliance/v1",
            },
            {
                "id": "addon-insurance",
                "kind": "insurance",
                "provider_ref": "synthetic:insurer",
                "price": "500",
                "accepted": False,
                "terms_ref": "terms://insurance/v1",
            },
        ]
        req = _kitchen_request(addons=addons, approved_total="12000")
        decision = ENGINE.decide(req)
        self.assertEqual(decision["composition"]["status"], "READY_FOR_CUSTOMER_APPROVAL")
        self.assertEqual(decision["composition"]["total_price"], "12000")
        self.assertEqual(decision["composition"]["accepted_addons"], ["addon-appliance"])
        self.assertEqual(decision["composition"]["declined_addons"], ["addon-insurance"])

        # Stale quote -> ALTERNATIVE_REQUIRED.
        req_stale = _kitchen_request()
        req_stale["stages"][0]["quote_expires_at"] = "2027-01-04T12:00:00Z"
        d_stale = ENGINE.decide(req_stale)
        self.assertEqual(d_stale["composition"]["status"], "ALTERNATIVE_REQUIRED")
        self.assertIn("refresh_stale_quote", d_stale["composition"]["alternatives"])

        # UNKNOWN availability -> WAITING_INPUT.
        req_unk = _kitchen_request()
        req_unk["time_range"]["availability_status"] = "UNKNOWN"
        d_unk = ENGINE.decide(req_unk)
        self.assertEqual(d_unk["composition"]["status"], "WAITING_INPUT")

        # CLI decide subcommand.
        with tempfile.TemporaryDirectory() as tmp:
            req_path = Path(tmp) / "req.json"
            req_path.write_text(json.dumps(_kitchen_request()), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = ENGINE.main(["decide", "--request", str(req_path)])
            self.assertEqual(code, 0)
            self.assertEqual(
                json.loads(out.getvalue())["composition"]["status"],
                "READY_FOR_CUSTOMER_APPROVAL",
            )


if __name__ == "__main__":
    unittest.main()
