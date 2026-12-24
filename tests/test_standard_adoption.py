import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE = ROOT / ".governance"


def load(name):
    return json.loads((GOVERNANCE / name).read_text(encoding="utf-8"))


class StandardAdoptionTest(unittest.TestCase):
    """An adoption record repeats a managed lock; it never states a pin of its own."""

    def test_revision_and_version_come_from_a_managed_lock(self):
        standard = load("manifest.lock.json")["standard"]
        worktrees = load("worktrees.lock.json")["dependency"]
        pins = {pin["id"]: (pin["version"], pin["sourceRevision"]) for pin in (standard, worktrees)}
        adoptions = load("standard-adoption.json")["adoptions"]
        self.assertEqual({a["id"]: (a["version"], a["revision"]) for a in adoptions}, pins)

    def test_digests_match_the_files(self):
        for adoption in load("standard-adoption.json")["adoptions"]:
            named = [(a["target"], a["sha256"]) for a in adoption["artifacts"]]
            named += [(e["uri"], e["sha256"]) for e in adoption["evidence"]]
            for name, digest in named:
                with self.subTest(adoption=adoption["id"], path=name):
                    self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest)

    def test_local_files_do_not_prove_hosted_levels(self):
        for adoption in load("standard-adoption.json")["adoptions"]:
            if adoption["level"] in {"S3", "S4", "S5"}:
                proofs = [e["uri"] for e in adoption["evidence"] if e["level"] == adoption["level"]]
                self.assertTrue(proofs and all(uri.startswith("https://") for uri in proofs), adoption["id"])

    def test_audit_finds_missing_requirements_but_no_false_record(self):
        audit = subprocess.run(
            [sys.executable, "-B", str(GOVERNANCE / "standard_pack_check.py"), "--root", str(ROOT)],
            capture_output=True, text=True, check=False)
        codes = {line.split(":")[0] for line in audit.stdout.splitlines() if line.startswith("STD-")}
        self.assertLessEqual(codes, {"STD-PACK-LEVEL", "STD-PACK-MISSING"}, audit.stdout + audit.stderr)


if __name__ == "__main__":
    unittest.main()
