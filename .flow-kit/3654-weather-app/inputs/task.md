# Azure DevOps task

<!-- Paste the assigned task below: its title, description, completion criteria and the
     relevant acceptance criteria of its parent story.
     /flow-start numbers the criteria AC-1, AC-2, ... That is the only edit the AI makes here. -->

US-01 — View current weather

As a user, I want to see the current weather for the configured city, so that I can quickly understand the conditions there.

Initial product assumption: London remains the default configured city because it is the only city currently hard-coded in the activity. Editable city search, device-location weather, voice input, forecasts, saved cities, and news are not included in this story. 2 8

4. Acceptance criteria
AC-01 — Loading feedback
Given the weather screen is opened and a request is being made, when weather data is not yet available, then the screen displays a loading indicator and does not present stale or fabricated values as the current result.

AC-02 — Successful current-weather display
Given the API returns a valid current-weather response for the configured city, when the response is received, then the screen displays the returned city name, current temperature, and weather condition; it also displays feels-like temperature, humidity, and wind when those fields are present.

AC-03 — Units and formatting
Given the app requests metric units, when values are rendered, then temperature is labeled in °C, humidity in %, and wind speed in m/s, with values formatted consistently. The API’s units=metric contract uses Celsius for temperature and meters per second for wind speed. 9

AC-04 — Missing optional fields
Given a valid response omits an optional metric, when the screen is rendered, then the app omits that metric or displays a neutral unavailable marker; it does not crash or display an invented value. OpenWeather documents that some response fields may be absent when they are not available for the measurement. 9

AC-05 — Recoverable request failure
Given the request fails because of connectivity, a server response, invalid credentials, or an unreadable response, when the failure is received, then the app leaves the screen usable, shows a concise user-facing error, and provides a retry action. It does not crash or expose a stack trace or API credential.

AC-06 — Retry behavior
Given an error state is visible, when the user taps Retry, then the app requests the configured city again, returns to the loading state, and renders the latest success or error state.

AC-07 — Credential handling
Given the app is built or a request is made, when the API credential is unavailable or invalid, then the app presents a configuration/authentication error without embedding a real key in source control or displaying the key to the user. The provider requires an API key (appid) for this endpoint. 2 9

AC-08 — UI state integrity
Given the activity or screen is recreated while a request is in progress, when it becomes active again, then the request and state are managed through the lifecycle-aware ViewModel path rather than an unmanaged global coroutine, and the UI renders the current ViewModel state.
