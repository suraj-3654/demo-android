# Flow-kit: from task to reviewed pull request

Flow-kit helps a developer turn an assigned Azure DevOps Task and its acceptance criteria into code, tests and evidence that a reviewer can check. The developer runs seven step commands in VS Code's Copilot Chat, plus `/flow-approve` to sign off outputs. The reviewer runs `/flow-pr-review` against the Azure DevOps pull request (PR). The commands are not an automatic pipeline: people decide when to move on, and the developer must sign off the clarifications, plan, steps and each step's code before the next command will run. Throughout, "task" means the Azure DevOps Task; "step" is flow-kit's own implementation breakdown.

**Follow one criterion through the workflow:** `AC-1` starts as the stakeholder's exact words. The plan explains how to meet it; a step implements it; a named unit test checks it; a developer test checks what the user sees. The PR description brings that evidence together so the reviewer can compare the claim with the actual change.

## Before the first feature: set up the app repo once

From the flow-kit checkout, run `python3 install.py --platform ios --design-repo <design-docs repo URL> --basic-design-doc <project BDD path> /path/to/app` (use `android` for an Android repo; on Windows use `py` for Python commands). You need Python 3.8+, git, read access to the team's design-docs repo on Azure DevOps, VS Code with Copilot Chat in agent mode, and an app that builds and runs unit tests from the command line.

In the app repo, fill in the platform instructions under `.github/`, especially the build and test commands, base branch and device matrix. Commit the shared instructions, skills, `tools/flow/`, `.vscode/settings.json` and the new `.flow-kit/` folder (its `.gitignore`, `.gitattributes`, `README.md`, `config.json`, which names the design-docs repo, and `kit.json`, which records the installed flow-kit version). To upgrade later, run the same `install.py` command from a newer flow-kit checkout on a branch and commit the result; see the README's *Versions and upgrades*. If the design-docs repo needs sign-in, run `python3 tools/flow/flow.py design-sync --interactive` once in a terminal; flow-kit never stores credentials. From then on each feature's records are committed in `.flow-kit/<ID>-<slug>/`; only `.flow-kit/.local/`, each person's own state, stays out of git. Reload VS Code and type `/` in agent chat to confirm the nine commands appear. The Azure CLI with the `azure-devops` extension is optional; a reviewer can paste PR details instead.

## Developer: run one feature

Run the slash commands in Copilot Chat **in the app repo**. The example uses ticket `PAY-142` and design documents in the team's separate design-docs repo. Every feature requires a technical design document (TDD) and a Basic Design Document (BDD). The BDD path is configured once per app project during installation and applies to all tasks; TDD and BDD use the same configured branch (default `main`) and have independent search subpaths.

| Step | What you do | What Copilot produces and what to check |
| --- | --- | --- |
| 1. Start | Run `/flow-start 12345 refund-api mobile/payments/refunds.md` (the Azure DevOps Task ID); choose the task TDD from `design-list`. The project BDD is already configured at installation. Work on `feature/12345-refund-api`. Paste the task details and identify applicable sections. | Copilot pins the task TDD and project BDD to their configured branch commits, recording references rather than tracked copies. The feature folder saves task details, numbered criteria and `questions.md`. Answer blocking questions, then **sign off** with `/flow-approve questions`; `/flow-plan` waits for approval. |
| 2. Plan | Run `/flow-plan`. Read and edit the plan before generating steps. Later steps check whether selected TDD/BDD pins have changed on their configured branches; decide whether to keep them or re-pin (`flow.py design-sync --repin`). | `plan.md` maps each AC to a change and a test, names the files to change and explains deviations from selected design docs. Check behavior against the task and docs, then **sign off**: `/flow-approve plan`. |
| 3. Split the work | Run `/flow-steps`. Check the order and coverage. | `steps.md` lists reviewable units (`S001`, `S002`, ...), each with prerequisites, affected files and a testable completion condition. Prerequisites guide the developer; they are not enforced by the tool. **Sign off** with `/flow-approve steps`; `/flow-implement` will not run until you do. |
| 4. Implement one step | Run `/flow-implement S001`, or omit the ID for the first unchecked step. | Copilot changes the code and its unit tests, builds, runs tests and marks the step done on success. If checks still fail after three attempts, it stops and reports the failure. **Review the diff and commit it yourself**, with the feature folder's updated `steps.md` and `events.jsonl`, then **sign off** with `/flow-approve S001`. The next step, `/flow-dt`, `/flow-review` and `/flow-pr` will not run until you do. Repeat for the next unchecked step. |
| 5. Test on a device | Run `/flow-dt`. Open the generated `dt-testcases.xlsx`, execute the cases on the configured devices, and select the result in Excel. Add actual behavior, device details and defect IDs as applicable. | New cases start as `Not Run`. Save and close the workbook before regenerating; existing IDs and manual edits are retained. After recording results, run `python3 tools/flow/flow.py dt-export` to refresh the readable `dt-testcases.csv` copy and commit both files. Fix failures, clear blockers and rerun outstanding cases. |
| 6. Self-review | Run `/flow-review` against the feature branch's changes. | Copilot writes `review.md` in the feature folder, not source edits; commit it after each round. Resolve findings using the loop below. A clean self-review is one part of PR readiness, not the entire gate. |
| 7. Prepare the PR | Run `/flow-pr`. Commit any outstanding changes before raising the PR. | Copilot writes `pr-description.md`, including selected TDD/BDD paths, pinned commits, links and drift status, then marks the feature record complete. **Commit the feature folder, push the branch, create the Azure DevOps PR against the configured base, paste the description and link the work item.** If `pr-context.md` was generated for overflow, paste it as the first PR comment. |

