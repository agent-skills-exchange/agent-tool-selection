"""Offline packaging checks; never read host state or execute skill instructions."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ["preferred-tools", "local-delegate", "local-inference-kaizen"]
LINK = re.compile(r"\[[^\]]*\]\(([^\s)]+)\)")


class PackageTests(unittest.TestCase):
    def test_collection_and_manifests(self):
        index = json.loads((ROOT / "dependencies.json").read_text())
        self.assertEqual(set(index["skills"]), set(EXPECTED))
        self.assertEqual({p.name for p in (ROOT / "skills").iterdir()}, set(EXPECTED))
        for name in EXPECTED:
            package = ROOT / "skills" / name
            manifest = json.loads((package / "dependencies.json").read_text())
            self.assertEqual(manifest["schema_version"], 1)
            self.assertIn("guidance", manifest["features"])
            self.assertEqual(manifest["credentials"], [])
            entry = (package / "SKILL.md").read_text()
            self.assertTrue(entry.startswith("---\nname: " + name + "\ndescription: "))
            self.assertIn("agent-skills-exchange-dependencies: dependencies.json", entry)
            self.assertEqual(index["skills"][name]["manifest"], "skills/" + name + "/dependencies.json")

    def test_local_references_complete(self):
        for path in ROOT.rglob("*.md"):
            for target in LINK.findall(path.read_text()):
                if "://" in target or target.startswith("#"):
                    continue
                actual = (path.parent / target.split("#")[0]).resolve()
                self.assertTrue(actual.is_relative_to(ROOT))
                self.assertTrue(actual.is_file(), str(path.relative_to(ROOT)) + ": " + target)

    def test_no_private_host_paths(self):
        forbidden = re.compile(r"/(?:home|Users)/[^/\s]+/|/data_drive/|BWS_ACCESS_TOKEN|TELEGRAM_BOT_TOKEN")
        for path in ROOT.rglob("*"):
            # Test fixtures/rules can themselves name forbidden patterns; inspect
            # all distributable executable code as well as documentation/config.
            code = path.is_relative_to(ROOT / "skills") and path.suffix in {".py", ".sh"}
            if path.is_file() and (path.suffix in {".md", ".json", ".yml"} or code):
                self.assertIsNone(forbidden.search(path.read_text()), str(path.relative_to(ROOT)))

    def test_source_has_no_discovery_aliases(self):
        for path in (ROOT / "skills").rglob("*"):
            self.assertFalse(path.is_symlink())
