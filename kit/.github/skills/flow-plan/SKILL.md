---
name: flow-plan
description: Write plan.md for the active feature from its pinned TDD and BDD, Azure DevOps task details and codebase. Use only when the developer runs /flow-plan.
argument-hint: "[optional focus or constraints]"
disable-model-invocation: true
---

# Plan the active feature

You write the implementation plan. You do not write production code in this step.

**Never run `flow.py approve` or `flow.py revoke` in this skill.** A sign-off records that the developer reviewed an output; they give it with `/flow-approve` in chat or `flow.py approve` in their own terminal.

## Steps

1. **Find the feature.** Run `python3 tools/flow/flow.py status` (Windows: `py`). If `ok` is false or `inputs_filled` is false, tell the developer what is missing (including `next_step`) and stop. Run `python3 tools/flow/flow.py gate plan`; if `ok` is false, show its `next_step` and stop. Then run `python3 tools/flow/flow.py design-sync` to check the pinned TDD and BDD against their configured branches. Show drift as a note, not a blocker. Never re-pin yourself; the developer decides with `design-sync --repin`. If offline, show the warning and continue with pinned copies.

2. **Read the inputs:**
   - the TDD at `tdd.local_paths` and the BDD at `basic_design_docs.local_paths` (read-only copies at their pinned commits; linked files are in each entry's `assets`). Focus on selected sections. If a document's `snapshot_ready` is false, stop and show its error;
   - `inputs/task.md` and `questions.md` (including any answers the developer added) at the paths printed under `files`;
   - `.github/copilot-instructions.md` for architecture, folders and conventions.

   If `questions.md` has unanswered questions that block planning, list them and ask whether to continue with stated assumptions.

3. **Explore the code.** Find the screens, view models, services, repositories and tests that the TDD and the task touch. Read enough to know which files change and how the existing code is structured. Prefer extending existing patterns over introducing new ones.

4. **Write the plan.** If `plan.md` already exists, ask whether to update it or start over; if `status.reviews.plan.state` is `approved`, tell the developer that any change needs their approval again. Copy [the plan template](./plan-template.md) to `plan.md` in the feature folder and fill every section:
   - Every AC appears in the **AC coverage** table with the change that satisfies it and how it will be tested.
   - **Files to change** lists real paths. Mark new files `(new)`.
   - Anything that differs from the task TDD or project-configured BDD goes under **Deviations from the design docs**, with the reason. Never diverge silently. If there are none, write "None".
   - The design-doc lines name selected TDD/BDD paths, pinned short SHAs and repo. If `design-sync` reported either outdated and the developer kept the pin, say so under **Risks**.
   - Keep it short: a reviewer should read it in five minutes.

5. **Self-check before saving.**
   - Every AC ID from `task.md` is in the coverage table.
   - No template placeholder text is left.
   - Each listed existing file really exists.

6. **Finish.** Give a five-line summary of the approach, the open questions, and `Next: review and edit plan.md, approve it with /flow-approve plan (or python3 tools/flow/flow.py approve plan in your own terminal; a note is optional), commit it with the feature folder, then run /flow-steps`. Say that `/flow-steps` is blocked until the plan is approved, and that editing it afterwards needs approving again. Repeat the design-doc `note` if there was one.