### How sign-off works

`flow.py` enforces each sign-off: the skills run `flow.py gate <step>` first and stop if it fails, and `done`, `dt-generate` and `complete` refuse on their own. Sign off in either of two ways; both run the same script and record the same sign-off:

- **In chat:** `/flow-approve <questions|plan|steps|S001|R-01> [note]`. Copilot previews what you are approving, then records it only if it still matches that preview; VS Code asks you to allow the command (`install.py` adds that rule). Only you can start `/flow-approve`, and no other skill runs `approve`.
- **In your terminal:** `python3 tools/flow/flow.py approve <name> [--note "..."]`, which asks you to type the name.

The note is optional. Each sign-off records whether it came from chat or the terminal.

- `questions`, `plan` and `steps` are approved by content: if the file changes afterwards (a re-run of `/flow-plan`, your own edit), the sign-off becomes `stale` and the next step is blocked until you approve again. Ticking steps does not count as a change.
- Code is approved by its commits: `approve S001` refuses while code is uncommitted, then records every code commit on the branch that no other sign-off covers (commits merged in from the base branch are left out). Review fixes are approved the same way with `approve R-01`, and `/flow-dt`, `/flow-review` and `/flow-pr` will not run while any code commit lacks a sign-off. A clean rebase keeps the sign-off (matched by `git patch-id`); squashing steps together or a rebase that changes the code makes it `stale`.
- `flow.py revoke <name> --reason "..."` withdraws a sign-off. `flow.py status` lists what is waiting under `review_pending`.

Each sign-off is an `approve` event in `events.jsonl` with your git user name and the time, so it travels with the PR. It is a recorded self-review, not a second approver.

### How to act on the self-review

The [self-review template](./kit/.github/skills/flow-review/review-template.md) records the base, reviewed date, personas, verdict, findings, per-persona observations and what was not reviewed. The default review checks architecture, security, performance and test quality; it adds accessibility for UI changes and the expert for the configured platform.

Each finding has an ID such as `R-01`, a severity, a `file:line`, the problem, a suggested fix and a status. An **Open Blocker or Major** gives the verdict **Changes needed**. Use `/flow-implement R-01` to fix and test that finding, inspect and commit the change, sign off with `/flow-approve R-01`, then rerun `/flow-review` or the relevant persona (for example `/flow-review security`). If deliberately declining a finding, record the reason with `python3 tools/flow/flow.py fixed R-01 --wontfix --notes "reason"` rather than editing its status by hand. That reason travels to the reviewer.

**Ready to raise the PR?** Run `python3 tools/flow/flow.py status` in the terminal. Follow `next_step` if anything is missing. Every sign-off must be current, all steps must be done, all developer test (DT) cases must pass, and the self-review must have no Open Blocker or Major. Open Minor or Nit findings alone do not block readiness. If you request a description early, `/flow-pr` can write a **draft**; a draft does not satisfy the gate.

## The handoff: what the reviewer actually receives

