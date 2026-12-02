# Clarifications

- Task 3654's separate title, description and completion criteria were not provided. The developer asked to proceed using the supplied US-01 story and AC-01 through AC-08. Are all eight story criteria in scope for this task, and are there any additional task-specific completion criteria?
- The pinned file selected as the TDD contains the Basic Design Document, identical to the pinned BDD. Which technical design document should be used? Merge it to the design branch and update the pin if necessary.
- AC-02 requires a weather condition on success, while BDD section 7 says to omit it when unavailable. Should a response without a condition be shown as partial success or treated as an error?
- AC-03 requires consistent formatting but does not specify precision. What rounding and decimal precision should temperature and wind use?
- AC-04 and BDD section 6.3 allow either hiding absent optional metrics or showing an unavailable marker. Which consistent treatment should be used?
- AC-05 through AC-07 require Retry even when credentials are missing or invalid. Should Retry remain available in those cases, despite the user not being able to fix the credential in the app?
- The current working repository is the flow-kit source checkout, and no Android Gradle project was identified here. Is this the intended repository for task 3654, or should the work be performed in a separate Android app repository?

## Known issues that may apply

The updated known-issues file marks these as active sample risks, not recorded incidents. Confirm or reject each for this task; recheck when the planned files are known.

- KI-ANDROID-0001: GlobalScope requests can outlive the screen (AC-08).
- KI-ANDROID-0002: A real API key could be committed (AC-07).
- KI-ANDROID-0003: Logs or errors could expose credentials (AC-05, AC-07).
- KI-ANDROID-0004: Missing metric units could produce incorrect values (AC-03).
- KI-ANDROID-0005: Missing optional fields could crash mapping (AC-04).
- KI-ANDROID-0006: An empty weather list could crash mapping (AC-02, AC-04); its optional-condition rule also needs the AC-02 clarification above.
- KI-ANDROID-0007: Network or parsing exceptions could crash the screen (AC-05).
- KI-ANDROID-0008: HTTP errors or missing required data could be treated as success (AC-05, AC-07).
- KI-ANDROID-0009: Unbounded network waits could leave loading indefinitely (AC-01, AC-05).
- KI-ANDROID-0010: Rapid retries could cause overlapping requests (AC-06).
- KI-ANDROID-0011: Rotation could reload weather or lose state (AC-08).
- KI-ANDROID-0012: R8 could break release response parsing if DTOs or release configuration change.
- KI-ANDROID-0013: Missing Internet permission or a cleartext URL could block requests (AC-02).
- KI-ANDROID-0014: Inconsistent or locale-inappropriate formatting could affect units and values (AC-03).
- KI-ANDROID-0015: Loading and Retry could be inaccessible with TalkBack or large text.
