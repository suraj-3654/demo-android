# flow-kit

The version is in [VERSION](./VERSION); changes are in [CHANGELOG.md](./CHANGELOG.md). See [Versions and upgrades](#versions-and-upgrades).

An AI-assisted development workflow for our iOS and Android apps, run from GitHub Copilot Chat in VS Code, for repos hosted on Azure DevOps. One developer takes an assigned Azure DevOps Task, with its completion criteria and the relevant parent-story acceptance criteria pasted in, and its technical design document (TDD), kept in a separate design-docs repo, to implemented, unit-tested, DT-tested and self-reviewed code, then raises a PR that a reviewer reviews with AI assistance.

```
Developer: /flow-start ✓ → /flow-plan ✓ → /flow-steps ✓ → /flow-implement ✓ (per step) → /flow-dt → /flow-review → /flow-pr
           ✓ = you sign off the output (/flow-approve, or flow.py approve in a terminal) before the next step can run
Reviewer:  /flow-pr-review <PR number>
```

For a walkthrough to share with a teammate or use as input to a diagram generator, see [From task to reviewed PR](./WORKFLOW.md). To try it hands-on, including a local sandbox that needs no Azure DevOps or Copilot, see [Walkthrough: running flow-kit](./WALKTHROUGH.md).

Copilot reads skills and instructions from `.github/` in the repo. That folder name is a VS Code convention and works the same on Azure DevOps.

## Install (once per app repo)

Requirements: VS Code with GitHub Copilot Chat (agent mode), Python 3.8+, git, read access to the team's design-docs repo on Azure DevOps, and a working command-line build (`xcodebuild` for iOS, `./gradlew` for Android). Optional: the Azure CLI with the `azure-devops` extension (`az extension add --name azure-devops`), which lets `/flow-pr-review` fetch PR details and check out PR branches.

```bash
python3 install.py --platform ios     --design-repo https://dev.azure.com/contoso/Mobile/_git/design-docs --basic-design-doc mobile/basic-design.md ~/code/our-ios-app
python3 install.py --platform android --design-repo git@ssh.dev.azure.com:v3/contoso/Mobile/design-docs --basic-design-doc mobile/basic-design.md ~/code/our-android-app
```

`--design-repo` records the shared design-docs repo in `.flow-kit/config.json`; every installation connected to a design repo must also set its project BDD with `--basic-design-doc`. TDDs and BDDs use the same `--design-branch`; their search subpaths remain independently configurable with `--design-subpath` and `--basic-design-subpath`. See [Design docs](#design-docs).

Then:

1. Open `.github/copilot-instructions.md` in the app repo and replace every `<FILL>`: build and test commands, base branch, test framework, device matrix. Fill the `<FILL>` in `.github/instructions/swift.instructions.md` too. **The workflow is only as good as these files.**
2. Reload VS Code. In Copilot Chat, switch to agent mode and type `/`. The nine `flow-*` commands should appear. If they do not, update VS Code and check that your organisation's Copilot policy allows agent skills.
3. Commit `.github/`, `tools/flow/`, `.vscode/settings.json` and `.flow-kit/` (its `.gitignore`, `.gitattributes`, `README.md`, `config.json` and `kit.json`) on a branch. `kit.json` records the flow-kit version you installed. From then on, each feature's records in `.flow-kit/<ID>-<slug>/` are committed with the feature; see [Audit record](#audit-record).

## Run a feature (developer)

The Technical Design Document (TDD) and Basic Design Document (BDD) live in the design-docs repo. Both are required for every feature. `/flow-start` pins each document to its configured branch commit, so the developer, the AI and the reviewer read the same versions. Later steps check both pins for drift.

| Step | Command | What you get | Your job |
| --- | --- | --- | --- |
| 1 | `/flow-start 12345 refund-api mobile/payments/refunds.md` | `.flow-kit/12345-refund-api/` with the task TDD and project-configured BDD pins, `inputs/task.md`; ACs numbered; `questions.md` | Choose the task TDD (`design-list`) and applicable sections; the BDD is configured once for the project; paste the Azure DevOps task details; answer the questions; **approve**: `/flow-approve questions`; commit the folder |
| 2 | `/flow-plan` | `plan.md`: approach, files, AC coverage, deviations, risks | Review and edit the plan; **approve**: `/flow-approve plan` |
| 3 | `/flow-steps` | `steps.md`: small outcome-oriented steps with AC coverage, files, dependencies and verification | Check the coverage, order and size; **approve**: `/flow-approve steps` |
| 4 | `/flow-implement S001` | Code and unit tests for one step, built and tested; step ticked | Review the diff, commit it with the feature folder; **approve**: `/flow-approve S001`; repeat for the next step |
| 5 | `/flow-dt` | `dt-testcases.xlsx`: positive, negative, boundary and mobile cases per AC | Run them on simulator or device; enter results manually in Excel; run `flow.py dt-export` and commit the workbook and `dt-testcases.csv` |
| 6 | `/flow-review` | `review.md`: your self-review, with findings from six personas with severity, file:line and fix | Commit `review.md`; fix with `/flow-implement R-01`; re-run a persona with `/flow-review security` |
| 7 | `/flow-pr` | `pr-description.md`: ACs, selected TDD/BDD references and branch drift, deviations, AC coverage, DT results, self-review outcome; at most 3,500 characters. The record is marked complete | Commit the feature folder, push, create the PR in Azure DevOps, paste the description, link the Azure DevOps task |

The ID is the Azure DevOps Task number (`12345`) or a ticket key (`PAY-142`). One feature record is one Azure DevOps Task; "step" always means flow-kit's own breakdown in `steps.md`. Work on a branch named `feature/<ID>-<slug>`; the tools use it to find the feature folder.

Steps aim to fit one chat session and one reviewable commit. Three to eight steps and roughly 200 changed lines each are guidelines, not limits. Shared prerequisites are allowed; each step includes tests for its own work. Dependencies guide the order but are not enforced by `flow.py`, which selects the first unchecked step. When updating the step list, completed steps and their IDs are retained.

### Developer sign-offs

Each output in steps 1 to 4 needs your sign-off before the next step will run. `flow.py` enforces it: `gate`, `done`, `dt-generate` and `complete` refuse, and the skills stop, until you approve.

| Approve (chat, or `flow.py approve ...` in a terminal) | When | Unblocks |
| --- | --- | --- |
| `/flow-approve questions` | You have answered `questions.md` and checked the AC numbering in `inputs/task.md` | `/flow-plan` |
| `/flow-approve plan` | You have read and edited `plan.md` | `/flow-steps` |
| `/flow-approve steps` | You have checked `steps.md` | `/flow-implement` |
| `/flow-approve S001` | You have reviewed the step's diff **and committed it** | the next step, `/flow-dt`, `/flow-review`, `/flow-pr` |
| `/flow-approve R-01` | You have reviewed and committed the fix for a finding marked `Fixed` | `/flow-dt`, `/flow-review`, `/flow-pr` |

- **Chat or terminal, your choice.** Both call the same script and record the same sign-off, with `via: chat` or `via: terminal`:
  - **In Copilot Chat:** `/flow-approve plan [note]`. Copilot runs `flow.py approve plan --preview`, shows you exactly what you are approving (files, or commits and files for code), then runs `flow.py approve plan --from-chat --expect <token>`. VS Code asks you to allow that command. If the plan changed between the preview and your approval, it is refused (`changed`), so you approve only what you were shown.
  - **In your terminal:** `python3 tools/flow/flow.py approve plan [--note "..."]` shows what you are approving and asks you to type its name.
  - The note is optional. Only `/flow-approve` may run `approve` in chat; the other skills never do.
- **What chat approval relies on:** only you can start `/flow-approve` (Copilot cannot invoke it by itself), and VS Code's confirmation before the command runs. `install.py` adds a rule to `.vscode/settings.json` (`chat.tools.terminal.autoApprove`) that always asks before `flow.py approve` runs. If you let Copilot run every command without asking (an "allow all" permission level, or `chat.tools.global.autoApprove`), that confirmation is skipped and the chat route rests on the skill's instructions alone; use the terminal route if that matters to your team.
- **A change needs a new sign-off.** The approval stores a hash of the files. If `questions.md`, `inputs/task.md`, `plan.md` or `steps.md` changes afterwards, it shows as `stale` and the next step is blocked until you approve again. Line endings, trailing spaces and ticking steps with `done` do not count as changes.
- **Code is approved as commits.** Every code commit on the branch (outside `.flow-kit/`, `.github/` and `tools/flow/`) needs a sign-off before `/flow-dt`, `/flow-review` and `/flow-pr`. `approve S001` or `approve R-01` refuses while code is uncommitted, then records every code commit since the base branch that no other sign-off covers; commits merged in from the base branch are left out. Code committed after an approval (an unplanned change) is listed under `reviews.unapproved_commits`; approving the suggested step again adds it. A clean rebase keeps the approval (the commits are matched by `git patch-id`); squashing steps together, or a rebase that changes the code, makes it `stale`, so you review and approve again.
- **Withdraw** a sign-off with `flow.py revoke plan --reason "..."`.
- `status` shows each sign-off under `reviews` and what still waits under `review_pending`. Every approval is an `approve` event in `events.jsonl`, with your git user name and the time; `/flow-pr` lists them in the PR description and `/flow-pr-review` checks them.

This is a recorded self-review, not a second approver: it ensures you looked at each output before Copilot builds on it.

**Ready for PR** when every sign-off is current, every step is done, every DT case has passed, and `review.md` has no open Blocker or Major finding. Check with:

```bash
python3 tools/flow/flow.py status      # Windows: py tools/flow/flow.py status
```

The feature folder travels with the PR, but reviewers read the PR in Azure DevOps, so `/flow-pr` puts everything they need into a self-contained PR description. Azure DevOps limits descriptions to 4,000 characters; if the content cannot fit, `/flow-pr` also writes `pr-context.md` for you to post as the first PR comment.

## Review a PR (reviewer)

Run `/flow-pr-review 1234` with the PR number. It:

1. Fetches the PR's title, description and branches with `az repos pr show`, or asks you to paste them.
2. Offers to check out the PR branch; it never touches uncommitted work.
3. Checks the PR description against the code: every AC has a test, deviations from the TDD are listed, DT passed, `Won't fix` reasons hold up. When the PR contains the feature's `.flow-kit` record, also checks that the record matches the description, that the author signed off every output, and that no other feature's record changed.
4. Reviews the diff with the same personas as `/flow-review`, reading selected TDD/BDD files at the commits the author pinned (`design-fetch` / `basic-design-fetch`), and notes any drift from their configured branches.
5. Writes `.flow-kit/.local/pr-reviews/PR-1234/review.md`, which stays on your machine and is never committed, and prints each finding as a ready-to-paste PR comment, with a recommendation using Azure DevOps vote names (Approve, Approve with suggestions, Wait for author).

It never posts comments or votes; you decide what to post. Run it again after the author pushes fixes: earlier findings are marked `Resolved` or kept `Open`.

## Review personas

| Persona | Looks for |
| --- | --- |
| Architect | Matches plan.md and the TDD; layering; existing patterns; migrations |
| Security and privacy | Secrets, insecure storage, PII in logs, network and deep-link validation |
| Performance and reliability | Main-thread work, leaks, lifecycle, cancellation, crash paths |
| Test quality | Every AC tested; meaningful assertions; isolation; flakiness |
| Accessibility and UX | Labels, reading order, Dynamic Type / font scale, touch targets, strings (UI changes only) |
| iOS or Android expert | Swift concurrency and SwiftUI state, or coroutines, Compose and lifecycle |

Tune a persona by editing its file in `.github/skills/flow-review/personas/`; `/flow-review` and `/flow-pr-review` both use them. Keep edits in the flow-kit source copy and re-install, so both repos stay in sync.

## flow.py commands

All commands print JSON. Skills call them; you rarely need to.

| Command | Does |
| --- | --- |
| `init` | Create the `.flow-kit/` layout: committed `.gitignore`, `.gitattributes` and `README.md`, ignored `.local/`. `install.py` runs it |
| `design-config [--repo <URL>] [--subpath <folder>] [--branch <branch>] [--basic-design-doc <path>] [--basic-design-subpath <folder>] [--local]` | Show or set `.flow-kit/config.json`; `--branch` applies to TDDs and BDDs; `--basic-design-doc` is the project-wide BDD path; `--local` sets this machine's URL override for the same repo |
| `design-list [--match <text> ...] [--all]` | List or search TDDs on the configured TDD branch |
| `basic-design-list [--match <text> ...] [--all]` | List or search Basic Design Documents on their configured branch |
| `start <ID> <slug> [--tdd <path>] [--reopen] [--offline]` | Create the feature folder and task file; pin the task TDD and configured project BDD at their branch commits |
| `design-sync [--repin] [--interactive]` | Fetch configured branches, refresh pinned copies and report drift for TDDs and BDDs. `--repin` moves both available pins to their latest branch commits |
| `design-fetch [--sha <commit> --path <path> ...]` / `basic-design-fetch ...` | Reviewer: materialize the pinned TDD or BDD at its recorded commit without changing the feature record |
| `status` | Active feature, pinned TDD and BDD (and drift from their configured branches as of the last fetch; no network), artifacts, sign-offs, progress, DT and review counts, and next step |
| `gate <plan\|steps\|implement\|dt\|review\|pr>` | Fail with `next_step` unless that step's prerequisites and sign-offs are met; skills run it first |
| `approve <questions\|plan\|steps\|S001\|R-01> [--note "..."] [--base develop]` | **You** sign off an output, in your own terminal (type the name to confirm); for a step or fixed finding, its committed code |
| `approve <name> --preview` / `approve <name> --from-chat --expect <token>` | What `/flow-approve` runs: show what would be approved and its token (records nothing), then record the sign-off from chat only if it still matches the preview |
| `revoke <questions\|plan\|steps\|S001\|R-01> --reason "..."` | Withdraw a sign-off |
| `done S001` | Tick a step (refused while an earlier sign-off is missing) |
| `dt-generate <cases.json>` | Generate the workbook or append missing IDs; existing rows are never overwritten |
| `dt-read` | Read workbook rows as JSON, including manual edits saved in Excel |
| `dt-export` | Rewrite `dt-testcases.csv` from the workbook after you enter results in Excel |
| `fixed R-03 [--wontfix] --notes "..."` | Close a review finding |
| `complete [--pr <n>]` | When every PR gate, including the sign-offs, has passed: refresh the DT CSV and mark the record `completed` with the current commit, the pinned TDD commit and its drift |
| `list` | Every feature record in `.flow-kit/` with its status, dates, branch and PR |
| `version` (or `--version`) | This flow-kit version, the version recorded in `.flow-kit/kit.json`, and installed kit files that were changed or removed since |
| `scope [--base develop]` | Changed code files and the diff command for the review; `.flow-kit` record changes listed separately |
| `pr-review <PR number>` | Create the reviewer's folder `.flow-kit/.local/pr-reviews/PR-<n>/`, report an existing review and the PR's feature record |

## Layout

```
.github/
  copilot-instructions.md          # platform rules, commands, device matrix, workflow rules
  instructions/swift.instructions.md | kotlin.instructions.md
  skills/
    flow-start/   flow-plan/ (+ plan-template.md)   flow-steps/ (+ steps-template.md)   flow-approve/
    flow-implement/   flow-dt/ (+ Developer_Test_Case_Template.xlsx)
    flow-review/ (+ review-template.md, personas/*.md)
    flow-pr/ (+ pr-template.md)   flow-pr-review/ (+ pr-review-template.md)
tools/flow/flow.py  tools/flow/design_docs.py  tools/flow/dt_workbook.py  tools/flow/VERSION
.vscode/settings.json              # VS Code asks before /flow-approve records a sign-off
.flow-kit/                         # hidden; committed except .local/
  .gitignore  .gitattributes  README.md
  config.json                      # design-docs repo URL (and search folder)
  kit.json                         # installed flow-kit version, platform and a hash of each kit file
  PAY-142-refund-api/              # one feature's audit record, committed with its code
    feature.json  events.jsonl  inputs/task.md  questions.md
    plan.md  steps.md  dt-testcases.xlsx  dt-testcases.csv  review.md  pr-description.md  [pr-context.md]
  .local/                          # ignored by git: per-developer state
    active                         # last /flow-start on this machine
    tmp/                           # scratch files, e.g. /flow-dt case input
    pr-reviews/PR-1234/review.md   # reviewer's working file
    config.json                    # optional: your own URL for the design-docs repo (e.g. SSH) or a local clone
    design-docs/                   # branch-keyed caches and read-only snapshots of pinned TDD/BDD files
```

## Versions and upgrades

flow-kit uses [Semantic Versioning](https://semver.org/). [VERSION](./VERSION) in this repo is the only place the version is set; [CHANGELOG.md](./CHANGELOG.md) says what changed.

| Part | Changes when | Example |
| --- | --- | --- |
| MAJOR | An app repo or its records need manual changes to keep working: a command, argument or JSON field removed or renamed, a record format changed incompatibly | `feature.json` layout changes |
| MINOR | Something is added and existing repos keep working: a new skill, command, gate or field | `/flow-approve` |
| PATCH | Fixes and wording, with no change to commands, records or gates | a skill instruction clarified |

While the version is `0.x`, a MINOR release may also contain breaking changes; the changelog says so.

**Which version does an app repo have?** `python3 tools/flow/flow.py version` shows the tools' version (`tools/flow/VERSION`) and what `install.py` recorded in `.flow-kit/kit.json`: the version, the platform and a hash of every kit file it installed (skills and `tools/flow/`; not `copilot-instructions.md` or the rules file, which you edit). Every `events.jsonl` line carries `kit`, and `feature.json` records `flow_kit.created_with` and `completed_with`, so each feature's record shows which version produced it. `status` reports under `kit`:

- a **partial upgrade**: `tools/flow/` and `kit.json` disagree on the version;
- **changed or missing kit files**: for example a persona edited in the app repo. Make lasting changes in the flow-kit source and re-install, or they are lost on the next upgrade. A CRLF checkout does not count as a change.

**Upgrade an app repo:**

1. Update your flow-kit checkout (`git pull`, or check out a release tag such as `v0.2.0`) and read the changelog entries since the version in `.flow-kit/kit.json`.
2. On a branch of the app repo, run the same command as for the install: `python3 install.py --platform ios ~/code/our-ios-app` (the design-docs settings are kept). It prints `upgrade from 0.1.0`, `reinstall` or `new install`, replaces the flow-* skills and `tools/flow/`, removes kit files the old version installed that the new one no longer has (a file you changed is kept and listed as `KEEP`), and rewrites `kit.json`.
3. Merge `.github/copilot-instructions.flow.md` into your instructions if the changelog mentions instruction changes, then delete it.
4. Run `python3 tools/flow/flow.py version`, check that `note` is empty, review the diff, and commit everything in one PR.

`install.py` refuses to install an older version over a newer one. Pass `--allow-downgrade` if you really mean to.

**Release flow-kit:**

1. Move the entries under `[Unreleased]` in [CHANGELOG.md](./CHANGELOG.md) to a new `## [X.Y.Z] - YYYY-MM-DD` section, choosing X.Y.Z with the table above.
2. Set [VERSION](./VERSION) to `X.Y.Z`.
3. Run the tests: `python3 -m unittest discover tests`. One test checks that the changelog has an entry for `VERSION`.
4. Commit (`Release X.Y.Z`), tag it `vX.Y.Z` (`git tag -a vX.Y.Z -m "flow-kit X.Y.Z"`) and push the tag. Teams upgrade from the tag.

## Audit record

Each feature's `.flow-kit/<ID>-<slug>/` folder is committed on the feature branch and merges with the code, so you can later see what was asked, planned, tested and reviewed, and when. Nothing deletes it.

- **What is committed:** each record notes the flow-kit version that wrote it (`kit` on every event; `flow_kit` in `feature.json`). The task details and ACs, questions, plan, steps, DT workbook and its CSV copy, self-review, PR description, `feature.json` and `events.jsonl`. Commit them with the code they describe: a step's tick lands in the same commit as its code.
- **What is not:** `.flow-kit/.local/` holds your active feature pointer, scratch files and reviewer working files. Excel lock files (`~$*`) and interrupted workbook writes (`*.tmp`) are ignored too. `.flow-kit/.gitignore` sets this.
- **`feature.json`** records the ID, slug, branch, TDD (`tdd`) and BDD (`basic_design_docs`) paths, sections, branch, pinned commit and time, `status` (`active` or `completed`) and each document's drift at completion.
- **`events.jsonl`** gets one line per `start`, `approve`, `revoke`, `done`, `fixed`, `dt-generate`, design sync/repin events and `complete`: UTC time, branch, `HEAD`, `git config user.name` and the details. Lines are only appended, and `.gitattributes` merges the file with `merge=union`, so the history survives both squash and merge commits.
- **DT workbook:** the `.xlsx` is the source of truth and is marked binary. `dt-testcases.csv` is a readable copy for diffs and Azure DevOps; `flow.py status` reports it as `stale` until you run `dt-export`.
- **Finishing:** `/flow-pr` runs `complete`, which marks the record `completed`. `/flow-start` refuses a completed record: use a new slug for follow-up work, or `--reopen` to continue it.
- **Several features:** each feature has its own folder, so branches do not conflict. Only the active feature's folder is read; the active feature comes from the branch name (or the branch recorded in `feature.json`), never from a committed pointer. A PR should change only its own feature's folder; `scope` lists any other `.flow-kit` change under `flow_kit_outside_feature`.

## Design docs

TDDs and Basic Design Documents (BDDs) live in one design-docs git repo on Azure DevOps, separate from the app repo. Both document types use the same configured branch (default `main`) and have independently configurable search subpaths (default the repo root). A draft document must reach that branch before a feature can pin it.

- **Configure** once per app repo during install: `install.py --design-repo <URL> --basic-design-doc <path>`, or later with `python3 tools/flow/flow.py design-config --repo <URL> --basic-design-doc <path>`. The BDD path is project-wide and is stored in `.flow-kit/config.json`; it is not selected per task. Use `--branch` to set the shared TDD/BDD branch, and `--subpath` / `--basic-design-subpath` for independent search folders, e.g. `design-config --branch architecture --basic-design-subpath basic`. The same repo URL is shared. HTTPS and SSH both work. Commit `.flow-kit/config.json`. To use SSH while the team config uses HTTPS (or the reverse), run `design-config --local --repo <your URL>`; it must name the same repo.
- **Local clone:** if you already have the design-docs repo cloned, point flow-kit at it on your machine only: `design-config --local --repo /path/to/design-docs`. One of the clone's git remotes must point at the team's design-docs repo. flow-kit reads each configured branch (for example `origin/main`) from that remote, never your local branches, so only commits that reached those remote branches can be pinned. The clone is as current as its last `git fetch`/`git pull`; flow-kit never writes to it and needs no network or sign-in for it. The shared `.flow-kit/config.json` always holds the Azure DevOps URL.
- **Sign-in:** flow-kit never stores credentials and refuses URLs that contain a password or token. git signs in with Git Credential Manager or your SSH key. Commands run by Copilot never prompt (they fail fast instead); sign in once from your own terminal with `python3 tools/flow/flow.py design-sync --interactive`.
- **Choosing documents:** choose the task's TDD with `design-list --match <ID or keyword>`. Choose and configure the project BDD once during installation (or with `design-config --basic-design-doc <path>`); `basic-design-list` can help find that path.
- **Pinning:** `/flow-start` accepts `--tdd <path>` for the task TDD (repeat for multiple files) and automatically pins the configured project BDD. Both are pinned to their configured branch commits in `feature.json`; each pin gets a read-only local copy and linked assets under `.flow-kit/.local/design-docs/` (ignored by git).
- **Drift:** `status` reports whether pinned TDD or BDD files changed on their configured branches as of the last fetch. `design-sync` fetches and checks both pins; `--repin` moves the available pins to their latest branch commits. Review changed documents and re-check the plan after re-pinning.
- **Offline:** if the design-docs repo cannot be reached, flow-kit uses each branch's last-fetched cache and says so. Re-pinning needs the network.

## Troubleshooting

- **Commands missing after `/`:** update VS Code, reload the window, check agent mode is on, and check the organisation's Copilot policy for agent skills.
- **"No active feature":** you are not on a `feature/<ID>-<slug>` branch and have not run `/flow-start`. Run it, or switch to the feature branch.
- **The agent cannot build or test:** run the commands in `copilot-instructions.md` yourself in the VS Code terminal and fix them there first.
- **`/flow-start` warns that git ignores `.flow-kit/`:** a rule in `.gitignore`, `.git/info/exclude` or your global excludes file matches the folder; the warning names it. Remove it so the records can be committed.
- **"The design-docs repo is not configured":** run `python3 tools/flow/flow.py design-config --repo <URL>` and commit `.flow-kit/config.json`.
- **"Could not sign in", "timed out" or "not found or no access" for the design-docs repo:** run `python3 tools/flow/flow.py design-sync --interactive` in a terminal (not in chat) to sign in through Git Credential Manager or SSH, check the URL with `design-config`, and check that you have read access to the repo.
- **"Not found on the configured branch":** the path is relative to the root of the design-docs repo, and the doc must be merged to the configured TDD or BDD branch. Search with `design-list` or `basic-design-list`.
- **"Design doc outdated":** a pinned TDD or BDD changed on its configured branch after `/flow-start`. Read the change; keep the pin or run `design-sync --repin`. If a doc was renamed, re-run `/flow-start` with its new path.
- **Corrupt design-docs cache:** delete `.flow-kit/.local/design-docs/` and run `design-sync`.
- **`/flow-pr-review` cannot fetch the PR:** run `az login`, then `az devops configure --defaults organization=https://dev.azure.com/<org> project=<project>`, or paste the PR details when asked.
- **"Not ready for …: a prerequisite or sign-off is missing":** review what `next_step` names and approve it with `/flow-approve <name>` (or `python3 tools/flow/flow.py approve <name>` in your terminal). `status` lists what is waiting under `review_pending`.
- **`approve` says it must be run in your own terminal:** it was run without a terminal and without `--from-chat`. Use `/flow-approve` in chat, or run it yourself in the VS Code terminal.
- **`/flow-approve` says the item `changed`:** it changed after the preview Copilot showed you. Look at the new preview and run `/flow-approve` again.
- **`approve S001` says "Commit the code first":** the sign-off covers committed code only. Commit, then approve.
- **"Code committed after your last sign-off is not approved":** a commit changed code after your last approval (a review fix or an unplanned change). Review it and run the `approve` that `next_step` names.
- **A sign-off shows `stale`:** the file changed after you approved it, or a step's commits were squashed or rewritten. Review again and re-run `approve`.
- **`status` or `version` shows a `kit` note:** `tools/flow/` and `.flow-kit/kit.json` disagree on the version, or kit files were changed or removed. Re-run `install.py` from the flow-kit version you want and commit the result.
- **`install.py` refuses with "newer than this checkout":** update your flow-kit checkout, or pass `--allow-downgrade` to install the older version deliberately.
- **`python3` not found on Windows:** use `py`.
