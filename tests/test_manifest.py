import hashlib
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DslManifestTest(unittest.TestCase):
    def test_version_and_artifact_digests(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), manifest["version"])

        paths = [artifact["path"] for artifact in manifest["artifacts"]]
        self.assertEqual(len(paths), len(set(paths)))
        for artifact in manifest["artifacts"]:
            with self.subTest(path=artifact["path"]):
                path = ROOT / artifact["path"]
                self.assertTrue(path.is_file())
                digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(artifact["digest"], digest)

    def test_sales_profile_is_published_by_the_manifest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        paths = {artifact["path"] for artifact in manifest["artifacts"]}
        expected = {
            "docs/DOMAIN_VOCABULARY_PL.md",
            "profiles/sales/README.md",
            "profiles/sales/ADOPTION_PL.md",
            "profiles/sales/subactor-sales.policy",
            "profiles/sales/offer-catalog.json",
            "profiles/sales/decision-matrix.json",
            "profiles/sales/reference_engine.py",
            "schemas/sales-request.schema.json",
            "schemas/sales-offer-catalog.schema.json",
            "schemas/sales-decision.schema.json",
            "tests/test_sales_profile.py",
        }
        self.assertTrue(expected <= paths)
        self.assertIn("profiles/**", manifest["ownedPaths"])

    def test_llm_credential_profile_is_published_by_the_manifest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        paths = {artifact["path"] for artifact in manifest["artifacts"]}
        expected = {
            "profiles/llm-credential/README.md",
            "profiles/llm-credential/ADOPTION.md",
            "profiles/llm-credential/subactor-llm-credential.policy",
            "profiles/llm-credential/strategy-catalog.json",
        }
        self.assertTrue(expected <= paths)
        self.assertIn(
            "profiles/llm-credential/subactor-llm-credential.policy",
            manifest["conformance"]["validExamples"],
        )

    def test_offer_studio_profile_is_published_by_the_manifest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        paths = {artifact["path"] for artifact in manifest["artifacts"]}
        expected = {
            "profiles/offer-studio/README.md",
            "profiles/offer-studio/offer-studio.policy",
            "profiles/offer-studio/reference_engine.py",
            "schemas/offer-studio-request.schema.json",
            "schemas/offer-studio-decision.schema.json",
            "tests/test_offer_studio_profile.py",
        }
        self.assertTrue(expected <= paths)
        self.assertIn(
            "profiles/offer-studio/offer-studio.policy", manifest["conformance"]["validExamples"]
        )

    def test_device_profile_is_published_by_the_manifest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        paths = {artifact["path"] for artifact in manifest["artifacts"]}
        expected = {
            "profiles/device/README.md",
            "profiles/device/device.policy",
            "profiles/device/reference_engine.py",
            "schemas/device-request.schema.json",
            "schemas/device-decision.schema.json",
            "tests/test_device_profile.py",
        }
        self.assertTrue(expected <= paths)
        self.assertIn(
            "profiles/device/device.policy", manifest["conformance"]["validExamples"]
        )

    def test_service_composition_profile_is_published_by_the_manifest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        paths = {artifact["path"] for artifact in manifest["artifacts"]}
        expected = {
            "profiles/service-composition/service-composition.policy",
            "profiles/service-composition/reference_engine.py",
            "tests/test_service_composition_profile.py",
        }
        self.assertTrue(expected <= paths)
        self.assertIn(
            "profiles/service-composition/service-composition.policy",
            manifest["conformance"]["validExamples"],
        )

    def test_dsl_standards_lock_contract_digest(self):
        manifest = json.loads((ROOT / "dsl-manifest.json").read_text(encoding="utf-8"))
        lock = manifest["standardsLock"]
        self.assertEqual(lock["schema"], "wellmanifest.standards-lock/v1")
        by_standard = {entry["standard"]: entry for entry in lock["entries"]}
        self.assertIn("wellmanifest.dsl", by_standard)
        self.assertNotIn("wellmanifest.wellm", by_standard)
        dsl = by_standard["wellmanifest.dsl"]
        self.assertEqual(dsl["revision"], "c9b44856168e80a0738342d0551c0f2ff64012c2")
        self.assertEqual(len(dsl["contracts"]), 1)
        self.assertEqual(
            dsl["contracts"][0]["digest"],
            "sha256:e64b59c27c6ae20b7a889b03a33eddaab80c29d93492ac838bd6e06e6a74cf15",
        )
        self.assertIn(dsl["revision"], manifest["$schema"])


if __name__ == "__main__":
    unittest.main()
