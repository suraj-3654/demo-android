---
name: flow-dev-test
description: Strict, read-only Developer Test (DT) case creator (Step 1: runs BEFORE Self Review). Verifies clean Git state and that the branch is up-to-date with the integration branch, designs DT cases from the diff/ACs, and writes review-reports/<task_id>/dt-testcases.xlsx with default Status set to Not Run and Executed By / Remarks left empty and with Model Used left empty for manual edit. Use only when the developer runs /flow-dev-test.
argument-hint: "[all | unit | ui | regression] [--integration-branch <branch>] [--task-id <id>]"
disable-model-invocation: true
---

# Developer Test (DT) Case Creation (Step 1 — Before Self Review)

You analyse the active branch changes, acceptance criteria, and architecture to design thorough Developer Test Cases (DT) and save them into `review-reports/<task_id>/dt-testcases.xlsx`.

## Rules

- **Fill in DT test cases, NEVER their results:** Populate `Test ID`, `AC Ref`, `Category`, `Priority`, `Test Title`, `Preconditions`, `Test Steps`, `Expected Result`, and `Test Type`. Default `Status` to **`Not Run`**, and **NEVER auto-fill `Pass`/`Fail`/`Blocked`, `Executed By`, or `Remarks`**—leave them for the developer to update after executing the tests.
- **No `Automation Candidate` or `Suggested Test Name`:** Those columns are removed.
- **Leave `Model Used` empty:** Do NOT log or auto-fill `Model Used`—leave it blank for the developer to edit manually.
- **Strictly read-only on source code:** Never edit production, test, build, or config files.
- **Git Pre-Flight Checks (Mandatory):**
  1. **No local uncommitted changes:** `git status --porcelain` must be empty. If uncommitted changes exist, stop and ask the developer to commit everything first.
  2. **Updated with integration branch:** Check if the current branch contains the latest commits from `<integration_branch>` (from `--integration-branch` / `--base`, else `Base branch` in `.github/copilot-instructions.md`, else `main`). If behind, stop and prompt the developer to merge `<integration_branch>` into their branch first.

## Steps

1. **Resolve `<integration_branch>` and `<task_id>`, then run Git pre-flight check.**
   ```bash
   python3 tools/flow/write_dt_excel.py --check-git --integration-branch <integration_branch>
   ```
   - Stop if uncommitted changes exist or if the branch is behind `<integration_branch>` (unless the developer explicitly asks to proceed anyway).

2. **Read context and diff against `<integration_branch>`.**
   - Read the pinned TDD at `tdd.local_paths` and BDD at `basic_design_docs.local_paths`, plus `inputs/task.md`, `plan.md`, `steps.md`, `.github/copilot-instructions.md`, and the diff (`tools/flow/flow.py scope --base <integration_branch>` or `git diff <integration_branch>...HEAD`). Skip generated files and lockfiles (log them as `Out of Scope` in `scope_items`).

3. **Design Developer Test Cases (definitions only — NO results).**
   - Cover Positive (AC happy paths), Negative/Failure, Edge/Boundary, Regression/Blast-Radius, Lifecycle/State (Android rotation/process death/R8; iOS `@MainActor`/`.task`/UIKit reuse), Security/Privacy, and Accessibility/UI.

4. **Write `review-reports/<task_id>/dt-testcases.xlsx` using Python.**
   ```bash
   python3 tools/flow/write_dt_excel.py \
     --integration-branch <integration_branch> <<'EOF'
   {
     "task_id": "<task_id>",
     "feature_title": "<Feature title>",
     "platform": "<Android | iOS>",
     "integration_branch": "<integration_branch>",
     "merge_base_sha": "<short SHA>",
     "created_by": "<git config user.name>",
     "scope_summary": "<One-line summary of tested changes>",
     "test_cases": [
       {
         "ac_ref": "AC-1",
         "category": "<Positive | Negative | Edge / Boundary | Regression | Lifecycle / State | Security / Privacy | Accessibility / UI>",
         "priority": "<P0-Critical | P1-High | P2-Medium | P3-Low>",
         "title": "<Concise test case title>",
         "preconditions": "<Required state or setup>",
         "steps": ["<Step 1>", "<Step 2>"],
         "expected": "<Exact observable outcome>",
         "test_type": "<Unit | UI/Integration | Manual>"
       }
     ],
     "scope_items": [
       { "area": "<path/to/File>", "coverage_type": "Covered", "notes": "<notes>" }
     ]
   }
   EOF
   ```

5. **Finish.** Show the workbook path (`review-reports/<task_id>/dt-testcases.xlsx`), test case counts by priority, and remind the developer to execute the test cases, fill in `Status`, `Executed By`, `Remarks`, and `Model Used` manually, and then run `/flow-review`.
