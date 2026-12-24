"""One test class per step of docs/VALIDATION_PATH.md."""

import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


SALES = _load("sales_validation_path", ROOT / "profiles/sales/reference_engine.py")
CHECK = SALES.CHECK
REVIEWED = sorted((ROOT / "profiles").glob("*/*.policy"))
SALES_TEXT = (ROOT / "profiles/sales/subactor-sales.policy").read_text(encoding="utf-8")

GENERATED = """DOCUMENT GENERATED
VERSION 1
MODE STRICT

RULE GENERATED-ONE TYPE REQUIRED
WHEN SOME_UNKNOWN_FACT = TRUE
DO RECORD RESULT "READY"
"""


def decide_with(text, plan="saas-start", promo="NOCC100"):
    """Run the sales profile on changed policy text without changing a file."""
    path = mock.Mock()
    path.read_text.return_value = text
    with mock.patch.object(SALES, "POLICY_PATH", path):
        return SALES.decide(plan, promo)


class SyntaxStep(unittest.TestCase):
    def test_reviewed_profiles_parse(self):
        self.assertEqual(3, len(REVIEWED))
        for path in REVIEWED:
            with self.subTest(path=path.name):
                CHECK.validate_ir(CHECK.parse(path.read_text(encoding="utf-8")))

    def test_unknown_statement_is_rejected(self):
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SYNTAX-001"):
            CHECK.parse(GENERATED + "PUBLISH NOW\n")


class CandidateStep(unittest.TestCase):
    def test_generated_policy_passes(self):
        CHECK.validate_candidate(CHECK.parse(GENERATED))

    def test_unsafe_opcode_is_rejected_in_do_and_forbid(self):
        for line in ("DO APPLY_PROMOTION X\n", "FORBID APPLY_PROMOTION X\n"):
            with self.subTest(line=line):
                with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SECURITY-001"):
                    CHECK.validate_candidate(CHECK.parse(GENERATED + line))

    def test_reviewed_profiles_are_not_candidates(self):
        for path in REVIEWED:
            with self.subTest(path=path.name):
                with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SECURITY-001"):
                    CHECK.validate_candidate(CHECK.parse(path.read_text(encoding="utf-8")))


class DomainStep(unittest.TestCase):
    """Each change is valid Policy DSL; only the profile can reject it."""

    def assertDomainRejects(self, old, new, message):
        self.assertIn(old, SALES_TEXT)
        text = SALES_TEXT.replace(old, new)
        CHECK.parse(text)
        with self.assertRaisesRegex(SALES.SalesPolicyError, message):
            decide_with(text)

    def test_unchanged_text_is_accepted(self):
        self.assertEqual(SALES.decide("saas-start", "NOCC100"), decide_with(SALES_TEXT))

    def test_unknown_document_version(self):
        self.assertDomainRejects("VERSION 2", "VERSION 3", "identity")

    def test_unknown_symbol(self):
        self.assertDomainRejects("SELECTED_PLAN IN", "SELECTED_PLAM IN", "SELECTED_PLAM")

    def test_unknown_opcode(self):
        self.assertDomainRejects(
            "DO ALLOW APPLY_PROMOTION", "DO VALIDATE APPLY_PROMOTION", "opcode"
        )

    def test_unknown_descriptor(self):
        self.assertDomainRejects(
            "DO ALLOW APPLY_PROMOTION", "DO ALLOW CHARGE_CARD", "descriptor"
        )

    def test_missing_record(self):
        self.assertDomainRejects(
            'DO RECORD PROMOTION_REASON "ELIGIBLE_BASIC"\n', "", "PROMOTION_REASON"
        )


class EvaluationStep(unittest.TestCase):
    def test_matrix_matches_every_rule(self):
        rules = {rule["id"] for rule in CHECK.parse(SALES_TEXT)["rules"]}
        matched = set()
        for plan in SALES.load_catalog()["plans"]:
            for promo in ("", "NOCC100", "OTHER"):
                matched.update(SALES.decide(plan["plan_id"], promo)["policy"]["matched_rules"])
        self.assertEqual(rules, matched)

    def test_evaluation_changes_no_input(self):
        ir = CHECK.parse(SALES_TEXT)
        scope = SALES._resolve_bindings(
            ir, {"SELECTED_PLAN": "saas-start", "REQUESTED_PROMO": "NOCC100"}
        )
        before = copy.deepcopy((ir, scope))
        first = SALES._evaluate_policy(ir, scope)
        self.assertEqual(before, (ir, scope))
        self.assertEqual(first, SALES._evaluate_policy(ir, scope))

    def test_decision_starts_no_process_and_writes_no_file(self):
        denied = []
        active = True

        def audit(event, args):
            if not active:
                return
            if event.startswith(("subprocess.", "os.exec", "os.posix_spawn", "socket.")) or event in {
                "os.system", "os.fork", "os.remove", "os.rename", "os.mkdir",
            }:
                denied.append(event)
            elif event == "open" and isinstance(args[1], str) and set(args[1]) & set("wax+"):
                denied.append(f"open:{args[1]}")

        sys.addaudithook(audit)
        try:
            decision = SALES.decide("saas-start", "NOCC100")
        finally:
            active = False
        self.assertEqual([], denied)
        json.dumps(decision)


if __name__ == "__main__":
    unittest.main()
