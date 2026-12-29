# SPDX-License-Identifier: Apache-2.0
"""Tests for profiles/dockuri.json read-only catalog manifest."""

from __future__ import annotations

import importlib.util
import inspect
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "profiles" / "dockuri.json"
SECRET_PATTERN = re.compile(
    r"(?:"
    + "gh" + r"p_|"
    + "github_" + r"pat_|"
    + "sk" + r"-[A-Za-z0-9_-]{12,}|"
    + "AK" + r"IA[0-9A-Z]{16}|"
    + "PRIV" + r"ATE KEY|"
    + r"bearer\s+[A-Za-z0-9._-]{16,})",
    re.IGNORECASE,
)


def _load_strict(path: Path) -> dict:
    def unique_object(pairs: list[tuple[str, object]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def _load_module_from_path(rel_path: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(f"pdsl_manifest_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PolicyDslDockuriManifestTests(unittest.TestCase):
    def test_manifest_is_closed_read_only_and_secret_free(self) -> None:
        raw_text = MANIFEST_PATH.read_text(encoding="utf-8")
        self.assertIsNone(SECRET_PATTERN.search(raw_text))

        manifest = _load_strict(MANIFEST_PATH)
        self.assertEqual(manifest["schema"], "wellmanifest.dockuri/manifest/v1")
        self.assertEqual(manifest["app"], "wellmanifest-policy-dsl")
        self.assertEqual(manifest["repository"], "https://github.com/wellmanifest/policy-dsl")
        self.assertEqual(manifest["authority"], "catalog_only_no_execution_grant")
        self.assertIs(manifest["grants_execution_authority"], False)

        ops = manifest["operations"]
        self.assertEqual(len(ops), 5)
        ids = [op["id"] for op in ops]
        uris = [op["uri"] for op in ops]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(uris), len(set(uris)))

        for op in ops:
            self.assertTrue(op["uri"].startswith("proc://wellmanifest-policy-dsl/"))
            self.assertTrue(op["uri"].endswith("/v1"))
            self.assertTrue(op["effects"])
            self.assertTrue(set(op["effects"]).issubset({"pure", "read"}))
            self.assertEqual(op["inputSchema"]["type"], "object")
            self.assertIs(op["inputSchema"]["additionalProperties"], False)

        by_id = {op["id"]: op for op in ops}
        self.assertNotIn("audit_compaction", ids)
        self.assertIn("audit_policy_dsl_compaction", ids)
        audit_op = by_id["audit_policy_dsl_compaction"]
        self.assertEqual(audit_op["name"], "audit_policy_dsl_compaction")
        self.assertEqual(audit_op["uri"], "proc://wellmanifest-policy-dsl/audit-compaction/v1")
        self.assertEqual(audit_op["runtimeRef"], "tests/policy_dsl_check.py:audit_compaction")
        self.assertIn("canonical-provider-policy-dsl", audit_op["tags"])

    def test_runtime_refs_resolve_match_signatures_and_smoke_parse(self) -> None:
        manifest = _load_strict(MANIFEST_PATH)
        resolved: dict[str, object] = {}
        for op in manifest["operations"]:
            rel_path, symbol = op["runtimeRef"].split(":", 1)
            self.assertTrue(
                rel_path.startswith(("tests/", "profiles/")),
                rel_path,
            )
            module = _load_module_from_path(rel_path)
            target = getattr(module, symbol, None)
            self.assertTrue(callable(target), f"{op['runtimeRef']} is not callable")
            params = set(inspect.signature(target).parameters)
            declared = set(op["inputSchema"]["properties"])
            required = set(op["inputSchema"]["required"])
            self.assertTrue(required.issubset(params))
            self.assertTrue(declared.issubset(params))
            resolved[op["id"]] = target

        policy_src = (
            ROOT / "profiles" / "service-composition" / "service-composition.policy"
        ).read_text(encoding="utf-8")
        parse_fn = resolved["parse_policy"]
        assert callable(parse_fn)
        ir = parse_fn(policy_src)
        self.assertIsInstance(ir, dict)

        audit_fn = resolved["audit_policy_dsl_compaction"]
        assert callable(audit_fn)
        audit_res = audit_fn(policy_src)
        self.assertIsInstance(audit_res, dict)


if __name__ == "__main__":
    unittest.main()
