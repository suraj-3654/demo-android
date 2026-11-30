# Copilot instructions: <App name> (Android)

Platform: Android
Base branch: develop
<!-- FILL: set Base branch to the branch your PRs target (develop, main, ...). Replace every <FILL> below, then delete these comments. -->

## Project

<!-- FILL: three to five lines on what the app does and how it is built. -->
- Language: Kotlin <FILL version>; minSdk <FILL>, targetSdk <FILL>
- UI: <FILL Jetpack Compose | Views | both>; architecture: <FILL e.g. MVVM + use cases + repositories>
- Async: Coroutines and Flow
- Dependency injection: <FILL Hilt | Koin>
- Modules: <FILL e.g. :app, :core:network, :feature:refunds>
- Mocks and fakes live in: <FILL path>

## Build and test

Run from the repo root. Agents use exactly these commands. On Windows use `gradlew.bat` instead of `./gradlew`.

- Build: `./gradlew :app:assembleDebug` <!-- FILL module and variant -->
- Unit tests (all): `./gradlew :app:testDebugUnitTest`
- Unit tests (one class): `./gradlew :app:testDebugUnitTest --tests "<FILL package>.<TestClass>"`
- Lint: `./gradlew ktlintCheck detekt` <!-- FILL: remove tools not used -->

## Unit test conventions

- Framework: <FILL JUnit 4 | JUnit 5>, <FILL MockK | Mockito>, <FILL Turbine for Flow, kotlinx-coroutines-test>
- Name every test after the acceptance criterion it proves: `fun ac1_rejectsNegativeAmount()`. A test covering two ACs: `ac1_ac3_...`.
- One behaviour per test, Arrange / Act / Assert. Use `runTest` and a test dispatcher; no real network, clock or file system.

## DT device matrix

DT cases (/flow-dt) are run on these:

| Device | Android | Type |
| --- | --- | --- |
| Small phone, e.g. Pixel 4a | <FILL minSdk API level> | Emulator |
| Pixel 9 | <FILL latest API level> | Emulator |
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
