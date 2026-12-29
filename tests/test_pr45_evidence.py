"""Check historical wellmanifest/policy-dsl/p-02 evidence against the exact source merge."""

import hashlib
import json
import os
import subprocess
import unittest
from pathlib import Path


class HistoricalEvidenceTests(unittest.TestCase):
    def test_pr45_evidence_matches_reviewed_merge(self):
        repo_root = Path(__file__).resolve().parents[1]

        def unique_keys(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise ValueError("Duplicate JSON key")
            return obj

        raw = (repo_root / "docs/evidence/PR-45.json").read_text(encoding="utf-8")
        doc = json.loads(raw, object_pairs_hook=unique_keys)
        self.assertEqual(
            doc["schema"], "wellmanifest.urg/criterion-evidence-record/v1alpha1"
        )
        self.assertEqual(doc["repository"], "wellmanifest/policy-dsl")
        self.assertEqual(doc["task_ref"], "wellmanifest/policy-dsl/p-02")
        self.assertEqual(doc["pr_number"], 45)
        self.assertEqual(
            doc["pr_url"], "https://github.com/wellmanifest/policy-dsl/pull/45"
        )
        self.assertEqual(doc["head_sha"], "e8686312ace18624b6fe97b108cc4cd4bfb4b6c5")
        self.assertEqual(
            doc["merge_commit"], "a2c506aa4987f884d441635da3915345443564f2"
        )
        self.assertEqual(doc["review_id"], "PRR_kwDOT4mizc8AAAABgptJ0g")
        self.assertEqual(
            set(doc["fixture_files"]),
            {
                "docs/LOGIC_FLOW.md",
                "docs/VALIDATION_PATH.md",
                "tests/test_validation_path.py",
            },
        )
        for rel_path, expected_sha in doc["fixture_files"].items():
            # Read the file as merged in PR #45, even if a later commit changed it.
            ref = doc["merge_commit"] + ":" + rel_path
            source = subprocess.check_output(
                ["git", "--no-replace-objects", "cat-file", "blob", ref],
                cwd=repo_root,
                env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
            )
            self.assertEqual(hashlib.sha256(source).hexdigest(), expected_sha, ref)

        records = doc["evidence_records"]
        self.assertEqual(len(records), 1)
        for record in records:
            self.assertEqual(record["criterion_version"], 1)
            self.assertTrue(
                record["criterion_sha256"].startswith(
                    record["criterion_id"].rsplit(":", 1)[1]
                )
            )
            self.assertNotEqual(record["actor"], record["verifier_actor"])
            self.assertIs(record["authority"], False)
            self.assertIs(record["acceptance_granted"], False)
            self.assertEqual(record["production_gate"], "HOLD")
