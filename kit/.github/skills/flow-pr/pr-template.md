## <ID> · <feature title>

**Task:** <#12345 for the Azure Boards task, or the ticket key> · **Parent story:** <#67890 if named in task.md, otherwise omit> · **TDD:** [`<path in the design-docs repo>`](<link from tdd.links>) @ `<pinned short SHA>` in <design-docs repo name> · Sections: <sections, or "whole document"> · **Record:** `.flow-kit/<ID>-<slug>/`
**Project BDD:** <[`<path>`](<link>) @ `<pinned short SHA>` · Sections: <sections or "whole document">

**Design doc status:** <TDD: up to date / outdated / not checked on <branch>; project BDD: up to date / outdated / not checked on <branch>>

### Summary

<Two or three sentences: what changes for the user, and the core of the technical approach.>

### Acceptance criteria

- **AC-1** <criterion, verbatim>
- **AC-2** <criterion, verbatim>

### Approach

- <key decision, tied to the TDD section it follows>

### Deviations from the design docs

- <what differs>: <why> · <impact>

### AC coverage

| AC | Change | Unit tests |
| --- | --- | --- |
| AC-1 | <short> | `<test name>` |

### Developer testing (DT)

<n> cases on <devices>: <n> passed, <n> not passed.

| AC | Cases | Result |
| --- | --- | --- |
| AC-1 | 3 | All passed |

### Self-review

Personas: <list> · Fixed: <n> · Open Minor/Nit: <n>

- Won't fix: <finding, file:line>: <reason>

### Developer sign-offs

Clarifications, plan, steps: approved by <name> (<dates>, <chat or terminal>) · Code approved: <S001, S002, ..., R-01, ...> · Notes: <approval notes, or "none">

### Reviewer focus

- `<path>`: <why it deserves a close look>

_Prepared with flow-kit /flow-pr._
