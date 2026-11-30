---
applyTo: "**/*.swift"
---

# Swift rules

Neighbouring files are the first reference. Where they disagree with this list, follow the existing code and mention it.

- Follow the Swift API Design Guidelines for naming. Types `UpperCamelCase`, everything else `lowerCamelCase`.
- Prefer `struct` and `enum`; use `final class` when a class is not meant to be subclassed.
- Use async/await. Mark code that updates UI with `@MainActor`. Never block the main thread with network, disk or heavy work.
- No force unwrap (`!`), `try!` or `as!` in production code. Use `guard let` for early exit. Tests may force unwrap.
- Capture `[weak self]` in escaping closures stored by long-lived objects.
- Inject dependencies through initialisers. Put services behind protocols so tests can fake them.
- SwiftUI: `@State` for view-local state, `@StateObject` or `@Observable` for models the view owns, bindings or `@ObservedObject` for models passed in. No side effects in `body`; start work with `.task`.
- User-facing text goes through localisation (`String(localized:)` or `Localizable.strings`); never hard-code it.
- Give icon-only controls an `accessibilityLabel`. Layouts must work with the largest Dynamic Type size.
- Use the project logger (<FILL logger name>), never `print`. Never log personal data or tokens.
- Store tokens and personal data in the Keychain, never in `UserDefaults`.
- Guard APIs newer than the minimum iOS version with `if #available`.
