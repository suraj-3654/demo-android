"""The .flow-kit/ feature records are committed; per-developer state in .flow-kit/.local/ is not."""

import json
import re
import unittest

from flow_repo import BRANCH, FEATURE, REVIEW, TDD, CASE, FlowRepoCase


class FlowKitTrackingTests(FlowRepoCase):
    # ------------------------------------------------------------- tests

    def test_install_creates_committed_layout_idempotently(self):
        flow = self.root / ".flow-kit"
        self.assertIn(".local/\n", (flow / ".gitignore").read_text())
        self.assertIn("merge=union", (flow / ".gitattributes").read_text())
        self.assertTrue((flow / "README.md").is_file())
        self.assertFalse((self.root / ".gitignore").exists())
        tracked = self.git("ls-files", ".flow-kit").splitlines()
        self.assertEqual(sorted(tracked), [".flow-kit/.gitattributes", ".flow-kit/.gitignore", ".flow-kit/README.md",
                                           ".flow-kit/config.json", ".flow-kit/kit.json"])
        self.assertNotIn("records    .flow-kit/", self.install())
        self.assertEqual(self.git("status", "--porcelain", "--", ".flow-kit"), "")

    def test_install_makes_vscode_ask_before_a_chat_approval(self):
        settings = self.root / ".vscode/settings.json"
        rules = json.loads(settings.read_text())["chat.tools.terminal.autoApprove"]
        self.assertEqual(list(rules.values()), [False])
        rule = re.compile(next(iter(rules)).strip("/"))
        self.assertTrue(rule.search("python3 tools/flow/flow.py approve plan --from-chat --expect 0a1b"))
        self.assertTrue(rule.search("py tools\\flow\\flow.py approve S001"))
        self.assertFalse(rule.search("python3 tools/flow/flow.py approve plan --preview"))

        settings.write_text(json.dumps({"editor.tabSize": 4, "chat.tools.terminal.autoApprove": {"rm": False}}))
        self.assertIn("settings   .vscode/settings.json", self.install())
        merged = json.loads(settings.read_text())
        self.assertEqual(merged["editor.tabSize"], 4)
        self.assertEqual(sorted(merged["chat.tools.terminal.autoApprove"].values()), [False, False])
        self.assertNotIn(".vscode/settings.json", self.install())

        settings.write_text('{\n  // team settings\n  "editor.tabSize": 2\n}\n')
        self.assertIn("MERGE      .vscode/settings.json", self.install())
        self.assertIn("// team settings", settings.read_text())

    def test_feature_records_are_tracked_and_local_state_ignored(self):
        self.git("switch", "-q", "-c", BRANCH)
        result = self.start()
        self.assertEqual(result["warnings"], [])
        self.assertTrue(result["tracking"]["records_tracked"])
        self.assertTrue(result["tracking"]["local_ignored"])
        self.assertEqual((self.root / ".flow-kit/.local/active").read_text().strip(), "PAY-1-refund")
        self.assertEqual(sorted(self.status_lines()), [
            f"?? {FEATURE}/events.jsonl", f"?? {FEATURE}/feature.json", f"?? {FEATURE}/inputs/task.md"])
        for path in (".flow-kit/.local/active", ".flow-kit/.local/tmp/cases.json",
                     ".flow-kit/.local/pr-reviews/PR-1/review.md", ".flow-kit/.local/design-docs/x.md",
                     f"{FEATURE}/~$dt-testcases.xlsx", f"{FEATURE}/.~dt-abc.tmp"):
            self.assertTrue(self.ignored(path), path)
        for path in (f"{FEATURE}/plan.md", f"{FEATURE}/dt-testcases.xlsx", f"{FEATURE}/dt-testcases.csv",
                     ".flow-kit/config.json"):
            self.assertFalse(self.ignored(path), path)
        attrs = self.git("check-attr", "merge", "diff", "--", f"{FEATURE}/events.jsonl", f"{FEATURE}/dt-testcases.xlsx")
        self.assertIn("events.jsonl: merge: union", attrs)
        self.assertIn("dt-testcases.xlsx: diff: unset", attrs)
        feature = json.loads((self.root / FEATURE / "feature.json").read_text())
        self.assertEqual((feature["schema_version"], feature["status"], feature["branch"]), (1, "active", BRANCH))
        main = self.design.git("rev-parse", "HEAD")
        self.assertEqual((feature["tdd"]["paths"], feature["tdd"]["sha"]), ([TDD], main))
        event = self.events()[0]
        self.assertEqual((event["event"], event["user"], event["branch"]), ("start", "Dev One", BRANCH))
        self.assertEqual((event["tdd"]["sha"], event["design_main"]), (main, main))
        self.assertTrue(self.ignored(result["tdd"]["local_paths"][0]))
        self.assertNotIn("dev@example.com", (self.root / FEATURE / "events.jsonl").read_text())

    def test_uncommitted_paths_are_exact_for_modified_files(self):
        self.git("switch", "-q", "-c", BRANCH)
        self.start()
        self.commit("records")
        (self.root / FEATURE / "inputs/task.md").write_text("# Task\n\nchanged\n")
        (self.root / FEATURE / "plan.md").write_text("# Plan\n")
        self.assertEqual(self.cli("status")["record"]["uncommitted"],
                         [f"{FEATURE}/inputs/task.md", f"{FEATURE}/plan.md"])

    def test_root_ignore_rule_is_reported(self):
        (self.root / ".gitignore").write_text(".flow-kit/\n")
        result = self.start()
        self.assertFalse(result["tracking"]["records_tracked"])
        self.assertIn(".gitignore:1:.flow-kit/", result["tracking"]["ignored_by"])
        self.assertTrue(any("Git ignores .flow-kit/" in w for w in result["warnings"]))

    def test_active_feature_follows_the_branch_not_a_committed_pointer(self):
        self.git("switch", "-q", "-c", "wip")
        self.start()
        self.commit("records")
        (self.root / ".flow-kit/.local/active").unlink()
        self.assertEqual(self.cli("status")["found_by"], "feature.json branch")
        self.git("switch", "-q", "-c", "other")
        self.assertEqual(self.cli("status", ok=False)["error"], "No active feature.")
        (self.root / ".flow-kit/.local/active").write_text("PAY-1-refund\n")
        self.assertEqual(self.cli("status")["found_by"], "last /flow-start")
        self.assertIsNone(self.cli("pr-review", "7")["feature_record"])
        self.git("switch", "-q", "develop")
        self.assertFalse((self.root / FEATURE).exists())

    def test_dt_csv_copy_tracks_the_workbook(self):
        folder = self.approved_steps()
        cases = self.root / ".flow-kit/.local/tmp/cases.json"
        cases.write_text(json.dumps([CASE]))
        self.assertEqual(self.cli("dt-generate", str(cases))["csv"], f"{FEATURE}/dt-testcases.csv")
        self.assertEqual(self.cli("status")["dt"]["csv"], "fresh")
        self.set_dt_result("Pass")
        status = self.cli("status")
        self.assertEqual((status["dt"]["pass"], status["dt"]["csv"]), (1, "stale"))
        self.cli("dt-export")
        self.assertEqual(self.cli("status")["dt"]["csv"], "fresh")
        self.assertIn(",Pass,", (folder / "dt-testcases.csv").read_text())
        self.assertNotIn("\r", (folder / "dt-testcases.csv").read_bytes().decode())
        self.assertEqual([p.name for p in folder.iterdir() if p.suffix == ".tmp"], [])

    def test_complete_marks_the_record_and_appends_events(self):
        folder = self.ready_feature()
        status = self.cli("status")
        self.assertTrue(status["ready_for_pr"])
        self.assertIn("flow.py complete", status["next_step"])
        result = self.cli("complete", "--pr", "42")
        self.assertIn(f"{FEATURE}/feature.json", result["uncommitted"])
        self.assertTrue(all(p.startswith(".flow-kit/") for p in result["uncommitted"]), result["uncommitted"])
        feature = json.loads((folder / "feature.json").read_text())
        self.assertEqual((feature["status"], feature["pr"]), ("completed", "42"))
        self.assertEqual(feature["completed_head"], self.git("rev-parse", "HEAD"))
        self.assertEqual((feature["completed_tdd"]["sha"], feature["completed_tdd"]["outdated"]),
                         (self.design.git("rev-parse", "HEAD"), False))
        self.assertEqual([e["event"] for e in self.events()],
                         ["start", "approve", "approve", "approve", "done", "approve", "dt-generate", "complete"])
        self.assertIn("Commit .flow-kit/PAY-1-refund/", self.cli("status")["next_step"])
        self.commit("PAY-1 records")
        self.assertTrue(self.cli("status")["next_step"].startswith("Ready for PR: paste"))
        self.assertIn("completed feature record", self.start(ok=False)["error"])
        self.assertTrue(self.start("--reopen")["reopened"])
        self.assertEqual(json.loads((folder / "feature.json").read_text())["status"], "active")
        self.assertEqual(self.events()[-1]["event"], "reopen")

    def test_complete_refuses_an_unready_feature(self):
        self.git("switch", "-q", "-c", BRANCH)
        self.start()
        result = self.cli("complete", ok=False)
        self.assertEqual(result["next_step"], "Fill inputs/task.md (/flow-start).")

    def test_scope_lists_records_apart_from_code_and_pr_review_stays_local(self):
        self.ready_feature()
        (self.root / "App").mkdir()
        (self.root / "App/Refund.swift").write_text("struct Refund {}\n")
        self.commit("PAY-1")
        other = self.root / ".flow-kit/PAY-9-other"
        other.mkdir()
        (other / "plan.md").write_text("# Plan\n")
        scope = self.cli("scope", "--base", "develop")
        self.assertEqual([f["path"] for f in scope["files"]], ["App/Refund.swift"])
        self.assertEqual(scope["feature_dir"], FEATURE)
        self.assertIn(f"{FEATURE}/plan.md", [f["path"] for f in scope["flow_kit_files"]])
        self.assertEqual(scope["flow_kit_outside_feature"], [".flow-kit/PAY-9-other/plan.md"])
        (other / "plan.md").unlink()
        other.rmdir()

        review = self.cli("pr-review", "1234")
        self.assertEqual(review["review_file"], ".flow-kit/.local/pr-reviews/PR-1234/review.md")
        self.assertEqual(review["feature_record"]["dir"], FEATURE)
        self.assertIn("dt_csv", review["feature_record"]["files"])
        # App/Refund.swift was committed after S001's sign-off, so the reviewer sees it as unapproved.
        self.assertEqual(review["feature_record"]["review_pending"], ["S001"])
        self.assertEqual(len(review["feature_record"]["reviews"]["unapproved_commits"]), 1)
        self.assertEqual(review["feature_record"]["reviews"]["code"]["S001"]["state"], "approved")
        (self.root / review["review_file"]).write_text(REVIEW)
        self.assertEqual(self.status_lines(), [])
        self.assertEqual(self.cli("pr-review", "1234")["review"]["total"], 1)

    def test_list_shows_every_feature_record(self):
        self.git("switch", "-q", "-c", BRANCH)
        self.start()
        self.cli("start", "PAY-1", "refund-followup", "--tdd", TDD)
        features = self.cli("list")["features"]
        self.assertEqual([f["dir"] for f in features], [FEATURE, f"{FEATURE}-followup"])


if __name__ == "__main__":
    unittest.main()
