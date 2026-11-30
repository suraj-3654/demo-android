# Changelog

All notable changes to flow-kit are recorded here. flow-kit follows [Semantic Versioning](https://semver.org/); see [Versions and upgrades](./README.md#versions-and-upgrades) for what each part of the version means for flow-kit and how to release.

## [Unreleased]

### Added

- Project-level Basic Design Document configuration alongside task-level TDDs, with an installation-configured BDD path, a shared TDD/BDD branch, independent search-folder settings, automatic feature pinning, read-only snapshots, drift reporting, re-pinning and reviewer fetch.
- `design-config --basic-design-doc/--basic-design-subpath`, `basic-design-list`, and `basic-design-fetch`; installer options `--basic-design-doc` and `--basic-design-subpath`.

## [0.3.0] - 2026-11-30

Flow-kit now runs per assigned Azure DevOps **Task** instead of per user story. **This release renames files, commands and IDs, so records written by 0.2.0 or earlier are not supported.**

### Changed

- **Input is one Azure DevOps Task.** `inputs/stories.md` is now `inputs/task.md`. `/flow-start` takes the task ID and has the developer paste the task details by hand: description, completion criteria and the relevant parent-story ACs. Completion criteria and parent-story ACs are numbered `AC-n`, and are never invented. Every task still gets a TDD, the DT workbook and the full review gates.
- **The implementation breakdown is now "steps".** `/flow-tasks` is now `/flow-steps`, `tasks.md` is `steps.md`, and IDs are `S001`, `S002`, ... instead of `T001`. The commands are `approve steps`, `gate steps`, `revoke steps` and `done <S001>`. `/flow-approve`, `/flow-implement` and the other skills use the new names.
- `flow.py status` reports `task_filled`, `has_steps`, `steps` and `next_step_id` (previously `stories_filled`, `has_tasks`, `tasks` and `next_task`). Approval events for code carry a `step` key instead of `task`.
- The PR template shows the Azure DevOps task (and the parent story, when `task.md` names it) as the work item.
- `install.py` removes the old `flow-tasks` skill on upgrade, as with any skill the new version no longer ships.

## [0.2.0] - 2026-11-29

### Added

- **Developer sign-offs.** The developer must approve each output before the next step can use it: the clarifications (`questions.md` with the numbered ACs), `plan.md`, `tasks.md`, and every code commit (per task, or per review fix). `flow.py` enforces this through `gate <step>`, and `done`, `dt-generate` and `complete` refuse without the sign-offs.
- `flow.py approve <questions|plan|tasks|T001|R-01>` (in the developer's terminal, with a typed confirmation) and `flow.py revoke`. Approvals are `approve` events in `events.jsonl`.
- **Approval from Copilot Chat** with the new `/flow-approve` skill. It previews what will be approved (`approve --preview`), then records it only if nothing changed since the preview (`--from-chat --expect`). `install.py` adds a `chat.tools.terminal.autoApprove` rule to `.vscode/settings.json`, so VS Code always asks before the approval runs.
- An approval becomes stale if its document changes afterwards. Code approvals follow their commits through a clean rebase (`git patch-id`) and become stale after a squash or a conflicting rebase.
- **Versioning.** `VERSION`, this changelog, `flow.py version` / `--version`, and `install.py --version`. `install.py` records the installed version, the platform and a hash of each kit file in `.flow-kit/kit.json`. It reports a new install, upgrade or reinstall, refuses a downgrade without `--allow-downgrade`, and removes kit files that an older version installed but this version no longer ships. `status` reports a partial upgrade or changed kit files under `kit`. Feature records and events carry the flow-kit version.
- The PR description has a **Developer sign-offs** section, and `/flow-pr-review` checks the sign-offs.

### Changed

- `ready_for_pr` and `complete` also require every sign-off to be current.
- `status` reports `reviews`, `review_pending` and `kit`.

## [0.1.0] - 2026-11-29

The first version (MVP), released without a version number.

### Added

- The slash commands `/flow-start`, `/flow-plan`, `/flow-tasks`, `/flow-implement`, `/flow-dt`, `/flow-review`, `/flow-pr` and `/flow-pr-review`, and the helper `tools/flow/flow.py`.
- Technical design documents read from a separate design-docs repo (`main`), pinned per feature, with drift reported.
- Feature records in `.flow-kit/<ID>-<slug>/`, committed for audit; per-developer state in `.flow-kit/.local/`.
- An Excel developer-test workbook with a CSV copy, persona-based self-review, and PR description and PR review skills.
