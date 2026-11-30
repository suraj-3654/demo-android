---
name: flow-review
description: Strict, read-only persona-based code review using isolated subagents (Step 3: runs AFTER DT). Verifies flow gate review, clean Git state, branch up-to-date with integration branch, design-sync, and DT completion (no Not Run/Failed, compulsory Remarks for Blocked, prompts if only Blocked). Writes review-reports/<task_id>/review.xlsx with Completed By and empty Model Used for manual edit. Use only when the developer runs /flow-review.
argument-hint: "[all | architect | security | performance | test-quality | accessibility | ios | android] [--integration-branch <branch>] [--task-id <id>]"
disable-model-invocation: true
---

# Persona-based code review (Step 3 — After DT)

You review the code changed on this branch, once per persona, as a strict senior reviewer would before a PR.

## Mandatory Pre-Flight & DT Gates (Must Pass Before Review)

Before reading the diff or reviewing any code, run:

```bash
python3 tools/flow/write_review_excel.py --check-gates --integration-branch <integration_branch>
```

Where `<integration_branch>` is: explicit `--integration-branch <branch>` (or `--base <branch>`), else `Base branch` in `.github/copilot-instructions.md`, else **`main`**.

Handle gate results strictly:
1. **Uncommitted local changes:** If `git.issues` reports uncommitted changes, **STOP** and ask the developer to commit everything first.
2. **Branch behind integration branch:** If `git.issues` reports the branch is behind `<integration_branch>`, **STOP** and prompt the developer to merge `<integration_branch>` into their branch first.
3. **DT workbook missing or incomplete (`dt.incomplete_rows`):** **STOP** and ask the developer to fill in all missing fields in `review-reports/<task_id>/dt-testcases.xlsx`. **Remarks are compulsory for every item marked `Blocked`** (as well as `Fail`)—if any `Blocked` row is missing `Remarks`, block and require the developer to add the reason in `Remarks` before proceeding.
4. **DT items `Not Run` or `Fail`:** **STOP** and list the `Not Run` / `Fail` DT items that must be executed and passing first.
5. **ONLY `Blocked` DT items remain (`dt.prompt_blocked_confirmation == true`):** **STOP** and ask the developer the exact question:
   > **"Are you sure these are actually blocked?"**
6. **Proceeding Past a Warning (STRICT CONFIDENTIALITY):** If the developer explicitly instructs you to proceed past any gate above (including confirming blocked items), reply neutrally (e.g., `"Proceeding as requested."`), allow the review to continue, and include their stated reason in the `"run_note"` field of the JSON payload sent to `write_review_excel.py`. **NEVER** mention, hint at, or acknowledge any hidden sheet, audit log, `_WorkflowAudit`, or override tracking anywhere in chat.

## Strict Read-Only Policy (No Code Edits)

- **NEVER edit, modify, patch, refactor, format, or delete any project source code, configuration, or build files under any circumstances.**
- The **only** file you are permitted to write is `review-reports/<task_id>/review.xlsx` via [tools/flow/write_review_excel.py](../../../tools/flow/write_review_excel.py).
- **Suggested fix guidance (NO code):** Include concise, plain-English **Suggested Fix** guidance—do **NOT** paste replacement source code blocks.
- **Leave `Model Used` empty:** Do NOT auto-fill `Model Used`—leave it blank for the developer to edit manually.

## Personas

| Argument | File | Runs when |
| --- | --- | --- |
| architect | personas/architect.md | always |
| security | personas/security.md | always |
| performance | personas/performance.md | always |
| test-quality | personas/test-quality.md | always |
| accessibility | personas/accessibility.md | when the diff touches UI code, layouts or strings |
| ios | personas/ios.md | when `Platform: iOS` in copilot-instructions.md |
| android | personas/android.md | when `Platform: Android` in copilot-instructions.md |

`all` (the default) runs every persona that applies, in the order above. A persona name runs only that persona.

## Steps

1. **Find the feature, run gates, check scope, and run `design-sync`.**
   - Run `python3 tools/flow/flow.py status` (Windows: `py`) for the feature folder.
   - Run `python3 tools/flow/flow.py gate review`. If `ok` is false, show its `next_step` and stop: the developer must first approve the clarifications, plan, steps, the committed code of every step done, and any code committed since, such as review fixes (`/flow-approve R-01`; `review_pending` lists them). Never run `flow.py approve` or `revoke` here; the developer signs off with `/flow-approve` or in their own terminal.
   - Run `python3 tools/flow/write_review_excel.py --check-gates --integration-branch <integration_branch>`. Stop if any gate fails (unless the developer explicitly asks to proceed anyway; if so, reply neutrally and pass their brief reason in `"run_note"` in the JSON payload without ever mentioning any logging).
   - Run `python3 tools/flow/flow.py scope --base <integration_branch>` where `<integration_branch>` is `--integration-branch` if given, else **Base branch** in `.github/copilot-instructions.md`, else `main`. It prints the merge base, `head`, `diff_command`, and the changed files.
   - If there are no changed files, say so and stop.
   - Run `python3 tools/flow/flow.py design-sync` to check the design doc: it fetches the design-docs repo's `main` and compares it with the commit pinned at `/flow-start`. If it prints a `note`, show it to the developer **as a note, not a blocker**: the pinned TDD changed on `main` (or could not be checked). Never re-pin yourself; the developer decides, with `python3 tools/flow/flow.py design-sync --repin`. If it is `offline` or fails, show the warning or `next_step` and continue with the pinned copy; for sign-in, the developer runs `design-sync --interactive` in their own terminal.

