---
name: flow-pr
description: Write the Azure DevOps pull request description for the active feature, so the PR reviewer and their AI have the acceptance criteria, TDD reference, deviations, test evidence and self-review outcome in one self-contained place, and mark the feature's .flow-kit record complete. Use only when the developer runs /flow-pr.
disable-model-invocation: true
---

# Write the PR description

The feature's `.flow-kit/<ID>-<slug>/` folder is committed and travels with the PR as its audit record, but reviewers read the PR in Azure DevOps and the description becomes the merge message. The PR description is the place the reviewer, and the reviewer's `/flow-pr-review`, learn what the feature must do and what the developer already checked. Write it for them, self-contained.

You write `pr-description.md` in the feature folder and mark the record complete. You do not commit, push, create the PR, edit source code, or run `flow.py approve` or `revoke` (the developer signs off with `/flow-approve` or in their own terminal).

## Steps

1. **Check readiness.** Run `python3 tools/flow/flow.py status` (Windows: `py`).
   - If `ready_for_pr` is false, show `next_step` and ask whether to write a draft anyway. A draft starts with the line `> Draft: not ready for review. <reason>`. `ready_for_pr` includes the developer's sign-offs: if `review_pending` is not empty, name what still awaits their `/flow-approve`.
   - Run `python3 tools/flow/flow.py design-sync` to check the design doc: it fetches the design-docs repo's `main` and compares it with the commit pinned at /flow-start. If it prints a `note`, show it to the developer **as a note, not a blocker**: the pinned TDD changed on `main` (or could not be checked). Never re-pin yourself; the developer decides, with `python3 tools/flow/flow.py design-sync --repin`. If it is `offline` or fails, show the warning or `next_step` and continue with the pinned copy; for sign-in, the developer runs `design-sync --interactive` in their own terminal. If the pinned TDD is outdated, ask whether to keep the pin (record the difference in the description) or re-pin first (`design-sync --repin`, then re-check `plan.md` and the code against the new version).

2. **Check the branch.** Read **Base branch** in `.github/copilot-instructions.md`, then run `python3 tools/flow/flow.py scope --base <base>`.
   - If `working_tree_clean` is false, warn that uncommitted changes, including changes to the feature folder, will not be in the PR and ask the developer to commit them first. Never commit for them.
   - Keep the list of changed files for the **Reviewer focus** section.

3. **Read the sources** at the paths under `files`: `inputs/task.md`, `plan.md`, `steps.md`, `review.md`, and the pinned TDD at `tdd.local_paths` (sections under `tdd.sections`). Use the `status` DT summary for the DT results.

4. **Write `pr-description.md`** in the feature folder from [the PR template](./pr-template.md). If the file exists, replace it: it must describe the code as it is now.
   - **Self-contained.** Do not send the reviewer to `plan.md`, `steps.md`, `review.md` or other record files for information the description must carry. The TDD is the only document you point to for content: by its path in the design-docs repo, the pinned commit (`tdd.sha`) and its link from `tdd.links`; the template's **Record** field names the feature folder for audit.
   - **Acceptance criteria verbatim**, with their `AC-n` IDs, exactly as in `task.md`.
   - **Deviations from the TDD:** copy every row from plan.md, plus any deviation introduced during implementation. Write "None" only if there are none.
   - **Design doc status:** from `design-sync`: `up to date with main (checked <checked_at>)`, or `outdated: <files> changed on main since <short SHA> (main now <short SHA>)` with one line on whether the change affects this PR, or `not checked: <reason>`. Never omit it.
   - **AC coverage:** every AC, with the unit test names that prove it. Use real test names from the code.
   - **DT:** totals per AC and the devices used. List any case that is not `Pass`, with its reason.
   - **Self-review:** the personas run, the counts of findings fixed, and **every `Won't fix` finding with its reason**. A reviewer must not rediscover an issue you already decided on.
   - **Developer sign-offs:** from `status.reviews`: who approved the clarifications, plan and steps, when and how (`via`: chat or terminal), the steps and review fixes (`R-…`) whose code was approved, and any approval `note`. If `review_pending` is not empty, list what is not approved (draft only).
   - **Reviewer focus:** two to four places where a second pair of eyes matters most, with file paths.
   - If the ID is a numeric Azure Boards task, write it as `#<ID>` so Azure DevOps links it. Add the parent story as `#<ID>` only if `task.md` names it.
   - Never include secrets, tokens, customer data or internal credentials.

5. **Fit the Azure DevOps limit.** Azure DevOps rejects descriptions over 4,000 characters, and completing a PR with the description as the merge message caps it near 3,500. Run `status` again and read `pr_description`.
   - If `fits` is false, shorten in this order until it fits: Approach, the Change column of AC coverage, Reviewer focus, Summary. Never drop an AC, a deviation or a `Won't fix` finding.
   - If it still does not fit, move the full **Acceptance criteria** list and the **DT** table into `pr-context.md` in the feature folder. Replace them in the description with: `Full acceptance criteria and DT results: first PR comment (flow-kit context).` Then check the length again.

6. **Mark the record complete.** If `ready_for_pr` is true and this is not a draft, run `python3 tools/flow/flow.py complete` (add `--pr <number>` if the PR already exists). It refreshes the DT CSV copy, sets the record's status to `completed` with the current commit, the pinned design-docs commit and its drift, and appends to `events.jsonl`. If it fails, show its `next_step`. Never run it for a draft.

7. **Finish.** Tell the developer:
   - to commit the feature folder (`pr-description.md`, `feature.json`, `events.jsonl`, the DT CSV, and `pr-context.md` if written) so the record is in the PR;
   - the path of `pr-description.md` and its character count;
   - the suggested PR title `<ID>: <feature title>` and target branch (**Base branch**);
   - to push the branch, create the PR in Azure DevOps and paste the file's content into the description;
   - if `pr-context.md` exists, to post it as the **first comment** on the PR;
   - to link the work item to the PR.

   If the developer asks you to create the PR and the Azure CLI with the `azure-devops` extension is installed (`az extension show --name azure-devops`), you may, after they have pushed the branch, run:

   ```
   az repos pr create --source-branch <branch> --target-branch <base> --title "<ID>: <title>" --description "$(cat <path to pr-description.md>)" [--work-items <ID>]
   ```

   Use `--work-items` only when the ID is a numeric Azure Boards work item. Never push for the developer.
