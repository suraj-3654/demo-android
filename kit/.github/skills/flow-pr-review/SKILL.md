---
name: flow-pr-review
description: Reviewer's AI-assisted, persona-based review of an Azure DevOps pull request. Works from the PR branch diff, the PR description written by /flow-pr, the TDD from the design-docs repo at the commit the PR names, and the feature's committed .flow-kit record when the PR has one. Writes the reviewer's working file in .flow-kit/.local/pr-reviews/ (never committed) and prints findings as ready-to-paste PR comments. Use only when the reviewer runs /flow-pr-review.
argument-hint: "<PR number> [all | architect | security | performance | test-quality | accessibility | ios | android]"
disable-model-invocation: true
---

# Review a pull request

You help the **reviewer**, not the author. You review the PR as a strict senior reviewer would, once per persona. You **do not edit source code**, post comments, vote or complete the PR in Azure DevOps; the reviewer does all of that.

Everything you know about the feature comes from the PR description, the TDD (from the team's design-docs repo, at the commit the author pinned), the code and, when the PR branch has one, the feature's committed record folder `.flow-kit/<ID>-<slug>/` (the author's audit trail). Never edit the author's record. Your own review file lives in `.flow-kit/.local/`, which git ignores; it is never committed or pushed.

## Steps

1. **Get the PR number** from the command. If it is missing, ask for it.

2. **Get the PR details.**
   - If the Azure CLI with the `azure-devops` extension is available (`az extension show --name azure-devops` succeeds), run:

     ```
     az repos pr show --id <PR> --query "{title:title, description:description, source:sourceRefName, target:targetRefName, status:status, head:lastMergeSourceCommit.commitId}" -o json
     ```

     If it fails (not signed in, organisation not detected), show the error and fall back to the next point.
   - Otherwise ask the reviewer to paste the PR title, description, source branch and target branch.
   - Strip `refs/heads/` from branch names.
   - If the description says the full context is in the first PR comment, ask the reviewer to paste that comment.

3. **Get the code.** Never discard, stash or commit the reviewer's work.
   - Run `git status --porcelain`. If it prints anything, stop and ask the reviewer to commit or stash their changes first.
   - If the current branch is not the PR's source branch, offer to switch: `az repos pr checkout --id <PR>`, or `git fetch origin <source>` then `git switch <source>`. Run it only if the reviewer says yes.
   - Run `git fetch origin <target>` and `git pull --ff-only` so the diff matches the PR. If `head` from step 2 is known and differs from `git rev-parse HEAD`, say so.

4. **Prepare the review folder and the diff.** Run (Windows: `py` instead of `python3`):

   ```
   python3 tools/flow/flow.py pr-review <PR>
   python3 tools/flow/flow.py scope --base origin/<target>
   ```

   Use the `review_file` path from the first command, and the paths under `feature_record.files` if `feature_record` is set; never search under `.flow-kit/`. `scope` lists code in `files` and the record's changes in `flow_kit_files`. If `files` is empty, say so and stop.

5. **Read the context.**
   - The PR description. A description written by `/flow-pr` ends with `Prepared with flow-kit /flow-pr` and has these sections: Acceptance criteria, Approach, Deviations from the design docs, AC coverage, Developer testing (DT), Self-review, Developer sign-offs, Reviewer focus.
   - If those sections are missing, the PR was not prepared with `/flow-pr`. Ask the reviewer for the TDD and BDD paths in the design-docs repo (and commits, if known) and the acceptance criteria. If they do not have them, continue with the diff alone and list what was missing under **Not reviewed**.
   - The task TDD and project BDD at the commits the author pinned. Run `design-fetch` and `basic-design-fetch`. Without a record, pass the description's `--sha` and `--path` to the corresponding command. These commands do not change the author's record. Read returned local paths and applicable sections.
     - If the committed `tdd` or `basic_design_docs` record and the description disagree on selected paths or commits, that is a finding (Architect).
     - If a fetch fails with `path_not_found` or `sha_not_found`, or a pinned commit is no longer in its configured branch history, record a Major finding: the PR's design reference is missing or off-branch.
     - If it fails with `auth`, `network` or `timeout`, it is not the author's fault: show the `next_step` (the reviewer signs in with `design-sync --interactive` in their own terminal) and list the affected design doc under **Not reviewed**.
     - If the TDD or BDD is outdated, tell the reviewer (`note`) and check that the description's **Design doc status** discloses it. Undisclosed drift is a Minor finding; drift that changes what an AC requires is a Question for the reviewer to raise.
   - `.github/copilot-instructions.md` and the files in `.github/instructions/`.
   - If `feature_record` is set: `inputs/task.md`, `plan.md`, `review.md`, `dt-testcases.csv` and `feature.json` at the printed paths.

6. **Read the change.** Run the `diff_command` that `scope` printed. Open surrounding code wherever a hunk cannot be judged alone. Start with the files listed under **Reviewer focus**.

7. **Check the PR description against the code.** The description contains the author's claims; verify them:
   - every AC appears in **AC coverage**, and each named unit test exists and really asserts that AC;
   - the code follows selected pinned TDD/BDD documents, and every difference is listed under **Deviations from the design docs**;
   - **Design doc status** matches what both fetch commands report;
   - **DT** shows every case passed, or explains why not;
   - each `Won't fix` reason under **Self-review** is acceptable.

   If `feature_record` is set, also check the record against the description:
   - the acceptance criteria match `inputs/task.md` verbatim, and the deviations match `plan.md`;
   - the DT summary matches `dt-testcases.csv`, and `status` in `feature.json` is `completed`;
   - the `Won't fix` findings and reasons match `review.md`;
   - `feature_record.review_pending` is empty: the author signed off the clarifications, plan, steps and every code commit (`reviews.unapproved_commits` is empty) (`feature_record.reviews`, from the `approve` events in `events.jsonl`), and the **Developer sign-offs** section matches. A missing or `stale` sign-off is a Major finding (Architect): that output reached the PR without the author's review. Report how each was given (`via`: chat or terminal) as information, not a finding;
   - `scope` shows no `flow_kit_outside_feature` changes: a PR must not edit another feature's record.

   A false or missing claim, or a record that contradicts the description, is a finding (Architect or Test quality persona).

8. **Review once per persona.** Use the persona files in [../flow-review/personas/](../flow-review/personas/), with the same selection rules as `/flow-review`:

   | Argument | File | Runs when |
   | --- | --- | --- |
   | architect | architect.md | always |
   | security | security.md | always |
   | performance | performance.md | always |
   | test-quality | test-quality.md | always |
   | accessibility | accessibility.md | when the diff touches UI code, layouts or strings |
   | ios | ios.md | when `Platform: iOS` in copilot-instructions.md |
   | android | android.md | when `Platform: Android` in copilot-instructions.md |

   `all` (the default) runs every persona that applies. The persona files mention the developer's record files; read the committed file when `feature_record` lists it, otherwise the matching part of the PR description:

   | Persona file says | Use |
   | --- | --- |
   | plan.md | `plan.md`, or Approach and Deviations from the design docs |
   | task.md, the ACs | `inputs/task.md`, or Acceptance criteria |
   | DT workbook | `dt-testcases.csv`, or Developer testing (DT) |

   For each persona, review the whole diff **only through that lens**. Record findings that:
   - point at changed or new code, with `file:line`;
   - explain the concrete problem or risk, not a general principle;
   - give a specific fix;
   - are not something the linter or formatter already enforces;
   - are not a `Won't fix` from the Self-review whose reason you accepted in step 7.

   At most **8 findings per persona**, at most **3 of them Nit**. If you suspect a problem but cannot confirm it from the code, record it as **Minor** and start the finding with "Question:". Note in one line what each persona found well done, if anything. Merge duplicates across personas: one row, both personas listed, the higher severity.

9. **Write the review file** at `review_file` from [the PR review template](./pr-review-template.md).
   - Finding IDs are `R-01`, `R-02`, ... Status of new findings is `Open`.
   - **Re-review** (the file already exists): this is the next round. Set an earlier finding to `Resolved` if the new code fixes it; keep it `Open` otherwise; keep `Won't fix` as is. New IDs continue after the highest existing ID. Add a row to **Rounds**.
   - When a single persona was run, replace only that persona's Open rows.
   - **Recommendation**, using Azure DevOps vote names: `Wait for author` if any Open finding is Blocker or Major; `Approve with suggestions` if only Minor or Nit findings are Open; `Approve` if none are Open. Never recommend `Reject`; that is the reviewer's call.

10. **Finish in chat.**
    - The recommendation with one line why, and the PR description check results.
    - Every **Open** finding as a ready-to-paste PR comment, Blockers first:

      ```
      **[R-01] Major · Security**: `path/to/File.swift:42`
      <finding>
      **Suggested fix:** <fix>
      ```

    - The review file path, which stays on the reviewer's machine. Remind the reviewer to post the comments they agree with on the matching lines in Azure DevOps, and to run `/flow-pr-review <PR>` again after the author pushes fixes.

## Severity

| Severity | Meaning |
| --- | --- |
| Blocker | Crash, data loss, security or privacy hole, or an AC not met. |
| Major | A bug likely in real use, a missing test for an AC, an unlisted deviation from the TDD, a false claim in the PR description, or a clear violation of the architecture. |
| Minor | Maintainability, an unlikely edge case, a weaker-than-ideal approach. |
| Nit | Naming, wording, small readability. Optional. |
