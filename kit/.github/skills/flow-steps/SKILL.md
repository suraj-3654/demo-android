---
name: flow-steps
description: Split the active feature's plan.md into small, ordered implementation steps in steps.md. Use only when the developer runs /flow-steps.
disable-model-invocation: true
---

# Split the plan into steps

Turn the existing plan and Azure DevOps task into an executable sequence of implementation steps (`S001`, `S002`, ...). "Task" always means the Azure DevOps Task the developer was assigned; the steps are how it is built. Do not write
production code or create new specification artifacts in this step.

**Never run `flow.py approve` or `flow.py revoke` in this skill.** A sign-off records that the developer reviewed an output; they give it with `/flow-approve` in chat or `flow.py approve` in their own terminal.

## Steps

1. **Find the feature.** Run `python3 tools/flow/flow.py status` (Windows: `py`) and read its JSON. If `ok` is false, show the error and next step and stop. If `has_plan` is false, tell the developer to run /flow-plan and stop. Run `python3 tools/flow/flow.py gate steps`; if `ok` is false, show its `next_step` and stop: the developer must approve `plan.md` (and the clarifications) first. Use the returned feature and file paths. Then run `python3 tools/flow/flow.py design-sync` to check the design doc: it fetches the design-docs repo's `main` and compares it with the commit pinned at /flow-start. If it prints a `note`, show it to the developer **as a note, not a blocker**: the pinned TDD changed on `main` (or could not be checked). Never re-pin yourself; the developer decides, with `python3 tools/flow/flow.py design-sync --repin`. If it is `offline` or fails, show the warning or `next_step` and continue with the pinned copy; for sign-in, the developer runs `design-sync --interactive` in their own terminal. If the pinned TDD is outdated, mention that the plan was written against the pinned commit.

2. **Read the context.** Read `plan.md` and `inputs/task.md` at the printed paths, including the plan's AC coverage, approach, files and test approach. If they conflict or lack information needed to create actionable steps, explain the gap and ask the developer before proceeding; do not invent requirements or file paths.

3. **Reconcile existing work.** If `steps.md` exists, read it and ask before changing it; if it is approved (`status.reviews.steps.state`), say that a change needs the developer's approval again (ticking steps does not). If the developer declines, leave it unchanged and stop. Preserve every completed step, including its ID, checked status and description. Reconcile unfinished steps with the current plan and completed work; do not duplicate work or reuse a completed ID. If a changed plan conflicts with completed work, or preserving progress would make the new sequence misleading, explain the conflict and ask the developer how to proceed before writing.

4. **Design the sequence.**
   - Prefer cohesive, independently verifiable outcomes of the Azure DevOps task over splitting everything by technical layer. Where an outcome needs shared prerequisites, create only the prerequisite steps actually needed. Order by real dependencies, not by a fixed phase or layer structure.
   - Aim for steps a developer can complete in one chat session and review as one commit. Three to eight steps and roughly 200 changed lines per step are guidance, not limits. Use fewer or more when appropriate; explain a substantial deviation in the summary.
   - Make each step specific enough to implement from its description and the existing plan: state the outcome, affected repo-relative production and test paths, prerequisites, and the behavior and named tests or checks that establish completion. Include relevant edge and failure cases. Keep tests with the implementation they verify; do not create a separate step to write all tests.
   - Associate steps with the ACs they contribute to. Say which behavior each step covers and whether that is the whole AC or only a part. Shared prerequisites may use `AC: none` when they do not themselves implement an AC; explain their purpose in the title or done-when line.
   - List actual prerequisite step IDs, or `none`. Put prerequisites first. Dependencies are planning guidance: `flow.py` selects the first unchecked step in file order and does not enforce them or schedule parallel work.

5. **Draft `steps.md`** using [the steps template](./steps-template.md). New IDs use `S001`, `S002`, ... in execution order; when updating, keep completed IDs and give new steps unique IDs without reusing them. Keep each step's checkbox and ID on one line in the template's format so `flow.py` recognizes it. Do not mark new or unfinished work complete.

6. **Self-check before saving.**
   - Every AC's behavior in `task.md` is accounted for by one or more steps and corresponding tests or checks. A step merely mentioning an AC is not sufficient. Make clear where the complete AC can be verified.
   - Every file in the plan's **Files to change** appears in a step, or explain a discrepancy and resolve it with the developer.
   - Every new or revised step has a concrete outcome, paths, AC association or justified `none`, prerequisites, and a testable done-when condition. IDs are unique; dependencies exist, precede their dependents and have no cycles. Leave completed steps in their original format; if their coverage or dependencies cannot be established, ask the developer rather than rewriting their history.
   - Completed steps are unchanged, unfinished work is not duplicated, and no template placeholders remain.

7. **Save and finish.** Save the checked draft, then run `flow.py status` again. Show a short ordered summary with AC coverage, prerequisites and verification; call out shared prerequisites, unresolved limitations and significant sizing deviations. Tell the developer that `/flow-implement` is blocked until they review `steps.md` and sign off with `/flow-approve steps` (or `python3 tools/flow/flow.py approve steps` in their own terminal; a note is optional). Suggest the `next_step` from the refreshed status rather than always suggesting S001, and remind the developer to commit `steps.md` with the feature folder.
