---
name: flow-plan
description: Write plan.md for the active feature from the pinned TDD in the design-docs repo, the Azure DevOps task details and the codebase. Use only when the developer runs /flow-plan.
argument-hint: "[optional focus or constraints]"
disable-model-invocation: true
---

# Plan the active feature

You write the implementation plan. You do not write production code in this step.

**Never run `flow.py approve` or `flow.py revoke` in this skill.** A sign-off records that the developer reviewed an output; they give it with `/flow-approve` in chat or `flow.py approve` in their own terminal.

## Steps

1. **Find the feature.** Run `python3 tools/flow/flow.py status` (Windows: `py`). If `ok` is false or `inputs_filled` is false, tell the developer what is missing (the `next_step` says which: configure the design-docs repo, record the TDD, fix a wrong TDD path, or fill the task details) and stop. Run `python3 tools/flow/flow.py gate plan`; if `ok` is false, show its `next_step` and stop: the developer must answer and approve the clarifications first. Then run `python3 tools/flow/flow.py design-sync` to check the design doc: it fetches the design-docs repo's `main` and compares it with the commit pinned at /flow-start. If it prints a `note`, show it to the developer **as a note, not a blocker**: the pinned TDD changed on `main` (or could not be checked). Never re-pin yourself; the developer decides, with `python3 tools/flow/flow.py design-sync --repin`. If it is `offline` or fails, show the warning or `next_step` and continue with the pinned copy; for sign-in, the developer runs `design-sync --interactive` in their own terminal.

2. **Read the inputs:**
   - the TDD at the paths under `tdd.local_paths` (the read-only copy at the pinned commit `tdd.short_sha`; linked files under `tdd.assets`); if `tdd.sections` is set, those sections are the ones that apply, and the rest is background. If `tdd.snapshot_ready` is false, `design-sync` could not fetch it: stop and show its error;
   - `inputs/task.md` and `questions.md` (including any answers the developer added) at the paths printed under `files`;
   - `.github/copilot-instructions.md` for architecture, folders and conventions.

   If `questions.md` has unanswered questions that block planning, list them and ask whether to continue with stated assumptions.

3. **Explore the code.** Find the screens, view models, services, repositories and tests that the TDD and the task touch. Read enough to know which files change and how the existing code is structured. Prefer extending existing patterns over introducing new ones.

4. **Write the plan.** If `plan.md` already exists, ask whether to update it or start over; if `status.reviews.plan.state` is `approved`, tell the developer that any change needs their approval again. Copy [the plan template](./plan-template.md) to `plan.md` in the feature folder and fill every section:
   - Every AC appears in the **AC coverage** table with the change that satisfies it and how it will be tested.
   - **Files to change** lists real paths. Mark new files `(new)`.
   - Anything that differs from the TDD goes under **Deviations from the TDD**, with the reason. Never diverge silently. If there are none, write "None".
   - The TDD line names the path(s), `tdd.short_sha` and `tdd.repo_name`. If `design-sync` reported the TDD outdated and the developer kept the pin, say so under **Risks**.
   - Keep it short: a reviewer should read it in five minutes.

5. **Self-check before saving.**
   - Every AC ID from `task.md` is in the coverage table.
   - No template placeholder text is left.
   - Each listed existing file really exists.

6. **Finish.** Give a five-line summary of the approach, the open questions, and `Next: review and edit plan.md, approve it with /flow-approve plan (or python3 tools/flow/flow.py approve plan in your own terminal; a note is optional), commit it with the feature folder, then run /flow-steps`. Say that `/flow-steps` is blocked until the plan is approved, and that editing it afterwards needs approving again. Repeat the design-doc `note` if there was one.
