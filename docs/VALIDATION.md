# Validation record

Pre-release 0.2.0, checked December 17, 2026.

## Completed locally

- 64 Python standard-library tests passed against the real decision engine and runtime with simulated HA services, state, persistence and clock. Coverage includes formulas and temperature units, daily/overnight schedules, DST watering buckets, hysteresis, sensor freshness, interlocks, switching limits, bounded irrigation, restart recovery, command failures, unavailable outputs, persistence failures, alert recovery and concurrent pump deadlines.
- 39 browser assertions passed at each of 1440px desktop and 390px mobile widths. Both reports contained zero JavaScript exceptions and no horizontal overflow. Checks use the actual bundled panel and CSS with a clearly labeled simulated backend, exercising navigation, charts, scheduling, presets, configuration edits and validation, manual commands, irrigation, power/energy, activity and offline controls.
- Python compilation, JavaScript syntax, JSON parsing, repository structure and WebSocket administrator-guard checks passed.
- The offline preview was rebuilt from the current bundled frontend. No live Home Assistant services are called by the preview or tests.

Commands are documented in the README. Browser reports and screenshots are generated in ignored `dist/`; they are not runtime assets.

## Remaining before enabling on real equipment

Version 0.1.1 was installed through HACS and its live panel, source metrics and history were observed on Home Assistant Core 2026.12.2. Version 0.2.0 has been verified locally with simulated transport and browsers; deployment of that update remains pending. Home Assistant and its dependencies are unavailable in the local development environment. A live config flow, entity lifecycle, panel registration, authenticated WebSocket subscriptions, Recorder history, notification delivery and real-device feedback have **not** been exhaustively verified with real devices. The CI workflow includes real-HA imports/API checks against the declared minimum and current HA releases; those checks have not run yet and are not a substitute for a functional HA test installation.

Install first into a test HA instance, map simulated switches and sensors, and verify setup, reload, uninstall and restart behaviour. Then validate with the actual HA version and devices while all automatic controllers remain disabled. Check each output and interlock individually before enabling unattended control. Software cannot switch a device off during a host/network/relay outage; irrigation requires an independent local shutoff for unattended use.

Publication metadata targets `jpoles1/ha-greenhouse`. The public repository is prepared separately with a clean initial history under the HA Greenhouse name. Live HA installation and functional validation remain pending.
