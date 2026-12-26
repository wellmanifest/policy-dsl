import copy
import importlib.util
import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles/device"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


DEVICE = _load("device_reference_engine", PROFILE / "reference_engine.py")
CHECK = DEVICE.CHECK
schema_errors = _load("sales_schema_helper", ROOT / "tests/test_sales_profile.py")._schema_errors
TEXT = (PROFILE / "device.policy").read_text(encoding="utf-8")
FACTS = tuple(DEVICE.FACT_SYMBOLS)
DEFAULT = {
    "ble_trust": "TRUSTED",
    "scan_ttl_seconds": 5,
    "window_seconds": 10,
    "operation_effect": "BLE_CONNECT",
    "local_authority": True,
    "consent": "GRANTED",
}
ALL_EFFECTS = sorted(DEVICE.EFFECTS)


def request(**overrides):
    facts = dict(DEFAULT)
    facts.update(overrides)
    return {
        "schema": "device.adopter/request/v1",
        "request_id": "device-request",
        "facts": facts,
    }


def schema(name):
    return json.loads((ROOT / f"schemas/device-{name}.schema.json").read_text(encoding="utf-8"))


def decide_with(text, value=None):
    path = mock.Mock()
    path.read_text.return_value = text
    with mock.patch.object(DEVICE, "POLICY_PATH", path):
        return DEVICE.decide(value or request())


def expected(facts):
    """Describe the deterministic table that the verified policy generates."""

    if facts["ble_trust"] == "UNKNOWN":
        return [], ALL_EFFECTS, [], "FAIL_CLOSED"
    candidates = ["BLE_SCAN"] if facts["ble_trust"] == "UNTRUSTED" else ALL_EFFECTS
    denied = set()
    if facts["ble_trust"] == "UNTRUSTED":
        denied.update(set(ALL_EFFECTS) - {"BLE_SCAN"})
    if facts["scan_ttl_seconds"] < 1 or facts["scan_ttl_seconds"] > 10:
        denied.add("BLE_SCAN")
    if facts["window_seconds"] != 10:
        denied.update(ALL_EFFECTS)
    if not facts["local_authority"]:
        denied.update(ALL_EFFECTS)
    if facts["consent"] != "GRANTED":
        denied.update(ALL_EFFECTS)
    allowed = [effect for effect in candidates if effect not in denied]
    effect = facts["operation_effect"]
    decision = "ALLOW" if effect in allowed else "DENY"
    return candidates, sorted(denied), allowed, decision