| Stays on each person's machine | Crosses to the reviewer |
| --- | --- |
| `.flow-kit/.local/`: the active feature pointer, scratch files and the reviewer's working review. Git ignores it. | **Through Git:** the code and unit tests, selected TDD/BDD documents at their pinned commits in the design-docs repo, and the feature's record `.flow-kit/<ID>-<slug>/`: task details, questions, plan, steps, DT workbook and its CSV copy, self-review, PR description and event log, including the developer's sign-offs. It stays in the repo after the merge as the audit trail. **Through Azure DevOps:** the PR description with verbatim ACs, approach, selected design-doc references and deviations, named tests per AC, DT results and devices, self-review outcome (including every `Won't fix` reason), developer sign-offs, and suggested review focus. The first PR comment carries extra context if needed. |

## Reviewer: verify the evidence and decide

1. **Get the change.** In your own clean app checkout, run `/flow-pr-review 1234`, substituting the PR number. If CLI lookup is unavailable, paste the PR title, description and source/target branches. Supply the first context comment if referenced. The skill asks before switching branches; it stops rather than disturbing uncommitted work.
2. **Check claims against code.** Copilot compares the PR branch with its target, reads selected TDD/BDD documents at the pinned commits and checks drift from their configured branches. It verifies that named tests assert each AC, deviations are disclosed, DT results are explained and `Won't fix` reasons hold up. When the PR contains the feature record, it checks that the record matches the description, that the author signed off every output, and that no other feature's record changed. If context is missing, provide it if possible; otherwise the review identifies what it could not judge.
3. **Act on the recommendation.** Copilot saves `.flow-kit/.local/pr-reviews/PR-1234/review.md` **on your machine** (never committed) and prints comments you can paste. An Open Blocker or Major means **Wait for author**; only Open Minor or Nit findings means **Approve with suggestions**; no Open findings means **Approve**. You choose which comments to post and how to vote. Copilot neither votes nor merges.
4. **If changes are requested**, the author fixes, tests and pushes an update. Rerun `/flow-pr-review 1234` on the updated branch. The next round tracks which earlier findings are resolved and which remain open.

## Diagram brief: instructions for the diagram generator

Create one swimlane diagram titled **From task to reviewed PR**. Use three lanes: **Developer + Copilot**, **Shared repos / Azure DevOps** (the app repo and the design-docs repo), and **Reviewer + Copilot**. Put setup in a small “once per repo” inset. Label command boxes with the slash command; use separate human-action boxes for decisions, device testing, commits, publishing and voting. Use solid arrows for actions, dashed arrows for documents, and labelled diamonds for decisions. Do not rely on color alone.

| Draw this path | Label its branches or handoff |
| --- | --- |
| Task + required TDD and project-configured BDD on configured branches → `/flow-start` (pins the task TDD and project BDD commits) → clarify ACs → **approve questions** → `/flow-plan` → developer edits plan → **approve plan** → `/flow-steps` → **approve steps** | Attach numbered ACs to the start and the step checklist to the end. Draw each **approve** (`/flow-approve` or `flow.py approve`) as a human-action gate box with a lock icon; label the blocked path “not approved or changed since → blocked”. Draw dashed “design doc changed on its branch?” note arrows from the design-docs repo to later steps; drift informs, it does not block. |
| `/flow-implement` → build and unit tests → developer reviews diff and commits → **approve S00n** → “More steps?” | Failed checks → fix and retest or stop for developer help. More steps → implement next; none → `/flow-dt`. |
| `/flow-dt` → developer runs cases → record results → “All cases passed?” | No → fix or unblock, then rerun; yes → `/flow-review`. |
| `/flow-review` → “Open Blocker or Major?” | Yes → resolve finding, verify affected behavior, commit, **approve R-xx** and re-review; no → check overall PR readiness. Label that gate **all sign-offs current + steps done + DT passed + self-review clear**. |
| Ready → `/flow-pr` → developer pushes and publishes PR → `/flow-pr-review` | Draw the committed branch (code and the feature record folder), the TDD at its pinned commit from the design-docs repo, and the PR description (plus optional first comment) crossing lanes. Keep the reviewer's working review file in the reviewer's lane. |
| `/flow-pr-review` → recommendation → reviewer posts selected comments and votes | Label all three recommendations. Draw “changes requested” back to **author fixes, tests and pushes** and then to **re-review**. End at the human review decision, not an automatic merge. |
