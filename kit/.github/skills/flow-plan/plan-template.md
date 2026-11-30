# Plan: <ID> · <feature title>

TDD: `<path in the design-docs repo>` @ `<pinned short SHA>` in <design-docs repo name> · Sections: <sections, or "whole document">
BDD: <project-configured Basic Design Document path @ pinned short SHA>

## Summary

<Two or three sentences: what changes for the user, and the core of the technical approach.>

## Scope

- In scope: <...>
- Out of scope: <...>

## AC coverage

| AC | Change that satisfies it | Files | How it is tested |
| --- | --- | --- | --- |
| AC-1 | <...> | <...> | Unit: <test class>; DT: <focus> |

## Approach

<Key design decisions, each tied to the TDD section it follows. Mention the existing patterns you extend.>

## Files to change

| File | Change |
| --- | --- |
| <path> | <one line> |
| <path> (new) | <one line> |

## Data, API and UI changes

- Data / persistence: <... or "None">
- API calls: <... or "None">
- UI and navigation: <... or "None">
- Strings, analytics, feature flags: <... or "None">

## Deviations from the design docs

| What differs | Why | Impact |
| --- | --- | --- |
| <... or write "None" instead of the table> | | |

## Test approach

- Unit tests: <classes under test; each test named after its AC>
- DT focus: <behaviours and mobile conditions most at risk: offline, permissions, rotation, ...>

## Risks

- <risk> → <mitigation>

## Open questions

- <question, or "None">
