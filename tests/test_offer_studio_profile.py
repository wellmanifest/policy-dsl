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
PROFILE = ROOT / "profiles/offer-studio"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


STUDIO = _load("offer_studio_reference_engine", PROFILE / "reference_engine.py")
CHECK = STUDIO.CHECK
schema_errors = _load("sales_schema_helper", ROOT / "tests/test_sales_profile.py")._schema_errors
TEXT = (PROFILE / "offer-studio.policy").read_text(encoding="utf-8")
REVISION_1 = "sha256:" + "1" * 64
REVISION_2 = "sha256:" + "2" * 64
FACTS = ("client_data_confirmed", "staging_ready", "capacity_confirmed")


def request(facts=(True, True, True), approved=None, current=REVISION_1):
    return {
        "schema": "offer.studio/request/v1",
        "offer_id": "example-offer",
        "current_revision": current,
        "approved_revision": approved,
        "facts": dict(zip(FACTS, facts)),
    }


def schema(name):
    return json.loads((ROOT / f"schemas/offer-studio-{name}.schema.json").read_text(encoding="utf-8"))


def decide_with(text, value=None):
    path = mock.Mock()
    path.read_text.return_value = text
    with mock.patch.object(STUDIO, "POLICY_PATH", path):
        return STUDIO.decide(value or request())


class DecisionTest(unittest.TestCase):
    def test_every_combination_of_facts_and_approval(self):
        approvals = {None: "NOT_APPROVED", REVISION_1: "CURRENT", REVISION_2: "REAPPROVAL_REQUIRED"}
        request_schema, decision_schema = schema("request"), schema("decision")
        matched = set()
        count = 0
        for facts in itertools.product((True, False, None), repeat=3):
            for approved, approval_status in approvals.items():
                with self.subTest(facts=facts, approved=approved):
                    value = request(facts, approved)
                    decision = STUDIO.decide(value)
                    if None in facts:
                        expected = "WAITING_INPUT"
                    elif False in facts:
                        expected = "BLOCKED"
                    else:
                        expected = "READY_FOR_HUMAN_REVIEW"
                    self.assertEqual(expected, decision["offer"]["status"])
                    self.assertEqual(approval_status, decision["approval"]["status"])
                    self.assertEqual(
                        [name for name, fact in zip(FACTS, facts) if fact is None],
                        decision["offer"]["missing"],
                    )
                    self.assertEqual(
                        [name for name, fact in zip(FACTS, facts) if fact is False],
                        decision["offer"]["rejected"],
                    )
                    self.assertEqual([], schema_errors(value, request_schema, request_schema))
                    self.assertEqual([], schema_errors(decision, decision_schema, decision_schema))
                    STUDIO.validate_decision(decision)
                    matched.update(decision["policy"]["matched_rules"])
                    count += 1
        self.assertEqual(81, count)
        self.assertEqual({rule["id"] for rule in CHECK.parse(TEXT)["rules"]}, matched)

    def test_missing_data_differs_from_a_negative_answer(self):
        missing = STUDIO.decide(request((True, None, True)))
        negative = STUDIO.decide(request((True, False, True)))
        self.assertEqual("WAITING_INPUT", missing["offer"]["status"])
        self.assertEqual(["CONFIRMED_INPUT", "CUSTOMER_APPROVAL"], missing["policy"]["required"])
        self.assertEqual("BLOCKED", negative["offer"]["status"])
        self.assertNotIn("CONFIRMED_INPUT", negative["policy"]["required"])

    def test_approval_does_not_move_to_a_changed_revision(self):
        accepted = STUDIO.decide(request(approved=REVISION_1, current=REVISION_1))
        changed = STUDIO.decide(request(approved=REVISION_1, current=REVISION_2))
        self.assertEqual("CURRENT", accepted["approval"]["status"])
        self.assertEqual("REAPPROVAL_REQUIRED", changed["approval"]["status"])
        self.assertIn("CUSTOMER_REAPPROVAL", changed["policy"]["required"])
        self.assertEqual(REVISION_1, changed["input"]["approved_revision"])

    def test_no_decision_allows_payment_or_publication(self):
        for facts in itertools.product((True, False, None), repeat=3):
            for approved in (None, REVISION_1, REVISION_2):
                decision = STUDIO.decide(request(facts, approved))
                self.assertEqual(["COLLECT_PAYMENT", "PUBLISH_OFFER"], decision["policy"]["forbidden"])
                self.assertNotIn("allowed", decision["policy"])


