"""flow-kit is versioned: VERSION is the source, install.py records what it installed in
.flow-kit/kit.json, flow.py reports drift from it, and feature records carry the version."""

import json
import re
import subprocess
import sys
import unittest

from design_repo import env
from flow_repo import ROOT, FlowRepoCase
import flow


class VersioningTests(FlowRepoCase):
    def version(self):
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()

    def run_install(self, *extra):
        return subprocess.run([sys.executable, str(ROOT / "install.py"), "--platform", "ios", *extra, str(self.root)],
                              capture_output=True, text=True, env=env())

    def kit_record(self):
        return json.loads((self.root / ".flow-kit/kit.json").read_text(encoding="utf-8"))

    def save_kit_record(self, record):
        (self.root / ".flow-kit/kit.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    # ------------------------------------------------------------- tests

    def test_version_is_semver_and_has_a_changelog_entry(self):
        version = self.version()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertIn(f"## [{version}]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        for command in ([sys.executable, str(ROOT / "install.py"), "--version"],
                        [sys.executable, "tools/flow/flow.py", "--version"]):
            run = subprocess.run(command, cwd=self.root, capture_output=True, text=True, env=env())
            self.assertEqual(run.stdout.strip(), f"flow-kit {version}", command)

    def test_install_records_the_version_and_every_kit_file(self):
        version, record = self.version(), self.kit_record()
        self.assertEqual((record["name"], record["version"], record["platform"]), ("flow-kit", version, "ios"))
        for path in ("tools/flow/flow.py", "tools/flow/VERSION", ".github/skills/flow-approve/SKILL.md",
                     ".github/skills/flow-dt/Developer_Test_Case_Template.xlsx"):
            self.assertEqual(record["files"][path], flow.kit_file_hash(self.root / path), path)
        self.assertNotIn(".github/copilot-instructions.md", record["files"])
        self.assertEqual((self.root / "tools/flow/VERSION").read_text().strip(), version)
        result = self.cli("version")
        self.assertEqual((result["version"], result["kit"]["installed"], result["kit"]["note"]), (version, version, None))
        self.assertIn(f"flow-kit {version} installed for ios", self.install())
        self.assertIn("(reinstall)", self.install())
        self.assertEqual(self.git("status", "--porcelain", "--", ".flow-kit", "tools", ".github/skills"), "")

    def test_feature_records_carry_the_version(self):
        version = self.version()
        folder = self.ready_feature()
        self.cli("complete")
        feature = json.loads((folder / "feature.json").read_text())
        self.assertEqual(feature["flow_kit"], {"created_with": version, "completed_with": version})
        self.assertEqual({e["kit"] for e in self.events()}, {version})
        review = self.cli("pr-review", "7")
        self.assertEqual(review["feature_record"]["flow_kit"]["created_with"], version)
        self.assertEqual(review["kit"]["installed"], version)

    def test_status_reports_changed_kit_files_and_a_partial_upgrade(self):
        self.git("switch", "-q", "-c", "feature/PAY-1-refund")
        self.start()
        persona = self.root / ".github/skills/flow-review/personas/security.md"
        original = persona.read_bytes()
        persona.write_text(persona.read_text() + "\n- Local rule.\n")
        (self.root / ".github/skills/flow-dt/SKILL.md").unlink()
        kit = self.cli("status")["kit"]
        self.assertEqual(kit["modified"], [".github/skills/flow-review/personas/security.md"])
        self.assertEqual(kit["missing"], [".github/skills/flow-dt/SKILL.md"])
        self.assertIn("2 flow-kit file(s) differ", kit["note"])
        persona.write_bytes(original.replace(b"\n", b"\r\n"))
        self.assertEqual(self.cli("status")["kit"]["modified"], [], "a CRLF checkout is not a change")

        self.install()
        self.assertIsNone(self.cli("status")["kit"]["note"], "re-installing restores the files")
        (self.root / "tools/flow/VERSION").write_text("0.99.0\n")
        kit = self.cli("status")["kit"]
        self.assertEqual((kit["version"], kit["installed"]), ("0.99.0", self.version()))
        self.assertIn("incomplete", kit["note"])

    def test_upgrade_removes_files_the_previous_version_installed(self):
        stale = self.write(".github/skills/flow-old/SKILL.md", "old skill\n")
        edited = self.write("tools/flow/old_helper.py", "# edited locally\n")
        readme = self.write("README.md", "# App\n")
        record = self.kit_record()
        record["version"] = "0.1.0"
        record["files"].update({".github/skills/flow-old/SKILL.md": flow.kit_file_hash(stale),
                                "tools/flow/old_helper.py": "0" * 64,
                                "README.md": flow.kit_file_hash(readme),
                                "tools/flow/../../README.md": flow.kit_file_hash(readme)})
        self.save_kit_record(record)

        out = self.install()
        self.assertIn("(upgrade from 0.1.0)", out)
        self.assertIn("removed    .github/skills/flow-old/SKILL.md", out)
        self.assertFalse((self.root / ".github/skills/flow-old").exists())
        self.assertIn("KEEP       tools/flow/old_helper.py", out)
        self.assertTrue(edited.exists() and readme.exists())
        record = self.kit_record()
        self.assertEqual(record["version"], self.version())
        self.assertFalse({".github/skills/flow-old/SKILL.md", "README.md"} & set(record["files"]))

    def test_a_downgrade_needs_allow_downgrade(self):
        record = self.kit_record()
        record["version"] = "99.0.0"
        self.save_kit_record(record)
        refused = self.run_install()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("--allow-downgrade", refused.stderr)
        self.assertEqual(self.kit_record()["version"], "99.0.0")

        allowed = self.run_install("--allow-downgrade")
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertIn("(downgrade from 99.0.0)", allowed.stdout)
        self.assertEqual(self.kit_record()["version"], self.version())

    def test_an_unversioned_install_is_reported_and_upgraded(self):
        (self.root / ".flow-kit/kit.json").unlink()
        (self.root / "tools/flow/VERSION").unlink()
        result = self.cli("version")
        self.assertIsNone(result["version"])
        self.assertIn("kit.json is missing", result["kit"]["note"])
        self.assertIn("(upgrade from an unversioned install)", self.install())
        self.assertIsNone(self.cli("version")["kit"]["note"])


if __name__ == "__main__":
    unittest.main()
