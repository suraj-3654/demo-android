# Copilot instructions: <App name> (iOS)

Platform: iOS
Base branch: develop
<!-- FILL: set Base branch to the branch your PRs target (develop, main, ...). Replace every <FILL> below, then delete these comments. -->

## Project

<!-- FILL: three to five lines on what the app does and how it is built. -->
- Language: Swift <FILL version>; minimum iOS: <FILL>
- UI: <FILL SwiftUI | UIKit | both>; architecture: <FILL e.g. MVVM with coordinators>
- Concurrency: <FILL async/await | Combine>
- Dependency injection: <FILL>
- Main folders: <FILL e.g. App/Features/<Feature>/{Views,ViewModels,Services}, AppTests/>
- Mocks and fakes live in: <FILL path>

## Build and test

Run from the repo root. Agents use exactly these commands; `-quiet` keeps the output readable.

- Build: `xcodebuild -workspace <FILL>.xcworkspace -scheme <FILL> -destination 'platform=iOS Simulator,name=iPhone 16' -quiet build`
- Unit tests (all): `xcodebuild -workspace <FILL>.xcworkspace -scheme <FILL> -destination 'platform=iOS Simulator,name=iPhone 16' -quiet test`
- Unit tests (one class): add `-only-testing:<FILL TestTarget>/<TestClass>` to the test command.
- Lint: `swiftlint lint --quiet` <!-- FILL: remove if SwiftLint is not used -->

## Unit test conventions

- Framework: <FILL XCTest | Swift Testing>
- Name every test after the acceptance criterion it proves: `func test_AC1_rejectsNegativeAmount()`. A test covering two ACs: `test_AC1_AC3_...`.
- One behaviour per test, Arrange / Act / Assert. No real network, clock or file system; use the existing mocks and fakes.

## DT device matrix

DT cases (/flow-dt) are run on these:

| Device | iOS | Type |
| --- | --- | --- |
| iPhone SE (3rd generation) | <FILL minimum supported iOS> | Simulator |
| iPhone 16 Pro Max | <FILL latest iOS> | Simulator |
| <FILL a team test device> | <FILL> | Device |

## AI workflow rules

- The developer's feature work follows: /flow-start → /flow-plan → /flow-steps → /flow-implement (per step) → /flow-dt → /flow-review → /flow-pr. The PR reviewer runs /flow-pr-review <PR number>.
- One feature record is one Azure DevOps Task. The developer pastes its details (description, completion criteria, relevant parent-story ACs) into `inputs/task.md`. "Step" means flow-kit's own implementation breakdown (`steps.md`, `S001`), never an Azure DevOps task.
- The repo is hosted on Azure DevOps. PR descriptions are limited to 4,000 characters.
- Technical design documents (TDDs) and Basic Design Documents (BDDs) live in the team's separate design-docs repo on Azure DevOps (set in `.flow-kit/config.json`). Both are required for every feature. The project BDD path is configured once in `.flow-kit/config.json` during installation; the task TDD is selected per feature. Both documents use the same configured branch, defaulting to `main`, and have independently configurable search folders. /flow-start pins both; read them only from the printed `tdd.local_paths` and `basic_design_docs.local_paths` (read-only copies in `.flow-kit/.local/`, never committed) and never edit them. Design changes go through the design-docs repo.
- Every step after /flow-start runs `python3 tools/flow/flow.py design-sync`. When it reports TDD or BDD drift from its configured branch, tell the developer; it is a note, not a blocker. Only the developer moves pins (`design-sync --repin`).
- The developer signs off the clarifications, plan, steps and every code commit (per step, or per review fix) with `/flow-approve <questions|plan|steps|S001|R-01>` in chat, or `python3 tools/flow/flow.py approve <...>` in their own terminal. **Run `flow.py approve` only inside `/flow-approve`, for the one item the developer named in that message; never run `revoke`**, never edit `events.jsonl` by hand, and never work around a failed `flow.py gate <step>`: show its `next_step` and stop.
- If `flow.py status` prints a `kit.note` (an incomplete flow-kit upgrade, or kit files changed since install), tell the developer once; it does not block. Never edit the flow-* skills or `tools/flow/` to work around it.
- Never ask for, store or handle credentials. If the design-docs repo needs sign-in, the developer runs `python3 tools/flow/flow.py design-sync --interactive` in their own terminal.
- Each feature's records live in `.flow-kit/<ID>-<slug>/` and are committed with the feature's code, so they can be audited later. Per-developer state lives in `.flow-kit/.local/`, which git ignores; never commit it. Never search for these files: run `python3 tools/flow/flow.py status` (or `pr-review` for a reviewer) and use the paths it prints. On Windows, use `py` wherever a skill says `python3`.
- Read only the active feature's folder; other folders in `.flow-kit/` are other features' records, not requirements. Never edit or delete another feature's records.
- Never edit files in `.flow-kit/*/inputs/`, except adding AC IDs during /flow-start.
- Follow `plan.md`. If the code forces a different approach, stop and explain before changing direction.
- Implement one step at a time and stop after it. Never commit, push or switch branches unless asked.
- No new third-party dependencies without asking.
- Never put secrets, tokens or customer data in code, logs, tests or chat.