class RequestTest(unittest.TestCase):
    def assertRejected(self, change, message):
        value = request()
        change(value)
        before = copy.deepcopy(value)
        with self.assertRaisesRegex(STUDIO.OfferStudioError, message):
            STUDIO.decide(value)
        self.assertEqual(before, value)
        closed = schema("request")
        self.assertNotEqual([], schema_errors(value, closed, closed))

    def test_request_is_closed(self):
        cases = {
            "unknown field": (lambda v: v.update(margin=20), "closed request"),
            "missing field": (lambda v: v.pop("approved_revision"), "closed request"),
            "unknown fact": (lambda v: v["facts"].update(paid=True), "closed facts"),
            "missing fact": (lambda v: v["facts"].pop("staging_ready"), "closed facts"),
            "text fact": (lambda v: v["facts"].update(staging_ready="true"), "staging_ready"),
            "number fact": (lambda v: v["facts"].update(staging_ready=1), "staging_ready"),
            "schema": (lambda v: v.update(schema="offer.studio/request/v2"), "schema"),
            "offer id": (lambda v: v.update(offer_id="../x"), "offer_id"),
            "no current revision": (lambda v: v.update(current_revision=None), "current_revision"),
            "short revision": (lambda v: v.update(current_revision="sha256:12"), "current_revision"),
            "empty approval": (lambda v: v.update(approved_revision=""), "approved_revision"),
        }
        for name, (change, message) in cases.items():
            with self.subTest(name):
                self.assertRejected(change, message)

    def test_request_must_be_an_object(self):
        for value in (None, [], "x"):
            with self.subTest(value=value), self.assertRaises(STUDIO.OfferStudioError):
                STUDIO.decide(value)


class PolicyTest(unittest.TestCase):
    """Each change is valid Policy DSL; the profile must reject it."""

    def assertDomainRejects(self, old, new, message, value=None):
        self.assertIn(old, TEXT)
        text = TEXT.replace(old, new, 1)
        CHECK.parse(text)
        with self.assertRaisesRegex(STUDIO.OfferStudioError, message):
            decide_with(text, value)

    def test_unchanged_text_is_accepted(self):
        self.assertEqual(STUDIO.decide(request()), decide_with(TEXT))

    def test_unknown_names_are_rejected(self):
        cases = (
            ("VERSION 1", "VERSION 2", "identity"),
            ("STAGING = ", "STAGINGG = ", "symbol"),
            ('STAGING = "MISSING"', 'STAGING = "MISING"', "literal"),
            ("DO REQUIRE HUMAN_REVIEW", "DO ALLOW HUMAN_REVIEW", "opcode"),
            ("DO REQUIRE HUMAN_REVIEW", "DO REQUIRE NOTHING", "descriptor"),
            ("FORBID PUBLISH_OFFER OFFER", "FORBID DELETE_OFFER OFFER", "opcode"),
            ('"READY_FOR_HUMAN_REVIEW"', '"PUBLISHED"', "RECORD"),
            ("DO RECORD OFFER_STATUS", "DO RECORD OFER_STATUS", "RECORD"),
            ("RULE OFFER-READY", "RULE OFFER-OTHER", "rules"),
        )
        for old, new, message in cases:
            with self.subTest(new=new):
                self.assertDomainRejects(old, new, message)

    def test_rule_that_does_not_match_is_checked_too(self):
        # The default request matches OFFER-READY, not OFFER-WAITING.
        self.assertDomainRejects("DO REQUIRE CONFIRMED_INPUT", "DO REQUIRE NOTHING", "descriptor")

    def test_lost_prohibition_is_rejected(self):
        waiting = request((None, True, True))
        self.assertDomainRejects("FORBID PUBLISH_OFFER OFFER\n", "", "prohibition", waiting)

    def test_lost_record_is_rejected(self):
        waiting = request((None, True, True))
        self.assertDomainRejects('DO RECORD OFFER_STATUS "WAITING_INPUT"\n', "", "OFFER_STATUS", waiting)


class DecisionValidationTest(unittest.TestCase):
    def test_changed_decision_is_rejected(self):
        original = STUDIO.decide(request((True, None, True), REVISION_2))
        changes = (
            lambda d: d["offer"].update(status="READY_FOR_HUMAN_REVIEW"),
            lambda d: d["approval"].update(status="CURRENT"),
            lambda d: d["policy"].update(forbidden=[]),
            lambda d: d["input"].update(current_revision=REVISION_2),
            lambda d: d.update(paid=True),
            lambda d: d.pop("policy"),
        )
        for index, change in enumerate(changes):
            decision = copy.deepcopy(original)
            change(decision)
            with self.subTest(index=index), self.assertRaises(STUDIO.OfferStudioError):
                STUDIO.validate_decision(decision)


class CommandTest(unittest.TestCase):
    def run_cli(self, *arguments):
        with mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
            code = STUDIO.main(arguments)
        text = lambda stream: "".join(call.args[0] for call in stream.write.call_args_list)
        return code, text(out), text(err)

    def test_decide_reads_a_request_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_text(json.dumps(request()), encoding="utf-8")
            code, out, _ = self.run_cli("decide", "--request", str(path))
            self.assertEqual(0, code)
            self.assertEqual(STUDIO.decide(request()), json.loads(out))

            path.write_text('{"schema": "a", "schema": "b"}', encoding="utf-8")
            code, out, err = self.run_cli("decide", "--request", str(path))
            self.assertEqual((1, ""), (code, out))
            self.assertIn("OFFER-STUDIO-001: duplicate key", err)


if __name__ == "__main__":
    unittest.main()
