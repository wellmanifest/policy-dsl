import importlib.util
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("policy_dsl_check", Path(__file__).with_name("policy_dsl_check.py"))
CHECK = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = CHECK
SPEC.loader.exec_module(CHECK)


class PolicyDslConformanceTest(unittest.TestCase):
    def test_valid_fixture_produces_typed_ir(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        self.assertEqual("1", ir["language_version"])
        self.assertEqual(13, ir["document"]["version"])
        self.assertEqual("binary", ir["rules"][0]["condition"]["node"])
        self.assertEqual("symbol", ir["rules"][0]["actions"][0]["payload"]["node"])
        self.assertNotIn('"text"', json.dumps(ir))

    def test_environment_default_requires_a_literal(self):
        source = (ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8")
        for suffix in ("DEFAULT", "DEFAULT ", "DEFAULT\t", "DEFAULT \t "):
            with self.subTest(suffix=suffix):
                policy = source.replace('DEFAULT "codex"', suffix)
                with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SYNTAX-001"):
                    CHECK.parse(policy)

    def test_explicit_defaults_and_required_preserve_environment_ir(self):
        source = (ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8")
        original = 'VARIABLE DEFAULT_AGENT TYPE STRING FROM ENV DEFAULT "codex"'
        cases = (("STRING", 'DEFAULT ""', False, ""),
                 ("STRING", 'DEFAULT "codex"', False, "codex"),
                 ("INTEGER", "DEFAULT 0", False, 0),
                 ("BOOLEAN", "DEFAULT FALSE", False, False),
                 ("STRING", "REQUIRED", True, None))
        for value_type, tail, required, default in cases:
            with self.subTest(value_type=value_type, tail=tail):
                policy = source.replace(original, f"VARIABLE DEFAULT_AGENT TYPE {value_type} FROM ENV {tail}")
                variable = next(item for item in CHECK.parse(policy)["environment"]
                                if item["kind"] == "variable")
                self.assertEqual(variable, {"kind": "variable", "name": "DEFAULT_AGENT",
                                           "value_type": value_type, "required": required,
                                           "default": default})

    def test_invalid_shell_fixture_is_rejected(self):
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SECURITY-001"):
            CHECK.parse((ROOT / "examples/invalid/shell-injection.policy").read_text(encoding="utf-8"))

    def test_ir_contract_is_closed(self):
        schema = json.loads((ROOT / "schemas/policy-ir.schema.json").read_text(encoding="utf-8"))
        self.assertTrue(CHECK.schema_is_closed(schema))
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["unexpected"] = True
        with self.assertRaisesRegex(CHECK.PolicyError, "closed Policy IR"):
            CHECK.validate_ir(ir)

    def test_candidate_boundary_rejects_runtime_opcode(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SECURITY-001"):
            CHECK.validate_candidate(ir)

    def test_candidate_boundary_rejects_malformed_closed_ir(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["rules"][0]["type"] = "OPTIONAL"
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SEMANTIC-001"):
            CHECK.validate_candidate(ir)

        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["states"] = "START"
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SEMANTIC-001"):
            CHECK.validate_candidate(ir)

    def test_operator_precedence(self):
        expression = CHECK.parse_expression("A = TRUE OR B = FALSE AND C IN [A, B]", 1)
        self.assertEqual("OR", expression["operator"])
        self.assertEqual("AND", expression["right"]["operator"])

    def test_markdown_selector_ignores_examples_and_shell_fences(self):
        markdown = (ROOT / "examples/valid/CONTRIBUTING.md").read_text(encoding="utf-8")
        ir = CHECK.parse_markdown(markdown)
        self.assertEqual(["C-CONTRIBUTING-001"], [rule["id"] for rule in ir["rules"]])
        self.assertEqual("binary", ir["rules"][0]["condition"]["node"])
        self.assertEqual(["PLAN", "PUBLICATION", "VALIDATION"], sorted(ir["states"]))
        self.assertEqual("VALIDATION", ir["rules"][0]["next"][0]["target"])
        self.assertEqual("PLAN", ir["rules"][0]["next"][1]["target"])

    def test_markdown_rejects_unclassified_dsl_fence(self):
        markdown = (ROOT / "examples/invalid/unclassified-dsl-fence.md").read_text(encoding="utf-8")
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SYNTAX-001: line 19: dsl fence is neither"):
            CHECK.parse_markdown(markdown)

    def test_markdown_skips_independent_documents_and_registered_records(self):
        markdown = (ROOT / "examples/valid/mixed-carrier.md").read_text(encoding="utf-8")
        ir = CHECK.parse_markdown(markdown)
        self.assertEqual("CONTRIBUTING", ir["document"]["name"])
        self.assertEqual(["C-DONE-001"], [rule["id"] for rule in ir["rules"]])
        self.assertEqual(["DONE", "EDIT"], sorted(ir["states"]))

    def test_markdown_rejects_policy_fence_before_header(self):
        markdown = "```dsl\nSTATE EDIT\n```\n\n```dsl\nDOCUMENT X\nVERSION 1\nMODE STRICT\n```\n"
        with self.assertRaisesRegex(CHECK.PolicyError, "precedes the DOCUMENT header"):
            CHECK.parse_markdown(markdown)

    def test_markdown_with_only_independent_schema_documents_has_no_policy(self):
        markdown = '```dsl\nDOCUMENT MERGE_DECISION\nVERSION 1\nMODE STRICT\nSCHEMA "wellmanifest.merge-decision/v1"\n```\n'
        with self.assertRaisesRegex(CHECK.PolicyError, "no concrete Policy DSL DOCUMENT fence"):
            CHECK.parse_markdown(markdown)

    def test_validate_ir_rejects_duplicate_binding(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["bindings"].append(dict(ir["bindings"][0]))
        with self.assertRaisesRegex(CHECK.PolicyError, "duplicate binding"):
            CHECK.validate_ir(ir)

    def test_validate_ir_rejects_duplicate_environment_name(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        variable = next(item for item in ir["environment"] if item["kind"] == "variable")
        ir["environment"].append(dict(variable))
        with self.assertRaisesRegex(CHECK.PolicyError, "duplicate environment name"):
            CHECK.validate_ir(ir)

    def test_validate_ir_rejects_duplicate_transition(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["transitions"].append(dict(ir["transitions"][0]))
        with self.assertRaisesRegex(CHECK.PolicyError, "duplicate transition"):
            CHECK.validate_ir(ir)

    def test_validate_ir_rejects_undeclared_next_state(self):
        ir = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir["rules"][0]["next"] = [{"target": "MISSING", "condition": None}]
        with self.assertRaisesRegex(CHECK.PolicyError, "undeclared state"):
            CHECK.validate_ir(ir)

    def test_invalid_uniqueness_fixtures_reject(self):
        cases = {
            "duplicate-binding.policy": "duplicate binding",
            "duplicate-environment.policy": "duplicate environment name",
            "duplicate-transition.policy": "duplicate transition",
            "undeclared-next-state.policy": "undeclared state",
        }
        for name, message in cases.items():
            with self.subTest(name=name):
                with self.assertRaisesRegex(CHECK.PolicyError, message):
                    CHECK.parse((ROOT / "examples/invalid" / name).read_text(encoding="utf-8"))

    def test_compact_constructs_desugar_to_identical_closed_ir(self):
        expanded = """DOCUMENT COMPACT_EQ
VERSION 1
MODE STRICT
STATE START
STATE EDIT
STATE VALIDATION
STATE BLOCKED
STATE REJECTED
TRANSITION START -> BLOCKED WHEN EVIDENCE_MISSING = TRUE
TRANSITION EDIT -> BLOCKED WHEN EVIDENCE_MISSING = TRUE
TRANSITION VALIDATION -> BLOCKED WHEN EVIDENCE_MISSING = TRUE
RULE R-LOW-RAM TYPE REQUIRED
WHEN HOST_KIND = "PRODUCTION_SERVER" AND RAM_GIB < 8
DO RECORD HOST_FIT "REJECT"
FORBID DEPLOY_PLATFORM
DO RECORD REJECT_REASON "RAM_BELOW_MINIMUM"
NEXT REJECTED
RULE R-LOW-CPU TYPE REQUIRED
WHEN HOST_KIND = "PRODUCTION_SERVER" AND VCPU < 4
DO RECORD HOST_FIT "REJECT"
FORBID DEPLOY_PLATFORM
DO RECORD REJECT_REASON "VCPU_BELOW_MINIMUM"
NEXT REJECTED
"""
        compact = """DOCUMENT COMPACT_EQ
VERSION 1
MODE STRICT
STATES [START, EDIT, VALIDATION, BLOCKED, REJECTED]
TRANSITION [START, EDIT, VALIDATION] -> BLOCKED WHEN EVIDENCE_MISSING = TRUE
TEMPLATE REJECT_HOST
DO RECORD HOST_FIT "REJECT"
FORBID DEPLOY_PLATFORM
NEXT REJECTED
END
SCOPE WHEN HOST_KIND = "PRODUCTION_SERVER"
RULE R-LOW-RAM TYPE REQUIRED
WHEN RAM_GIB < 8
DO APPLY_TEMPLATE REJECT_HOST
DO RECORD REJECT_REASON "RAM_BELOW_MINIMUM"
RULE R-LOW-CPU TYPE REQUIRED
WHEN VCPU < 4
DO APPLY_TEMPLATE REJECT_HOST
DO RECORD REJECT_REASON "VCPU_BELOW_MINIMUM"
END
"""
        ir_expanded = CHECK.parse(expanded)
        ir_compact = CHECK.parse(compact)
        self.assertEqual(ir_expanded, ir_compact)

    def test_compact_constructs_in_markdown_carrier(self):
        markdown = """# Compact Policy
```dsl
DOCUMENT COMPACT_MD
VERSION 1
MODE STRICT
```
```dsl
STATES [PLAN, EDIT, BLOCKED]
TRANSITION [PLAN, EDIT] -> BLOCKED WHEN BLOCKED_FLAG = TRUE
```
```dsl
TEMPLATE T-REQ
DO REQUIRE CHECK_PASSED
NEXT EDIT
END
SCOPE WHEN ACTIVE = TRUE
RULE R-MD-001
WHEN READY = TRUE
DO APPLY_TEMPLATE T-REQ
END
```
"""
        ir = CHECK.parse_markdown(markdown)
        self.assertEqual(["PLAN", "EDIT", "BLOCKED"], ir["states"])
        self.assertEqual(2, len(ir["transitions"]))
        self.assertEqual("AND", ir["rules"][0]["condition"]["operator"])
        self.assertEqual("CHECK_PASSED", ir["rules"][0]["actions"][0]["payload"]["name"])
        self.assertEqual("EDIT", ir["rules"][0]["next"][0]["target"])

    def test_compact_construct_error_diagnostics(self):
        base = "DOCUMENT ERR\nVERSION 1\nMODE STRICT\nSTATES [A, B]\n"
        with self.assertRaisesRegex(CHECK.PolicyError, "unknown template"):
            CHECK.parse(base + "RULE R-1\nWHEN X = 1\nDO APPLY_TEMPLATE MISSING\n")
        with self.assertRaisesRegex(CHECK.PolicyError, "duplicate template"):
            CHECK.parse(base + "TEMPLATE T1\nDO ALLOW X\nEND\nTEMPLATE T1\nDO ALLOW Y\nEND\n")
        with self.assertRaisesRegex(CHECK.PolicyError, "empty template"):
            CHECK.parse(base + "TEMPLATE T1\nEND\n")
        with self.assertRaisesRegex(CHECK.PolicyError, "empty SCOPE block"):
            CHECK.parse(base + "SCOPE WHEN X = 1\nEND\n")
        with self.assertRaisesRegex(CHECK.PolicyError, "SCOPE requires closing END"):
            CHECK.parse(base + "SCOPE WHEN X = 1\nRULE R-1\nWHEN Y = 2\nDO ALLOW Z\n")

    def test_audit_compaction_detects_all_four_patterns(self):
        bloated = """DOCUMENT BLOATED_TEST
VERSION 1
MODE STRICT
STATES [S1, S2, S3, BLOCKED, REJECTED]
TRANSITION S1 -> BLOCKED WHEN ERR = TRUE
TRANSITION S2 -> BLOCKED WHEN ERR = TRUE
TRANSITION S3 -> BLOCKED WHEN ERR = TRUE
RULE R-1
WHEN ENV = "PROD" AND VERY_LONG_PROSE_SYMBOL_THAT_ENCODES_AN_ENTIRE_SENTENCE_WITH_MANY_UNDERSCORES = TRUE
DO RECORD FIT "REJECT"
FORBID DEPLOY_ALL
NEXT REJECTED
RULE R-2
WHEN ENV = "PROD" AND MEM < 8
DO RECORD FIT "REJECT"
FORBID DEPLOY_ALL
NEXT REJECTED
RULE R-3
WHEN ENV = "PROD" AND CPU < 4
DO RECORD FIT "REJECT"
FORBID DEPLOY_ALL
NEXT REJECTED
"""
        report = CHECK.audit_compaction(bloated)
        codes = {item["code"] for item in report["findings"]}
        self.assertEqual(
            {"POLICY-COMPACT-001", "POLICY-COMPACT-002", "POLICY-COMPACT-003", "POLICY-COMPACT-004"},
            codes,
        )
        self.assertGreaterEqual(report["stats"]["estimated_lines_saved"], 8)

    def test_v1_1_registry_fixture_parses_to_closed_v1_1_ir(self):
        ir = CHECK.parse((ROOT / "examples/valid/registry-v1_1.policy").read_text(encoding="utf-8"))
        self.assertEqual("wellmanifest.policy/ir/v1.1", ir["schema"])
        self.assertEqual("wellmanifest.policy/v1.1", ir["dialect"])
        self.assertEqual("1.1", ir["language_version"])
        self.assertEqual(8, len(ir["blocks"]))
        sources = [b for b in ir["blocks"] if b["kind"] == "SOURCE"]
        projections = [b for b in ir["blocks"] if b["kind"] == "PROJECTION"]
        self.assertEqual(4, len(sources))
        self.assertEqual(4, len(projections))

        schema_v1_1 = json.loads((ROOT / "schemas/policy-ir.v1_1.schema.json").read_text(encoding="utf-8"))
        self.assertTrue(CHECK.schema_is_closed(schema_v1_1))
        CHECK.validate_ir(ir)

        uri_rule = next(r for r in ir["rules"] if r["id"] == "REG-URI-001")
        include_action = next(a for a in uri_rule["actions"] if a["opcode"] == "INCLUDE")
        named = CHECK.extract_named_args(include_action)
        self.assertEqual({"TARGET", "TAG"}, set(named))
        self.assertEqual({"node": "symbol", "name": "MCP_V1"}, named["TARGET"])

        mutate_rule = next(r for r in ir["rules"] if r["id"] == "REG-POA-MUTATE-001")
        req_action = next(a for a in mutate_rule["actions"] if a["opcode"] == "REQUIRE")
        self.assertEqual({}, CHECK.extract_named_args(req_action))

    def test_v1_1_invalid_fixtures_and_strict_v1_isolation(self):
        cases = {
            "empty-block.policy": "POLICY-SEMANTIC-001",
            "unknown-builtin-call.policy": "POLICY-SYNTAX-001",
            "duplicate-block-id.policy": "POLICY-SEMANTIC-001",
        }
        for name, code in cases.items():
            with self.subTest(name=name):
                with self.assertRaisesRegex(CHECK.PolicyError, code):
                    CHECK.parse((ROOT / "examples/invalid" / name).read_text(encoding="utf-8"))

        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SEMANTIC-001"):
            CHECK.parse(
                "DOCUMENT DUP_NAMED\nVERSION 1\nMODE STRICT\nRULE R-1\nWHEN X = 1\nDO INCLUDE TARGET = A TARGET = B\n"
            )
        with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SEMANTIC-001"):
            CHECK.parse(
                "DOCUMENT BAD_TYPE\nVERSION 1\nMODE STRICT\nSOURCE S1\n  X : DICT = 1\nEND\n"
            )

        valid_typed = (
            "DOCUMENT TYPED_OK\nVERSION 1\nMODE STRICT\n"
            "SOURCE S1\n"
            "  ENABLED : BOOLEAN = TRUE\n"
            "  RETRIES : INTEGER = -2\n"
            "  RATIO : NUMBER = -1.5\n"
            "  LABEL : STRING = \"ok\"\n"
            "  ENDPOINT : URL = \"https://example.com\"\n"
            "  ROOT : PATH = \"ws\"\n"
            "  OWNERS : LIST = [\"a\", \"b\"]\n"
            "  REF_INT : INTEGER = MAX_RETRIES\n"
            "END\n"
        )
        self.assertEqual("wellmanifest.policy/ir/v1.1", CHECK.parse(valid_typed)["schema"])

        invalid_typed_cases = (
            "ENABLED : BOOLEAN = 1",
            "RETRIES : INTEGER = TRUE",
            "RETRIES : INTEGER = \"1\"",
            "RETRIES : INTEGER = 1.5",
            "RATIO : NUMBER = \"1.5\"",
            "RATIO : NUMBER = FALSE",
            "LABEL : STRING = 42",
            "ENDPOINT : URL = 123",
            "ROOT : PATH = TRUE",
            "OWNERS : LIST = \"a\"",
        )
        for field_line in invalid_typed_cases:
            with self.subTest(field_line=field_line):
                with self.assertRaisesRegex(CHECK.PolicyError, "POLICY-SEMANTIC-001"):
                    CHECK.parse(
                        f"DOCUMENT TYPED_BAD\nVERSION 1\nMODE STRICT\nSOURCE S1\n  {field_line}\nEND\n"
                    )

        ir_v1 = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir_v1["assertions"].append({"node": "null"})
        with self.assertRaisesRegex(CHECK.PolicyError, "null literal requires Policy IR v1.1"):
            CHECK.validate_ir(ir_v1)

        ir_v1_call = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        ir_v1_call["assertions"].append({"node": "call", "function": "COUNT", "args": [{"node": "symbol", "name": "X"}]})
        with self.assertRaisesRegex(CHECK.PolicyError, "call expression requires Policy IR v1.1"):
            CHECK.validate_ir(ir_v1_call)

    def test_malformed_unhashable_scalars_raise_policy_error_not_type_error(self):
        malformed_expressions = (
            {"node": []},
            {"node": "unary", "operator": [], "operand": {"node": "literal", "value": 1}},
            {"node": "binary", "operator": [], "left": {"node": "literal", "value": 1}, "right": {"node": "literal", "value": 2}},
            {"node": "literal", "value": []},
            {"node": "literal", "value": {}},
            {"node": "literal", "value": None},
            {"node": "literal", "value": float("nan")},
        )
        for expr in malformed_expressions:
            with self.subTest(expr=expr):
                with self.assertRaises(CHECK.PolicyError) as ctx:
                    CHECK.validate_expression(expr)
                self.assertEqual("POLICY-SEMANTIC-001", ctx.exception.code)

        with self.assertRaises(CHECK.PolicyError) as ctx:
            CHECK.validate_expression(
                {"node": "call", "function": [], "args": [{"node": "symbol", "name": "X"}]},
                allow_v1_1=True,
            )
        self.assertEqual("POLICY-SEMANTIC-001", ctx.exception.code)

        base_v1 = CHECK.parse((ROOT / "examples/valid/contributing.policy").read_text(encoding="utf-8"))
        for mutator in (
            lambda ir: ir["document"].__setitem__("mode", []),
            lambda ir: ir["rules"][0].__setitem__("type", []),
            lambda ir: ir["bindings"][0].__setitem__("operator", []),
            lambda ir: ir["environment"][1].__setitem__("value_type", []),
        ):
            ir = json.loads(json.dumps(base_v1))
            mutator(ir)
            with self.assertRaises(CHECK.PolicyError) as ctx:
                CHECK.validate_ir(ir)
            self.assertEqual("POLICY-SEMANTIC-001", ctx.exception.code)

        base_v1_1 = CHECK.parse((ROOT / "examples/valid/registry-v1_1.policy").read_text(encoding="utf-8"))
        for mutator in (
            lambda ir: ir["blocks"][0].__setitem__("kind", []),
            lambda ir: ir["blocks"][0]["fields"][0].__setitem__("value_type", []),
        ):
            ir = json.loads(json.dumps(base_v1_1))
            mutator(ir)
            with self.assertRaises(CHECK.PolicyError) as ctx:
                CHECK.validate_ir(ir)
            self.assertEqual("POLICY-SEMANTIC-001", ctx.exception.code)

    def test_markdown_rejects_duplicate_normative_documents_and_preserves_independent_ones(self):
        first = "```dsl\nDOCUMENT FIRST\nVERSION 1\nMODE STRICT\n```\n"
        duplicates = (
            '```dsl\nDOCUMENT SECOND\nVERSION 1\nMODE STRICT\nSCHEMA "wellmanifest.policy/v1"\nDO RUN evil\n```\n',
            '```dsl\nDOCUMENT SECOND\nVERSION 1\nMODE STRICT\nSCHEMA "wellmanifest.policy/v1.1"\n```\n',
            '```dsl\nDOCUMENT SECOND\nVERSION 1\nMODE STRICT\nSCHEMA "policy-sh@1"\n```\n',
            "```dsl\nDOCUMENT SECOND\nVERSION 1\nMODE STRICT\n```\n",
        )
        for second in duplicates:
            with self.subTest(second=second):
                with self.assertRaisesRegex(CHECK.PolicyError, "duplicate Policy DSL DOCUMENT"):
                    CHECK.parse_markdown(first + "\n" + second)

        mixed_schema = (
            '```dsl\nDOCUMENT MIXED\nVERSION 1\nMODE STRICT\n'
            'SCHEMA "wellmanifest.policy/v1"\nSCHEMA "wellmanifest.twin-lifecycle/v1"\n```\n'
        )
        with self.assertRaisesRegex(CHECK.PolicyError, "mixes Policy DSL and external SCHEMA"):
            CHECK.parse_markdown(mixed_schema)

        preserved = (
            '```dsl\nDOCUMENT BEFORE_EXT\nVERSION 1\nMODE STRICT\nSCHEMA "wellmanifest.twin-lifecycle/v1"\n```\n'
            '```dsl\nDOCUMENT <PLACEHOLDER>\nVERSION 1\nMODE STRICT\n```\n'
            '```dsl\nDOCUMENT MAIN_POLICY\nVERSION 2\nMODE STRICT\n```\n'
            '```dsl\nDOCUMENT AFTER_EXT\nVERSION 1\nMODE STRICT\nSCHEMA "wellmanifest.merge-decision/v1"\n```\n'
            "```dsl\nSTATE EDIT\nSTATE DONE\nRULE R-1\nWHEN OK = TRUE\nDO REQUIRE PASS\nNEXT DONE\n```\n"
        )
        ir = CHECK.parse_markdown(preserved)
        self.assertEqual("MAIN_POLICY", ir["document"]["name"])
        self.assertEqual(["R-1"], [r["id"] for r in ir["rules"]])


if __name__ == "__main__":
    unittest.main()

