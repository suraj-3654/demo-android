# PR review: PR <number> · <title>

Source: <branch> @ <head short SHA> · Target: <target> @ <merge base short SHA> · Reviewed: <YYYY-MM-DD> · Personas: <list>
TDD: `<path in the design-docs repo>` @ `<pinned short SHA>` (<up to date | outdated: files | not checked on configured branch>) · Sections: <sections, or "whole document"> · Context: <"PR description from /flow-pr" | "PR description without flow-kit sections">
Project BDD: <configured path @ pinned short SHA and drift status>

## Recommendation

**<Approve | Approve with suggestions | Wait for author>**: <one line why>

## PR description check

| Check | Result |
| --- | --- |
| Every AC has a change and a unit test that asserts it | <Yes | No: AC-n, ...> |
| Code follows selected TDD/BDD; every difference is listed as a deviation | <Yes | No: ...> |
| DT: every case passed, or the exceptions are explained | <Yes | No: ...> |
| Every Won't fix in the self-review is justified | <Yes | No: ...> |
| The committed .flow-kit record matches the description and touches only this feature | <Yes | No: ... | No record in the PR> |

## Findings

Status is one of: Open, Resolved, Won't fix.

| ID | Persona | Severity | File:line | Finding | Suggested fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| R-01 | <Persona> | <Blocker / Major / Minor / Nit> | <path:line> | <problem and its impact> | <specific fix> | Open |

## By persona

### <Persona>

- Findings: <n> (<x> Major, <y> Minor, ...)
- Done well: <one line, or "Nothing specific">

## Not reviewed

<Anything you could not judge: missing context, generated code, binary assets, code outside the diff that the change depends on.>

## Rounds

| Round | Head | Date | New findings | Resolved |
| --- | --- | --- | --- | --- |
| 1 | <short SHA> | <YYYY-MM-DD> | <n> | 0 |