class DecisionTest(unittest.TestCase):
    def test_every_closed_input_generates_one_deterministic_table(self):
        request_schema, decision_schema = schema("request"), schema("decision")
        matched = set()
        count = 0
        for trust, consent, window, ttl, authority, effect in itertools.product(
            DEVICE.TRUST_VALUES,
            DEVICE.CONSENT_VALUES,
            (10, 9),
            (5, 0, 11),
            (True, False),
            ALL_EFFECTS,
        ):
            facts = {
                "ble_trust": trust,
                "scan_ttl_seconds": ttl,
                "window_seconds": window,
                "operation_effect": effect,
                "local_authority": authority,
                "consent": consent,
            }
            with self.subTest(facts=facts):
                value = request(**facts)
                decision = DEVICE.decide(value)
                candidates, denied, allowed, outcome = expected(facts)
                self.assertEqual(candidates, decision["candidates"])
                self.assertEqual(denied, decision["denied"])
                self.assertEqual(allowed, decision["allowed_menu"])
                self.assertEqual(outcome, decision["decision"])
                self.assertEqual(denied, decision["policy"]["forbidden"])
                self.assertEqual([], schema_errors(value, request_schema, request_schema))
                self.assertEqual([], schema_errors(decision, decision_schema, decision_schema))
                DEVICE.validate_decision(decision)
                matched.update(decision["policy"]["matched_rules"])
                count += 1
        self.assertGreater(count, 0)
        self.assertEqual({rule["id"] for rule in CHECK.parse(TEXT)["rules"]}, matched)

    def test_allowed_menu_is_candidates_minus_denied(self):
        for trust, consent, window, ttl, authority in itertools.product(
            DEVICE.TRUST_VALUES,
            DEVICE.CONSENT_VALUES,
            (10, 9),
            (5, 0),
            (True, False),
        ):
            facts = {
                "ble_trust": trust,
                "scan_ttl_seconds": ttl,
                "window_seconds": window,
                "operation_effect": "BLE_SCAN",
                "local_authority": authority,
                "consent": consent,
            }
            with self.subTest(facts=facts):
                decision = DEVICE.decide(request(**facts))
                self.assertEqual(
                    sorted(set(decision["candidates"]) - set(decision["denied"])),
                    decision["allowed_menu"],
                )

    def test_denied_takes_precedence_over_allow(self):
        facts = {
            "ble_trust": "TRUSTED",
            "operation_effect": "BLE_CONNECT",
            "consent": "DENIED",
        }
        decision = DEVICE.decide(request(**facts))
        self.assertIn("BLE_CONNECT", decision["candidates"])
        self.assertIn("BLE_CONNECT", decision["denied"])
        self.assertNotIn("BLE_CONNECT", decision["allowed_menu"])
        self.assertEqual("DENY", decision["decision"])
        self.assertIn("EXPLICIT_CONSENT", decision["policy"]["required"])

        missing = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_CONNECT", consent="MISSING"))
        stale = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_CONNECT", window_seconds=9))
        local = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_CONNECT", local_authority=False))
        for denied in (missing, stale, local):
            self.assertEqual("DENY", denied["decision"])
            self.assertEqual(ALL_EFFECTS, denied["denied"])
            self.assertEqual([], denied["allowed_menu"])

    def test_unknown_trust_fails_closed(self):
        decision = DEVICE.decide(request(ble_trust="UNKNOWN", operation_effect="BLE_SCAN"))
        self.assertEqual("FAIL_CLOSED", decision["decision"])
        self.assertEqual([], decision["candidates"])
        self.assertEqual([], decision["allowed_menu"])
        self.assertEqual(ALL_EFFECTS, decision["denied"])
        self.assertEqual(["DEVICE-TRUST-UNKNOWN"], decision["policy"]["matched_rules"])

    def test_untrusted_request_candidates_only_scan(self):
        scan = DEVICE.decide(request(ble_trust="UNTRUSTED", operation_effect="BLE_SCAN"))
        connect = DEVICE.decide(request(ble_trust="UNTRUSTED", operation_effect="BLE_CONNECT"))
        self.assertEqual(["BLE_SCAN"], scan["candidates"])
        self.assertEqual(["BLE_SCAN"], scan["allowed_menu"])
        self.assertEqual("ALLOW", scan["decision"])
        self.assertEqual(["BLE_SCAN"], connect["candidates"])
        self.assertEqual("DENY", connect["decision"])

    def test_scan_ttl_is_closed_to_one_through_ten(self):
        for ttl in (0, 11):
            decision = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_SCAN", scan_ttl_seconds=ttl))
            self.assertEqual("DENY", decision["decision"])
            self.assertEqual(["BLE_SCAN"], decision["denied"])
            self.assertIn("VALID_SCAN_TTL", decision["policy"]["required"])
            self.assertNotIn("BLE_SCAN", decision["allowed_menu"])
        accepted = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_SCAN", scan_ttl_seconds=1))
        self.assertEqual("ALLOW", accepted["decision"])

    def test_ten_second_window_is_exact(self):
        fresh = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_PAIR", window_seconds=10))
        stale = DEVICE.decide(request(ble_trust="TRUSTED", operation_effect="BLE_PAIR", window_seconds=11))
        self.assertEqual("ALLOW", fresh["decision"])
        self.assertEqual("DENY", stale["decision"])
        self.assertIn("FRESH_TEN_SECOND_WINDOW", stale["policy"]["required"])

    def test_decision_is_reproducible(self):
        value = request(ble_trust="UNTRUSTED", operation_effect="BLE_SCAN")
        self.assertEqual(DEVICE.decide(value), DEVICE.decide(value))
        self.assertEqual(value, request(ble_trust="UNTRUSTED", operation_effect="BLE_SCAN"))