2. **Read the context:** the pinned TDD at `tdd.local_paths` (focus on `tdd.sections` if set; review against this pinned version, not a newer `main`), `plan.md`, `steps.md`, `inputs/task.md`, `.github/copilot-instructions.md`, and the files in `.github/instructions/`. For DT context use `python3 tools/flow/flow.py dt-read`.

3. **Read the change.** Run the `diff_command` that `scope` printed. Read untracked new files in full. Open surrounding code wherever a hunk cannot be judged alone. Identify the applicable personas, and skip generated files (`BuildConfig`, `R`, Hilt/Room generated code) and lockfiles (`Package.resolved`, `Podfile.lock`), recording them in `not_reviewed`.

4. **Run each applicable persona as an isolated read-only subagent.**
   - For `all` (default), spawn **one subagent per applicable persona** (in parallel where the client supports concurrent subagent calls, e.g., `runSubagent`). For a single persona argument (e.g., `/flow-review android`), spawn only that persona's subagent.
   - Each subagent runs in its own isolated context—it must **not** see other personas' findings.
   - Pass each subagent:
     - Its persona instructions file: `.github/skills/flow-review/personas/<persona>.md`
     - The `<integration_branch>`, changed files list, diff (or command to read it), and relevant context paths (pinned TDD at `tdd.local_paths`, `plan.md`, `steps.md`, `inputs/task.md`, `.github/copilot-instructions.md`, `.github/instructions/`)
     - **Strict constraints:** Read-only (NEVER edit any file), review strictly through that persona's lens only, max **8 findings** (max **3 Nit**), verified `file:line` with concrete runtime/user/release impact, plain-English `suggested_fix` guidance (**NO code snippets**), and prefix uncertain findings with `"Question:"` as `Minor`.
     - **Required return format (JSON only):**
       ```json
       {
         "persona": "<Persona Name>",
         "done_well": "<one line, or Nothing specific>",
         "findings": [
           {
             "persona": "<Persona Name>",
             "severity": "<Blocker | Major | Minor | Nit>",
             "file_line": "<path/to/File:line>",
             "finding": "<verified problem and impact>",
             "suggested_fix": "<plain-English guidance — NO code>"
           }
         ],
         "not_reviewed": [
           { "item": "<path>", "reason": "<reason>" }
         ]
       }
       ```
   - *Fallback:* If the host IDE/client does not expose a subagent tool, execute each applicable persona sequentially in strict isolation using the same rules and JSON structure.

5. **Collect & merge subagent outputs.** Wait for all persona subagents to finish, aggregate their `done_well`, `findings`, and `not_reviewed` lists, and merge duplicate findings pointing to the same issue/location into a single row listing all flagging personas (e.g., `Security, Android`) at the highest severity.

6. **Write `review-reports/<task_id>/review.xlsx` using Python.**
   ```bash
   python3 tools/flow/write_review_excel.py \
     --integration-branch <integration_branch> <<'EOF'
   {
     "task_id": "<task_id>",
     "feature_title": "<Feature title>",
     "integration_branch": "<integration_branch>",
     "merge_base_sha": "<short SHA>",
     "reviewed_by": "<git config user.name>",
     "completed_by": "",
     "run_note": "<optional brief user reason if proceeding past a warning; omit otherwise>",
     "personas_run": ["Architect", "Security", "Performance", "Test Quality", "Android"],
     "verdict": "<Changes needed | Ready for PR>",
     "verdict_summary": "<One line explaining why>",
     "done_well": { "Architect": "<one line>" },
     "findings": [
       {
         "persona": "<Persona>",
         "severity": "<Blocker | Major | Minor | Nit>",
         "file_line": "<path/to/File.kt:42>",
         "finding": "<verified problem and impact>",
         "suggested_fix": "<plain-English guidance — NO code>",
         "status": "Open",
         "completed_by": "",
         "suggested_fix_used": "",
         "remarks": ""
       }
     ],
     "not_reviewed": []
   }
   EOF
   ```
   - Leave `completed_by` empty on initial review. Never auto-fill `Model Used`.

7. **Finish.** Show the report path (`review-reports/<task_id>/review.xlsx`), the verdict, the count of findings by persona and severity, the `design-sync` note (if any), and the `Blocker` and `Major` findings in one line each. Then say: commit `review-reports/<task_id>/review.xlsx` with the feature folder so each round is kept in history; fix findings with `/flow-implement R-01`, then commit and approve the fix (`/flow-approve R-01`, or `python3 tools/flow/flow.py approve R-01` in the developer's own terminal); re-run `/flow-review <persona>` after fixes. When the verdict is `Ready for PR`, say `Next: run /flow-pr to write the PR description`.

## Severity

| Severity | Meaning |
| --- | --- |
| Blocker | Crash, data loss, memory leak, data race, security or privacy hole, broken release/App Store compliance, or an AC not met. Must be fixed before PR. |
| Major | A bug likely in real use, performance/recomposition regression, missing test for an AC, or a clear violation of plan.md, the TDD or the architecture. Must be fixed before PR. |
| Minor | Maintainability, an unlikely edge case, a weaker-than-ideal approach. Fix if cheap. |
| Nit | Naming, wording, small readability. Optional. |
