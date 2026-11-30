---
applyTo: "**/*.kt,**/*.kts"
---

# Kotlin rules

Neighbouring files are the first reference. Where they disagree with this list, follow the existing code and mention it.

- Follow the Kotlin coding conventions. Prefer `val`, immutable collections and `data class` for models.
- No `!!` in production code. Handle nulls with `?.`, `?:` and early returns. Tests may use `!!`.
- Coroutines: launch in `viewModelScope` or `lifecycleScope`, never `GlobalScope`. Inject dispatchers; suspend functions must be main-safe.
- Collect flows in UI with `collectAsStateWithLifecycle()` (Compose) or `repeatOnLifecycle` (Views).
- Model UI state as an immutable data class or sealed interface exposed as `StateFlow`; handle it with exhaustive `when`.
- Compose: hoist state; `remember` / `rememberSaveable` correctly; side effects only in `LaunchedEffect` / `DisposableEffect` with the right keys; stable keys in lazy lists.
- Survive rotation and process death: keep important state in `SavedStateHandle`. Never hold an Activity, Fragment or View in a view model or singleton.
- Use the project's DI (<FILL Hilt | Koin>) for dependencies; no manual singletons.
- User-facing text goes in `strings.xml`. Give icon-only controls a `contentDescription`.
- Use the project logger (<FILL Timber | ...>), never `println`. Never log personal data or tokens.
- Store tokens and personal data with EncryptedSharedPreferences or the Keystore, never in plain SharedPreferences.
- Guard APIs above minSdk with `Build.VERSION.SDK_INT` checks.