class FixtureTest(unittest.TestCase):
    """The same fixture table that browser and firmware consumers must generate."""

    FIXTURES = (
        (
            {"ble_trust": "TRUSTED", "operation_effect": "BLE_CONNECT"},
            ALL_EFFECTS,
            ALL_EFFECTS,
            [],
            "ALLOW",
        ),
        (
            {"ble_trust": "UNTRUSTED", "operation_effect": "BLE_SCAN"},
            ["BLE_SCAN"],
            ["BLE_SCAN"],
            sorted(set(ALL_EFFECTS) - {"BLE_SCAN"}),
            "ALLOW",
        ),
        (
            {"ble_trust": "UNTRUSTED", "operation_effect": "BLE_CONNECT"},
            ["BLE_SCAN"],
            ["BLE_SCAN"],
            sorted(set(ALL_EFFECTS) - {"BLE_SCAN"}),
            "DENY",
        ),
        (
            {"ble_trust": "UNKNOWN", "operation_effect": "BLE_SCAN"},
            [],
            [],
            ALL_EFFECTS,
            "FAIL_CLOSED",
        ),
        (
            {"ble_trust": "TRUSTED", "operation_effect": "BLE_CONNECT", "consent": "DENIED"},
            ALL_EFFECTS,
            [],
            ALL_EFFECTS,
            "DENY",
        ),
        (
            {"ble_trust": "TRUSTED", "operation_effect": "BLE_SCAN", "scan_ttl_seconds": 0},
            ALL_EFFECTS,
            sorted(set(ALL_EFFECTS) - {"BLE_SCAN"}),
            ["BLE_SCAN"],
            "DENY",
        ),
        (
            {"ble_trust": "TRUSTED", "operation_effect": "DEVICE_CONFIG", "window_seconds": 9},
            ALL_EFFECTS,
            [],
            ALL_EFFECTS,
            "DENY",
        ),
        (
            {"ble_trust": "TRUSTED", "operation_effect": "BLE_PAIR", "local_authority": False},
            ALL_EFFECTS,
            [],
            ALL_EFFECTS,
            "DENY",
        ),
    )

    def test_fixtures_match_generated_tables(self):
        request_schema = schema("request")
        decision_schema = schema("decision")
        for facts, candidates, allowed, denied, outcome in self.FIXTURES:
            with self.subTest(facts=facts):
                value = request(**facts)
                decision = DEVICE.decide(value)
                self.assertEqual(candidates, decision["candidates"])
                self.assertEqual(allowed, decision["allowed_menu"])
                self.assertEqual(denied, decision["denied"])
                self.assertEqual(outcome, decision["decision"])
                self.assertEqual([], schema_errors(value, request_schema, request_schema))
                self.assertEqual([], schema_errors(decision, decision_schema, decision_schema))


class RequestTest(unittest.TestCase):
    def assertRejected(self, change, message):
        value = request()
        change(value)
        before = copy.deepcopy(value)
        with self.assertRaisesRegex(DEVICE.DevicePolicyError, message):
            DEVICE.decide(value)
        self.assertEqual(before, value)
        closed = schema("request")
        self.assertNotEqual([], schema_errors(value, closed, closed))

    def test_request_is_closed(self):
        cases = {
            "unknown field": (lambda v: v.update(margin=20), "closed request"),
            "missing field": (lambda v: v.pop("request_id"), "closed request"),
            "unknown fact": (lambda v: v["facts"].update(pin=True), "closed facts"),
            "missing fact": (lambda v: v["facts"].pop("consent"), "closed facts"),
            "unknown trust": (lambda v: v["facts"].update(ble_trust="MAYBE"), "ble_trust"),
            "unknown consent": (lambda v: v["facts"].update(consent="YES"), "consent"),
            "unknown effect": (lambda v: v["facts"].update(operation_effect="NFC_SCAN"), "operation_effect"),
            "text authority": (lambda v: v["facts"].update(local_authority="true"), "local_authority"),
            "negative ttl": (lambda v: v["facts"].update(scan_ttl_seconds=-1), "scan_ttl_seconds"),
            "float ttl": (lambda v: v["facts"].update(scan_ttl_seconds=1.5), "scan_ttl_seconds"),
            "text window": (lambda v: v["facts"].update(window_seconds="10"), "window_seconds"),
            "schema": (lambda v: v.update(schema="device.adopter/request/v2"), "schema"),
            "request id": (lambda v: v.update(request_id="../x"), "request_id"),
        }
        for name, (change, message) in cases.items():
            with self.subTest(name):
                self.assertRejected(change, message)

    def test_time_facts_accept_exactly_the_schema_integers(self):
        limits = schema("request")["properties"]["facts"]["properties"]
        for name in DEVICE.INTEGER_FACTS:
            self.assertEqual(
                ("integer", 0, DEVICE.FACT_MAX_SECONDS),
                (limits[name]["type"], limits[name]["minimum"], limits[name]["maximum"]),
            )
            for value in (0, 3600, 5.0):
                with self.subTest(name=name, accepted=value):
                    DEVICE.decide(request(**{name: value}))
            for value in (3601, 3601.0, -1.0, 9.5, float("inf"), float("nan"), True):
                with self.subTest(name=name, refused=value), self.assertRaisesRegex(DEVICE.DevicePolicyError, name):
                    DEVICE.decide(request(**{name: value}))

    def test_a_whole_float_gives_the_same_decision_bytes(self):
        whole = DEVICE.decide(request(scan_ttl_seconds=5, window_seconds=10))
        as_float = DEVICE.decide(request(scan_ttl_seconds=5.0, window_seconds=10.0))
        self.assertEqual(json.dumps(whole), json.dumps(as_float))

    def test_request_must_be_an_object(self):
        for value in (None, [], "x"):
            with self.subTest(value=value), self.assertRaises(DEVICE.DevicePolicyError):
                DEVICE.decide(value)


