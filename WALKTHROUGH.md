# Walkthrough: running flow-kit

A hands-on guide in five parts. Parts A and B need nothing but Python and git, and take about ten minutes. Parts C to E are the real thing: an app repo, the team's design-docs repo on Azure DevOps, and Copilot Chat.

| Part | You will | Needs |
| --- | --- | --- |
| [A](#a-run-the-kits-tests) | Run the kit's own tests | Python 3.8+, git |
| [B](#b-try-it-in-a-local-sandbox) | Drive a whole feature through `flow.py` in a throwaway sandbox, including a design doc that changes on `main` | Python, git, Excel (or LibreOffice) |
| [C](#c-set-up-a-real-app-repo) | Install flow-kit into an app repo, connected to the design-docs repo | Read access to the design-docs repo on Azure DevOps, VS Code with Copilot Chat |
| [D](#d-run-a-feature-in-copilot-chat) | Run a feature with the slash commands | Part C done |
| [E](#e-review-a-pr) | Review the PR as a reviewer | A PR raised in Part D |

Commands are for macOS and Linux. On Windows use `py` instead of `python3`; the other differences are noted where they come up.
The examples use the default shared TDD/BDD branch (`main`). Configure the project BDD path during installation with `--basic-design-doc`; `/flow-start` pins that BDD automatically for every task.

## A. Run the kit's tests

From the flow-kit checkout:

```bash
python3 -m unittest discover -s tests -v
```

All tests should pass in a minute or two. They build temporary app repos, and local git repos that stand in for the design-docs repo, so no network or Azure access is needed. To leave no `__pycache__` folders behind, run them with `PYTHONDONTWRITEBYTECODE=1`.

## B. Try it in a local sandbox

This runs the workflow by hand, with no Copilot, so you can see what every slash command does underneath. Where Copilot would write a file, you write a stand-in.

### B1. Create a design-docs repo, your clone of it, and an app repo

The team config always names the design-docs repo by its Azure DevOps URL; on your machine, you can point flow-kit at a local clone instead. The sandbox does the same, with a local bare repo standing in for Azure DevOps:

```bash
KIT=~/Downloads/flow-kit                                     # your flow-kit checkout
AZURE=https://dev.azure.com/contoso/Mobile/_git/design-docs  # pretend Azure DevOps URL
mkdir -p /tmp/fk-demo && cd /tmp/fk-demo

# Stands in for the design-docs repo on Azure DevOps
git init -q --bare -b main azure-design-docs.git

# Your local clone of it; insteadOf sends git's traffic for $AZURE to the stand-in
git init -q -b main design-docs
git -C design-docs config url./tmp/fk-demo/azure-design-docs.git.insteadOf $AZURE
git -C design-docs remote add origin $AZURE
mkdir -p design-docs/mobile/payments
printf '# Refunds\n\nPAY-142: customers can refund an order within 30 days.\n\n## API\n\nPOST /refunds\n' \
  > design-docs/mobile/payments/refunds.md
printf '# Mobile app basic design\n\nShared architecture and platform conventions.\n' \
  > design-docs/mobile/basic-design.md
git -C design-docs add -A && git -C design-docs commit -qm "Add refunds TDD"
git -C design-docs push -q -u origin main

# The app repo
git init -q -b develop my-app && cd my-app
echo "# My app" > README.md && git add -A && git commit -qm "Initial commit"
```

### B2. Install flow-kit and use your local clone

```bash
python3 $KIT/install.py --platform ios --design-repo $AZURE --basic-design-doc mobile/basic-design.md .

flow() { python3 tools/flow/flow.py "$@"; }         # saves typing for the rest of Part B
flow design-config --local --repo /tmp/fk-demo/design-docs
git add -A && git commit -qm "Install flow-kit"
```

There is no `--check-design` here, because the Azure URL is made up. `design-config` shows how docs are read:

- `fetch_url` is your clone, and `fetch_ref` is `refs/remotes/origin/main`.
- flow-kit reads the clone's copy of Azure DevOps `main`, never your local branches.
- One of the clone's remotes must point at the team's repo; any other folder is refused.

Look at what was installed:

- `.github/`: the skills and the platform instructions.
- `tools/flow/`: `flow.py` and its helpers.
- `.flow-kit/`:
  - `config.json` names the design-docs repo by its Azure DevOps URL. It is committed and shared.
  - `kit.json` records the flow-kit version that was installed, the platform and a hash of each kit file. Check it with `flow version`: `note` is empty when the install is complete and unchanged.
  - `.gitignore` keeps `.local/` out of git, including `.local/config.json`, which holds your clone's path.
  - `.gitattributes` sets how the record files merge and diff.

### B3. Start a feature (what `/flow-start` does)

```bash
git switch -c feature/PAY-142-refund-api
flow design-list --match PAY-142          # search the design-docs repo's main
flow start PAY-142 refund-api --tdd mobile/payments/refunds.md --tdd-sections "API"
flow status
```

- `design-list` finds `mobile/payments/refunds.md`. With real TDDs, *you* choose which match applies; Copilot never picks for you. The project BDD configured at install is pinned automatically.
- `start` creates `.flow-kit/PAY-142-refund-api/` and pins the design-docs commit:
  - `feature.json` holds the repo, task TDD and project BDD paths, sections and pinned SHA.
  - `events.jsonl` is the audit log.
  - `inputs/task.md` is where the pasted Azure DevOps task details go (description, completion criteria, relevant parent-story ACs).
- `status` prints JSON. Its `next_step` field tells you what to do next, and `record.uncommitted` lists record files not yet committed.
- A read-only copy of the TDD is under `.flow-kit/.local/design-docs/` (see `tdd.local_paths` in the `status` output). Git ignores it.

### B4. Plan, steps, implement (`/flow-plan`, `/flow-steps`, `/flow-implement`)

Copilot writes these files. Here, write stand-ins. After each one, you review it and sign off; until you do, the next step is blocked. In the terminal, `approve` shows what you are approving and asks you to type its name. In Copilot Chat, `/flow-approve` runs the same script in two steps, shown here for `steps`:

```bash
R=.flow-kit/PAY-142-refund-api
printf '# Task\n\n- AC-1 A customer can refund an order within 30 days.\n' > $R/inputs/task.md
printf '# Questions\n\nNo open questions.\n' > $R/questions.md
flow gate plan        # ok: false; next_step: review ... then run ... approve questions
flow approve questions          # type: questions

printf '# Plan\n' > $R/plan.md
flow approve plan --note "checked against AC-1"     # type: plan (the note is optional)
printf '# Steps\n\n- [ ] S001 Add refund endpoint call\n' > $R/steps.md
# The chat route: what /flow-approve steps runs. First a preview (records nothing) ...
flow approve steps --preview
# ... then the approval, only if steps.md still matches the preview's expect token
flow approve steps --from-chat --expect "$(flow approve steps --preview | python3 -c 'import json,sys; print(json.load(sys.stdin)["expect"])')"
git add -A && git commit -qm "PAY-142: task details, plan and steps"

mkdir -p App && printf 'struct Refund {}\n' > App/Refund.swift
flow done S001        # /flow-implement runs this once the build and tests pass
flow gate implement   # ok: false: S001's code is not approved yet
git add -A && git commit -qm "PAY-142: S001 refund endpoint call"
flow approve S001               # lists the commit and App/Refund.swift; type: S001
flow status           # reviews: every sign-off approved; review_pending: []
```

Try editing `plan.md` now: `status` shows `reviews.plan.state` as `stale` and `flow gate implement` fails until you run `flow approve plan` again. Undo the edit (or approve it) before you continue.

The feature folder is committed with the feature's code. That is the audit record.

### B5. The design doc changes on `main`

Somebody updates the TDD after you pinned it. Until the change is pushed to `main`, flow-kit doesn't see it:

```bash
(cd ../design-docs && printf '\n## Limits\n\nMax 3 refunds per order.\n' >> mobile/payments/refunds.md \
  && git commit -qam "Add refund limits")
flow design-sync      # no note: the commit is only in the clone, not on main

git -C ../design-docs push -q   # now it is on main (with a real clone: git pull)
flow design-sync      # every skill from /flow-plan on runs this
flow status           # tdd.outdated is now true (no network needed)
```

`design-sync` prints a `note`: *Design doc outdated: mobile/payments/refunds.md modified on main since the pinned commit …*. It never blocks. You either:

- **keep the pin.** `/flow-pr` records the difference in the PR description; or
- **move it** with `flow design-sync --repin`, then re-check `plan.md`.

Keep the pin for now; Part B9 shows the repin.

### B6. Developer tests (`/flow-dt`)

```bash
mkdir -p .flow-kit/.local/tmp
cat > .flow-kit/.local/tmp/cases.json <<'EOF'
[{"ID":"DT-1-01","AC":"AC-1","Module / Feature":"Refunds","Title":"Refund within 30 days",
  "Preconditions":"Order placed 5 days ago","Test Steps":"1. Open the order.\n2. Tap Refund.",
  "Test Data":"Order #1001","Expected Result":"Refund requested appears.","Priority":"High"}]
EOF
flow dt-generate .flow-kit/.local/tmp/cases.json
```

1. Open `.flow-kit/PAY-142-refund-api/dt-testcases.xlsx` in Excel.
2. Set **Result** for `DT-1-01` to `Pass`.
3. Save and close Excel.
4. Refresh the readable CSV copy: `flow dt-export`.

### B7. Self-review and PR (`/flow-review`, `/flow-pr`)

```bash
cat > $R/review.md <<'EOF'
| ID | Persona | Severity | File:line | Finding | Suggested fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| R-01 | Security | Minor | App/Refund.swift:1 | Log line | Remove it | Open |
EOF
printf '## PAY-142 · Refund API\n' > $R/pr-description.md

flow status           # ready_for_pr: true (an Open Minor finding does not block; every sign-off is current)
flow complete         # /flow-pr runs this; marks the record completed
git add -A && git commit -qm "PAY-142: feature record"
flow list
cat $R/events.jsonl
```

`events.jsonl` holds one line each for `start`, your `approve` sign-offs, `done`, `design-sync` (it saw the new `main`), `dt-generate` and `complete`. Each line has the time, branch, `HEAD` and your `git user.name`. `feature.json` now has `status: completed` and `completed_tdd`, which records the pinned SHA, the latest `main` and whether the doc was outdated.

### B8. Reviewer view (`/flow-pr-review`)

```bash
flow pr-review 1234   # creates .flow-kit/.local/pr-reviews/PR-1234/ (never committed);
                      # feature_record.reviews shows the author's sign-offs, review_pending is []
flow design-fetch     # TDD at the author's pinned commit, plus the outdated note
git status --short    # clean: the reviewer's files are ignored
```

### B9. Repin, then clean up

```bash
flow start PAY-142 refund-api --tdd mobile/payments/refunds.md --reopen   # a completed record must be reopened
flow design-sync --repin                                                   # pin moves to the latest main
rm -rf /tmp/fk-demo
```

## C. Set up a real app repo

1. **Check access** to the design-docs repo. Clone it once by hand, or open it in Azure DevOps. If you can't read it, ask for access first.
2. **Install** from the flow-kit checkout, on a branch of the app repo. Use the clone URL from Azure DevOps (**Clone** > HTTPS or SSH):

   ```bash
   git -C ~/code/our-ios-app switch -c chore/install-flow-kit
   python3 install.py --platform ios \
     --design-repo https://dev.azure.com/<org>/<project>/_git/<design-repo> \
     --design-subpath mobile \
     --check-design \
     ~/code/our-ios-app
   ```

   - **Platform:** use `--platform android` for an Android app.
   - **SSH:** `git@ssh.dev.azure.com:v3/<org>/<project>/<design-repo>` works too.
   - **`--design-subpath`** (optional) makes `design-list` search one folder by default.
   - **No tokens:** never put one in the URL; flow-kit refuses such URLs.
3. **Sign in if `--check-design` failed.** Run this once from a terminal in the app repo, not in Copilot Chat:

   ```bash
   python3 tools/flow/flow.py design-sync --interactive
   ```

   git signs in through Git Credential Manager (HTTPS) or your SSH key. flow-kit stores no credentials, and commands run by Copilot never stop to ask for them.
4. **Use your own URL type or a local clone (optional).** This is set on your machine only, in the ignored `.flow-kit/.local/config.json`:
   - **Other URL type:** if the team config uses HTTPS but you use SSH, or the reverse, give your URL. It must name the same repo.
   - **Local clone:** if you already have the design-docs repo cloned, give its path. One of the clone's remotes must point at the team's repo. flow-kit reads the clone's `origin/main`, so `git pull` there to get the latest; no sign-in is needed.

   ```bash
   python3 tools/flow/flow.py design-config --local --repo git@ssh.dev.azure.com:v3/<org>/<project>/<design-repo>
   python3 tools/flow/flow.py design-config --local --repo ~/code/design-docs    # or: a local clone
   ```

5. **Fill every `<FILL>`** in `.github/copilot-instructions.md` and `.github/instructions/swift.instructions.md` (or `kotlin.instructions.md`):
   - the build and test commands (run them once in the terminal to be sure they work);
   - the base branch;
   - the test framework;
   - the DT device matrix.
6. **Commit** `.github/`, `tools/flow/` and `.flow-kit/`, then raise a PR for the setup.
7. **Reload VS Code.** In Copilot Chat, switch to **agent** mode and type `/`. Nine `flow-*` commands should appear.

## D. Run a feature in Copilot Chat

Work in the app repo on a branch named `feature/<ID>-<slug>`. The tools find the feature folder from the branch name. After each step, read what Copilot produced, then commit it together with the feature folder.

| # | Run | Then you |
| --- | --- | --- |
| 1 | `/flow-start PAY-142 refund-api mobile/payments/refunds.md`. If you don't know the path, leave it out: Copilot searches with `design-list` and lets you choose. | Paste the task details (description, completion criteria, parent-story ACs), answer `questions.md`, sign off with `/flow-approve questions`, and commit `.flow-kit/PAY-142-refund-api/`. |
| 2 | `/flow-plan` | Read and edit `plan.md`, then sign off with `/flow-approve plan`. If Copilot says the design doc is outdated, either keep the pin or run `flow.py design-sync --repin` and re-plan. |
| 3 | `/flow-steps` | Check the order and AC coverage in `steps.md`, then sign off with `/flow-approve steps`. |
| 4 | `/flow-implement S001`, then the next step, and so on | Review the diff, commit the code together with `steps.md` and `events.jsonl`, then sign off with `/flow-approve S001`. The next step waits for it. |
| 5 | `/flow-dt` | Run the cases on the device matrix and enter results in Excel. Save and close it, run `python3 tools/flow/flow.py dt-export`, then commit the `.xlsx` and `.csv`. |
| 6 | `/flow-review` | Fix findings with `/flow-implement R-01` (then commit and `/flow-approve R-01`), or decline one with `flow.py fixed R-01 --wontfix --notes "why"`. Commit `review.md` after each round. |
| 7 | `/flow-pr` | Commit the feature folder and push. Create the PR in Azure DevOps, paste `pr-description.md` and link the work item. |

- **Progress and next step:** check any time with `python3 tools/flow/flow.py status`. `review_pending` lists outputs waiting for your sign-off.
- **Sign-offs:** run `/flow-approve <name>` and allow the command when VS Code asks, or run `python3 tools/flow/flow.py approve <name>` in your own terminal. If an approved file changes, or a step's commits are squashed, approve it again.
- **Ready for PR** means every step is done, every DT case passed, and `review.md` has no Open Blocker or Major finding.
- **Outdated design doc:** every step from `/flow-plan` on reports it if the doc changed on `main`, and the PR description records it.

## E. Review a PR

In your own clean checkout of the app repo:

1. *Optional:* sign in to Azure DevOps so Copilot can fetch the PR itself. Otherwise paste the PR details when asked.

   ```bash
   az login
   az devops configure --defaults organization=https://dev.azure.com/<org> project=<project>
   ```

2. Run `/flow-pr-review 1234`. Copilot asks before checking out the PR branch, then:
   - reads the TDD at the commit the author pinned;
   - checks the PR description and the committed `.flow-kit/<ID>-<slug>/` record against the code;
   - reviews the diff;
   - notes whether the design doc has changed on `main` since.
3. Read `.flow-kit/.local/pr-reviews/PR-1234/review.md`. It stays on your machine. Post the comments you agree with and vote in Azure DevOps; Copilot never posts or votes.
4. After the author pushes fixes, run `/flow-pr-review 1234` again. Earlier findings are marked `Resolved` or kept `Open`.

## If something goes wrong

See [Troubleshooting](./README.md#troubleshooting) in the README. The most common fixes:

- **"Could not sign in" or "not found or no access":** run `python3 tools/flow/flow.py design-sync --interactive` in a terminal, and check the URL with `python3 tools/flow/flow.py design-config`.
- **"Not found on main":** the path is relative to the root of the design-docs repo, and the doc must be merged to `main`.
- **"No active feature":** switch to the `feature/<ID>-<slug>` branch, or run `/flow-start`.
