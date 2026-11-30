# Steps: <ID> · <task title>

Tick a step only through `flow.py done <step ID>`.

- [ ] S001 <Short imperative outcome>
      AC: <AC-1: behavior covered; partial or complete, or none for a shared prerequisite>
      files: <repo-relative path>, <repo-relative test path>
      depends: none
      done when: <observable outcome and named tests or checks, including relevant edge cases>

- [ ] S002 <Short imperative outcome>
      AC: <AC-1: remaining behavior and where the full AC is verified>
      files: <repo-relative path>, <repo-relative test path>
      depends: S001
      done when: <observable outcome and named tests or checks, including relevant edge cases>
