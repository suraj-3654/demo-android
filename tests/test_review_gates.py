"""The developer must sign off each output (clarifications, plan, steps, each step's code)
before the next step may use it."""

import json
import unittest

from flow_repo import FEATURE, QUESTIONS, TASK, FlowRepoCase


class ReviewGateTests(FlowRepoCase):
    def started(self):
        self.git("switch", "-q", "-c", "feature/PAY-1-refund")
        self.start()
        folder = self.root / FEATURE
        (folder / "inputs/task.md").write_text(TASK)
        (folder / "questions.md").write_text(QUESTIONS)
        return folder

    def implement(self, step, path, text="// code\n"):
        """What /flow-implement leaves behind, after the developer commits it."""
        self.write(path, text)
        self.cli("done", step)
        self.commit(step)

    def reviews(self):
        return self.cli("status")["reviews"]

    # ------------------------------------------------------------- tests

    def test_plan_is_blocked_until_the_clarifications_are_approved(self):
        self.started()
        gate = self.cli("gate", "plan", ok=False)
        self.assertEqual(gate["error_kind"], "gate")
        self.assertIn("approve questions", gate["next_step"])
        self.assertEqual(self.cli("status")["review_pending"], ["questions"])
        self.assertIn("Cannot approve plan yet", self.approve("plan", ok=False)["error"])

        result = self.approve("questions")
        self.assertIn("questions.md", result["_prompt"])
        self.assertEqual(result["review"]["state"], "approved")
        self.assertTrue(self.cli("gate", "plan")["ok"])
        event = self.events()[-1]
        self.assertEqual((event["event"], event["artifact"], event["user"], event["note"]),
                         ("approve", "questions", "Dev One", ""))
        self.assertEqual(len(event["sha256"]), 64)
        self.assertEqual(self.approve("plan", ok=False)["next_step"], "Run /flow-plan.")

    def test_a_document_changed_after_approval_needs_approving_again(self):
        folder = self.approved_steps()
        self.assertEqual(self.cli("status")["review_pending"], [])
        (folder / "plan.md").write_bytes(b"# Plan   \r\n\r\n")
        self.assertEqual(self.reviews()["plan"]["state"], "approved", "line endings and trailing spaces count as unchanged")

        (folder / "plan.md").write_text("# Plan\n\nRefund through the new API.\n")
        self.assertEqual(self.reviews()["plan"]["state"], "stale")
        gate = self.cli("gate", "implement", ok=False)
        self.assertIn("plan.md changed after you approved it", gate["next_step"])
        self.assertIn("approve plan", self.cli("complete", ok=False)["next_step"])

        result = self.approve("plan", "--note", "trimmed scope")
        self.assertEqual((result["review"]["state"], result["review"]["note"]), ("approved", "trimmed scope"))
        self.assertEqual(self.events()[-1]["note"], "trimmed scope")
        self.assertTrue(self.cli("gate", "implement")["ok"])

        (folder / "questions.md").write_text(QUESTIONS + "\nQ1: refunds over 30 days? A: no.\n")
        self.assertEqual(self.cli("status")["review_pending"], ["questions"])
        self.assertIn("approve questions", self.cli("gate", "steps", ok=False)["next_step"])

    def test_ticking_a_step_keeps_the_step_list_approved(self):
        self.approved_steps("# Steps\n\n- [ ] S001 Add refund\n- [ ] S002 Show refund\n")
        self.cli("done", "S001")
        self.assertEqual(self.reviews()["steps"]["state"], "approved")

    def test_each_step_needs_its_committed_code_approved(self):
        folder = self.approved_steps("# Steps\n\n- [ ] S001 Add refund\n- [ ] S002 Show refund\n")
        merge_base = self.git("merge-base", "HEAD", "develop")
        self.write("App/Refund.swift", "struct Refund {}\n")
        self.cli("done", "S001")
        self.assertEqual(self.cli("status")["review_pending"], ["S001"])
        blocked = self.cli("gate", "implement", ok=False)
        self.assertIn("approve S001", blocked["next_step"])
        self.assertEqual(self.cli("done", "S002", ok=False)["error_kind"], "gate")
        self.assertIn("- [ ] S002", (folder / "steps.md").read_text())
        for step in ("dt", "review", "pr"):
            self.assertFalse(self.cli("gate", step, ok=False)["ok"], step)

        uncommitted = self.approve("S001", ok=False)
        self.assertIn("Commit the code first", uncommitted["error"])
        self.assertEqual(uncommitted["uncommitted"], ["App/Refund.swift"])

        self.commit("S001")
        result = self.approve("S001")
        self.assertIn("App/Refund.swift", result["_prompt"])
        review = result["review"]
        self.assertEqual((review["state"], review["matched_by"], review["files"]),
                         ("approved", "ancestor", ["App/Refund.swift"]))
        self.assertEqual((review["from"], review["to"]), (merge_base, self.git("rev-parse", "HEAD")))
        self.assertTrue(self.cli("gate", "implement")["ok"])

        # Uncommitted feature records (the new approve event) do not block the next step.
        self.implement("S002", "App/RefundView.swift")
        self.assertEqual(self.approve("S002")["review"]["files"], ["App/RefundView.swift"])
        self.assertEqual(self.events()[-1]["from"], merge_base)
        self.assertEqual(len(self.events()[-1]["commits"]), 1)

    def test_code_approval_survives_a_clean_rebase_but_not_a_squash(self):
        self.approved_steps("# Steps\n\n- [ ] S001 Add refund\n- [ ] S002 Show refund\n")
        self.implement("S001", "App/Refund.swift")
        self.approve("S001")
        self.implement("S002", "App/RefundView.swift")
        self.approve("S002")
        self.commit("records")

        self.git("switch", "-q", "develop")
        self.write("App/Other.swift", "// other\n")
        self.commit("other work")
        self.git("switch", "-q", "feature/PAY-1-refund")
        self.git("rebase", "-q", "develop")
        code = self.reviews()["code"]
        self.assertEqual({t: (r["state"], r["matched_by"]) for t, r in code.items()},
                         {"S001": ("approved", "patch-id"), "S002": ("approved", "patch-id")})
        self.assertTrue(self.cli("gate", "review")["ok"])

        self.git("reset", "-q", "--soft", "develop")
        self.git("commit", "-q", "-m", "PAY-1 squashed")
        self.assertEqual({t: r["state"] for t, r in self.reviews()["code"].items()},
                         {"S001": "stale", "S002": "stale"})
        self.assertIn("changed after you approved it (rebase or squash)",
                      self.cli("gate", "review", ok=False)["next_step"])

        self.assertEqual(self.approve("S001")["review"]["files"], ["App/Refund.swift", "App/RefundView.swift"])
        second = self.approve("S002")
        self.assertIn("No unapproved code commits", second["_prompt"])
        self.assertEqual(self.cli("status")["review_pending"], [])

    def test_review_fixes_and_any_later_code_need_a_sign_off(self):
        self.ready_feature()
        self.commit("records")
        self.assertTrue(self.cli("status")["ready_for_pr"])

        self.write("App/Refund.swift", "struct Refund { let id: Int }\n")
        self.commit("R-01 fix")
        self.assertIn("not Fixed in review.md", self.approve("R-01", ok=False)["error"])
        self.cli("fixed", "R-01", "--notes", "added id")
        status = self.cli("status")
        self.assertFalse(status["ready_for_pr"])
        self.assertEqual(status["review_pending"], ["R-01"])
        self.assertTrue(self.cli("gate", "implement")["ok"], "more fixes may come before the sign-off")
        self.assertIn("approve R-01", self.cli("gate", "review", ok=False)["next_step"])
        self.assertIn("approve R-01", self.cli("complete", ok=False)["next_step"])
        self.assertEqual(self.approve("R-01")["review"]["files"], ["App/Refund.swift"])
        self.assertEqual(self.events()[-1]["finding"], "R-01")
        self.assertTrue(self.cli("status")["ready_for_pr"])

        self.write("App/Extra.swift", "// extra\n")
        self.commit("unplanned change")
        status = self.cli("status")
        self.assertFalse(status["ready_for_pr"])
        self.assertEqual(len(status["reviews"]["unapproved_commits"]), 1)
        self.assertIn("approve S001", self.cli("gate", "pr", ok=False)["next_step"])
        again = self.approve("S001")
        self.assertIn("Adds to your earlier sign-off", again["_prompt"])
        self.assertEqual(again["review"]["files"], ["App/Extra.swift"])
        self.assertTrue(self.cli("status")["ready_for_pr"])

    def test_commits_merged_from_the_base_branch_are_not_signed_off(self):
        self.approved_steps("# Steps\n\n- [ ] S001 Add refund\n- [ ] S002 Show refund\n")
        self.implement("S001", "App/Refund.swift")
        self.approve("S001")
        self.commit("records")
        self.git("switch", "-q", "develop")
        self.write("App/Other.swift", "// other\n")
        self.commit("other dev work")
        self.git("switch", "-q", "feature/PAY-1-refund")
        self.git("merge", "-q", "--no-edit", "develop")
        self.assertEqual(self.reviews()["unapproved_commits"], [])
        self.implement("S002", "App/RefundView.swift")
        result = self.approve("S002")
        self.assertEqual(result["review"]["files"], ["App/RefundView.swift"])
        self.assertNotIn("other dev work", result["_prompt"])

    def test_a_revoked_step_shows_all_its_commits_again(self):
        self.approved_steps("# Steps\n\n- [ ] S001 Add refund\n- [ ] S002 Show refund\n")
        self.implement("S001", "App/Refund.swift")
        self.approve("S001")
        self.implement("S002", "App/RefundView.swift")
        self.approve("S002")
        self.commit("records")
        self.cli("revoke", "S001", "--reason", "rework")
        self.write("App/Refund.swift", "// reworked\n")
        self.commit("rework refund")
        result = self.approve("S001")
        self.assertIn(" S001\n", result["_prompt"])
        self.assertIn("rework refund", result["_prompt"])
        self.assertEqual(len(self.events()[-1]["commits"]), 2)
        self.assertEqual(self.cli("status")["review_pending"], [])

    def test_code_in_any_encoding_can_be_approved(self):
        self.approved_steps()
        self.write("App/Localizable.strings", "")
        (self.root / "App/Localizable.strings").write_bytes(b'"cafe" = "caf\xe9";\r\n')
        self.cli("done", "S001")
        self.commit("S001")
        self.assertEqual(self.approve("S001")["review"]["files"], ["App/Localizable.strings"])
        self.git("commit", "-q", "--amend", "-m", "S001 amended")
        review = self.reviews()["code"]["S001"]
        self.assertEqual((review["state"], review["matched_by"]), ("approved", "patch-id"))

    def test_chat_approval_covers_only_what_was_previewed(self):
        folder = self.started()
        preview = self.cli("approve", "questions", "--preview")
        self.assertTrue(preview["preview"])
        self.assertEqual([f["path"] for f in preview["files"]],
                         [f"{FEATURE}/questions.md", f"{FEATURE}/inputs/task.md"])
        self.assertIn("--from-chat --expect " + preview["expect"], preview["next_step"])
        self.assertNotIn("approve", [e["event"] for e in self.events()])
        self.assertEqual(self.cli("approve", "questions", "--from-chat", ok=False)["error_kind"], "no_expect")

        (folder / "questions.md").write_text(QUESTIONS + "\nQ1: partial refunds? A: no.\n")
        changed = self.cli("approve", "questions", "--from-chat", "--expect", preview["expect"], ok=False)
        self.assertEqual(changed["error_kind"], "changed")
        self.assertNotIn("approve", [e["event"] for e in self.events()])

        expect = self.cli("approve", "questions", "--preview")["expect"]
        result = self.cli("approve", "questions", "--from-chat", "--expect", expect, "--note", "answered in chat")
        self.assertEqual((result["via"], result["review"]["via"], result["review"]["note"]),
                         ("chat", "chat", "answered in chat"))
        self.assertEqual(self.events()[-1]["via"], "chat")
        self.assertTrue(self.cli("approve", "questions", "--preview")["unchanged"])

        self.assertIn("Cannot approve steps yet", self.cli("approve", "steps", "--preview", ok=False)["error"])
        (folder / "plan.md").write_text("# Plan\n")
        self.assertEqual(self.approve("plan")["review"]["via"], "terminal")

    def test_chat_approval_of_code_is_bound_to_the_previewed_commits(self):
        self.approved_steps()
        self.write("App/Refund.swift", "struct Refund {}\n")
        self.cli("done", "S001")
        self.assertIn("Commit the code first", self.cli("approve", "S001", "--preview", ok=False)["error"])
        self.commit("S001")
        preview = self.cli("approve", "S001", "--preview")
        self.assertEqual((preview["files"], [c["subject"] for c in preview["commits"]]), (["App/Refund.swift"], ["S001"]))

        self.write("App/RefundView.swift", "// view\n")
        self.commit("refund view")
        changed = self.cli("approve", "S001", "--from-chat", "--expect", preview["expect"], ok=False)
        self.assertEqual(changed["error_kind"], "changed")

        preview = self.cli("approve", "S001", "--preview")
        self.assertEqual(preview["files"], ["App/Refund.swift", "App/RefundView.swift"])
        result = self.cli("approve", "S001", "--from-chat", "--expect", preview["expect"])
        self.assertEqual((result["review"]["state"], result["via"]), ("approved", "chat"))
        self.assertEqual(self.cli("status")["review_pending"], [])

    def test_approve_needs_the_developer_at_a_terminal(self):
        self.started()
        refused = self.cli("approve", "questions", ok=False)
        self.assertEqual(refused["error_kind"], "not_interactive")
        self.assertIn("/flow-approve questions", refused["next_step"])
        self.assertEqual(self.approve("questions", answer="yes", ok=False)["error_kind"], "cancelled")
        self.assertNotIn("approve", [e["event"] for e in self.events()])
        self.assertIn("Approve questions, plan, steps", self.approve("design", ok=False)["error"])
        self.assertIn("Approve questions, plan, steps", self.cli("approve", "design", ok=False)["error"])

    def test_revoke_restores_the_gate_and_merged_events_replay_the_same(self):
        folder = self.ready_feature()
        self.assertTrue(self.cli("status")["ready_for_pr"])
        self.cli("revoke", "plan", "--reason", "AC-1 changed")
        self.assertEqual(self.events()[-1]["reason"], "AC-1 changed")
        status = self.cli("status")
        self.assertFalse(status["ready_for_pr"])
        self.assertEqual(status["review_pending"], ["plan"])
        self.assertIn("approve plan", self.cli("complete", ok=False)["next_step"])
        self.assertIn("not approved", self.cli("revoke", "plan", "--reason", "again", ok=False)["error"])

        events = folder / "events.jsonl"
        lines = events.read_text().splitlines()
        events.write_text("\n".join(lines + lines) + "\n")  # what a union merge of two copies can leave
        self.assertEqual(self.cli("status")["review_pending"], ["plan"])

        self.cli("revoke", "S001", "--reason", "rework")
        self.assertEqual(self.cli("status")["review_pending"], ["plan", "S001"])
        self.approve("plan")
        self.approve("S001")
        self.assertTrue(self.cli("status")["ready_for_pr"])
        self.assertTrue(self.cli("complete")["ok"])
        self.assertEqual(json.loads((folder / "feature.json").read_text())["status"], "completed")


if __name__ == "__main__":
    unittest.main()