class PolicyTest(unittest.TestCase):
    """Each change is valid Policy DSL; the profile must reject it."""

    def assertDomainRejects(self, old, new, message, value=None):
        self.assertIn(old, TEXT)
        text = TEXT.replace(old, new, 1)
        CHECK.parse(text)
        with self.assertRaisesRegex(DEVICE.DevicePolicyError, message):
            decide_with(text, value)

    def test_unchanged_text_is_accepted(self):
        self.assertEqual(DEVICE.decide(request()), decide_with(TEXT))

    def test_unknown_names_are_rejected(self):
        cases = (
            ("VERSION 1", "VERSION 2", "identity"),
            ("BLE_TRUST = ", "BLE_TRUSTT = ", "symbol"),
            ('"TRUSTED"', '"TRUSTD"', "literal"),
            ("DO ALLOW BLE_CONNECT", "DO PERMIT BLE_CONNECT", "opcode"),
            ("DO ALLOW BLE_CONNECT", "DO ALLOW NFC_CONNECT", "descriptor"),
            ("DO REQUIRE LOCAL_AUTHORITY", "DO REQUIRE NOTHING", "descriptor"),
            ("FORBID DEVICE_CONFIG", "FORBID ERASE_DEVICE", "opcode"),
            ('"FAIL_CLOSED"', '"FAIL"', "RECORD"),
            ("DO RECORD ADOPTION_STATUS", "DO RECORD DEVICE_STATUS", "RECORD"),
            ("RULE DEVICE-CONSENT", "RULE DEVICE-CONSENT-OTHER", "rules"),
        )
        for old, new, message in cases:
            with self.subTest(new=new):
                self.assertDomainRejects(old, new, message)

    def test_rule_that_does_not_match_is_checked_too(self):
        # The default request matches DEVICE-TRUST-TRUSTED, not DEVICE-TRUST-UNTRUSTED.
        self.assertDomainRejects("FORBID BLE_PAIR", "FORBID NFC_PAIR", "opcode")

    def test_lost_fail_closed_record_is_rejected(self):
        unknown = request(ble_trust="UNKNOWN", operation_effect="BLE_SCAN")
        self.assertDomainRejects('DO RECORD ADOPTION_STATUS "FAIL_CLOSED"\n', "", "FAIL_CLOSED", unknown)


class DecisionValidationTest(unittest.TestCase):
    def test_changed_decision_is_rejected(self):
        original = DEVICE.decide(request(ble_trust="UNTRUSTED", operation_effect="BLE_SCAN"))
        changes = (
            lambda d: d.update(decision="DENY"),
            lambda d: d["allowed_menu"].append("BLE_CONNECT"),
            lambda d: d["candidates"].append("FIRMWARE_UPDATE"),
            lambda d: d["denied"].pop(),
            lambda d: d["policy"].update(forbidden=[]),
            lambda d: d["input"]["facts"].update(ble_trust="TRUSTED"),
            lambda d: d.update(paid=True),
            lambda d: d.pop("policy"),
        )
        for index, change in enumerate(changes):
            decision = copy.deepcopy(original)
            change(decision)
            with self.subTest(index=index), self.assertRaises(DEVICE.DevicePolicyError):
                DEVICE.validate_decision(decision)


class CommandTest(unittest.TestCase):
    def run_cli(self, *arguments):
        with mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
            code = DEVICE.main(arguments)
        text = lambda stream: "".join(call.args[0] for call in stream.write.call_args_list)
        return code, text(out), text(err)

    def test_decide_reads_a_request_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_text(json.dumps(request()), encoding="utf-8")
            code, out, _ = self.run_cli("decide", "--request", str(path))
            self.assertEqual(0, code)
            self.assertEqual(DEVICE.decide(request()), json.loads(out))

            path.write_text('{"schema": "a", "schema": "b"}', encoding="utf-8")
            code, out, err = self.run_cli("decide", "--request", str(path))
            self.assertEqual((1, ""), (code, out))
            self.assertIn("DEVICE-ADOPTER-001: duplicate key", err)


if __name__ == "__main__":
    unittest.main()
