---
name: flow-implement
description: Implement one step from steps.md, or fix one finding from review.md, for the active feature, with unit tests, then build and test. Use only when the developer runs /flow-implement.
argument-hint: "[S001 | R-03] (default: next open step)"
disable-model-invocation: true
---

# Implement one step or fix one review finding

**Never run `flow.py approve` or `flow.py revoke` in this skill.** A sign-off records that the developer reviewed an output; they give it with `/flow-approve` in chat or `flow.py approve` in their own terminal.

## Steps

1. **Find the feature.** Run `python3 tools/flow/flow.py status` (Windows: `py`). If `has_steps` is false, tell the developer to run /flow-steps and stop. Run `python3 tools/flow/flow.py gate implement`; if `ok` is false, show its `next_step` and stop. It is false until the developer has approved the clarifications, `plan.md` and `steps.md`, and the committed code of every step already done (`review_pending` lists what is waiting). This applies to `R-…` findings too. Then run `python3 tools/flow/flow.py design-sync` to check the design doc: it fetches the design-docs repo's `main` and compares it with the commit pinned at /flow-start. If it prints a `note`, show it to the developer **as a note, not a blocker**: the pinned TDD changed on `main` (or could not be checked). Never re-pin yourself; the developer decides, with `python3 tools/flow/flow.py design-sync --repin`. If it is `offline` or fails, show the warning or `next_step` and continue with the pinned copy; for sign-in, the developer runs `design-sync --interactive` in their own terminal.

2. **Pick the work item.**
   - `S…` given: that step from `steps.md`. If it is already ticked, say so and stop.
   - `R-…` given: that finding from `review.md` (row in the Findings table). If its status is not Open, say so and stop.
   - Nothing given: the `next_step_id` from the `steps` object in status. If there is none, say all steps are done and suggest `/flow-dt`, `/flow-review` or `/flow-pr`, following status `next_step`.

3. **Read the context.** `plan.md`, `inputs/task.md`, the work item (the step or finding), `.github/copilot-instructions.md`, and the files the step lists (or the file and line the finding points to). Read what those files directly depend on. Do not read the whole codebase.

4. **Make the change.**
   - Do the smallest change that meets the step's **done when** line, or that resolves the finding.
   - Follow `plan.md` and the existing patterns in neighbouring files. If the code forces a different approach than the plan, **stop and explain** before changing direction.
   - Do not touch files unrelated to the work item. No new third-party dependencies without asking.

5. **Write or update unit tests.**
   - Name each test after the AC it proves, exactly as `copilot-instructions.md` describes (for example `test_AC1_rejectsNegativeAmount` on iOS, `ac1_rejectsNegativeAmount` on Android).
   - Cover the behavior this step contributes to each associated AC, including relevant edge or failure cases. If the step completes an AC, cover its main path and at least one edge or failure case across its tests and those of prerequisite steps. For a shared prerequisite with no AC, test its stated behavior.
   - For a review finding, add a test that would have caught it when that is possible.

6. **Build and test.** Run the build and unit test commands from `copilot-instructions.md`, exactly as written there. Run the focused test class first, then the full unit test suite. If something fails, fix it and run again, at most three attempts. If still failing, stop and report the error and what you tried.

7. **Record progress.**
   - Step: `python3 tools/flow/flow.py done <step ID>`. It refuses with `error_kind` `gate` if a sign-off is missing; show its `next_step` and stop.
   - Finding: `python3 tools/flow/flow.py fixed <finding ID> --notes "<one line on the fix>"`

8. **Finish and stop.** Report: what changed (one line per file), the tests added, the test result, the design-doc `note` if there was one, and the next step from the command's output. List the feature-folder files the step updated (`steps.md` or `review.md`, and `events.jsonl`): the developer commits them with the code, so the record and the change land together. For a step, say that the next step, `/flow-dt`, `/flow-review` and `/flow-pr` are blocked until the developer has **reviewed the diff, committed it, and signed off with `/flow-approve <step ID>` (or `python3 tools/flow/flow.py approve <step ID>` in their own terminal)**. For a finding, say the same of `/flow-dt`, `/flow-review` and `/flow-pr` with `/flow-approve <finding ID>`: every code commit on the branch needs a sign-off. The sign-off covers exactly the committed code, so `approve` refuses while code changes are uncommitted. **Do not commit, push, approve or start the next step.**
