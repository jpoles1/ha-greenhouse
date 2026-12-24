# HA Greenhouse

One Home Assistant custom integration for a greenhouse: monitoring, photoperiod scheduling, climate control, irrigation, notifications, and a dedicated sidebar interface. The frontend ships **inside the integration** and is installed/updated with it. No dashboard YAML, separate helper package, manually registered resource, Scheduler, Mushroom, or ApexCharts is required.

**Pre-release 0.2.0.** Functional testing on a real Home Assistant installation is pending. See [validation](docs/VALIDATION.md). Install through HACS as a custom repository: `jpoles1/ha-greenhouse` (Integration category). It is not listed in the default catalog.

## Features

- An automatically registered **HA Greenhouse** sidebar panel at `/ha-greenhouse-control`, with Overview, Lighting, Climate, Irrigation, Aeration, History, Settings, and Activity pages.
- Temperature/RH/CO₂ gauges; calculated air VPD, dew point, absolute humidity; greenhouse/outdoor comparisons; configurable camera views; interactive history charts.
- Editable daily photoperiod with draggable and keyboard-accessible handles, duration presets, overnight intervals, and 0/24-hour schedules.
- Day/night heating, ventilation and humidification profiles; hysteresis, minimum switching intervals, and controller interlocks.
- Circulation fan scheduling (always, light/dark period or time window) with run/rest cycling and humidity, temperature and heater/humidifier boosts.
- Air pump scheduling for deep water culture, with run/rest cycling, that leaves the pump running when control stops.
- Humidity-driven ventilation only when outside air has lower vapor pressure and the greenhouse is warm enough; temperature-driven cooling does not depend on outside humidity. Optional CO₂-driven ventilation is opt-in.
- Scheduled irrigation pulses, optional percentage soil-moisture target, reservoir-empty/leak interlocks, maximum pulse length, daily reserved-time budget, restart recovery, and a separate deadline task.
- Timed manual overrides, an explicit Stop all command, device feedback, controller activity, and HA-native sensors/switches/setpoints grouped under one device per greenhouse.
- Sustained-condition notifications, per-issue delivery cooldown, acknowledgement until recovery, one-hour snooze, and an optional Companion app notification action.
- Local configuration and state persistence. No passwords, access tokens, cloud service, or external JS/font dependencies.

## Installation after publishing

1. Add your chosen GitHub repository to HACS as a custom **Integration** repository (or the integration category in HA Marketplace).
2. Download **HA Greenhouse** and restart HA.
3. Add **HA Greenhouse** under **Settings → Devices & services → Add integration**.
4. Choose the existing greenhouse temperature/RH sensors and optionally CO₂, outside sensors, and the grow-light switch.
5. Open **HA Greenhouse** in the sidebar. Select any additional equipment under **Settings** and save.
6. Set photoperiod, day/night targets, irrigation limits, and notification preferences in the panel. Review device feedback before individually enabling controllers and then Automatic control.

For local testing before GitHub publication, copy `custom_components/ha_greenhouse/` to the same directory inside HA's configuration folder, restart, and add the integration. This is a temporary development install; routine installation/updates are managed through HACS after publication.

The integration's interface and commands are admin-only. HA-native entities use HA's normal entity permissions. Setup and all automatic controller/notification toggles start disabled. Existing externally controlled outputs are not adopted merely by mapping them.

## Controllers and supported devices

| Role | Supported entity | Behavior |
|---|---|---|
| Light | `switch`, `light` | On/off photoperiod and timed overrides |
| Heater | `switch` | Heating target and hysteresis |
| Exhaust | `switch`, `fan` | On/off cooling, drying, optional CO₂ ventilation |
| Circulation | `switch`, `fan` | Schedule, run/rest cycle and automatic boosts |
| Air pump (aeration) | `switch`, `fan` | Schedule and run/rest cycle; left on when control stops |
| Humidifier | `switch` | RH target band and hysteresis |
| Irrigation pump | `switch` | Bounded watering pulses only |
| Temperature / outside temperature | `sensor`, °C or °F | Converted internally to °C |
| Humidity / outside humidity | `sensor`, % | Range checked |
| CO₂ | `sensor`, ppm | Monitoring and optional exhaust threshold |
| Soil moisture | `sensor`, % | Calibrated percentage; raw ADC/voltage is rejected |
| Reservoir empty / leak | `binary_sensor` | **On means empty/leak**; unavailable blocks watering |
| Camera | `camera` | HA-provided snapshot URL |
| Power / daily energy | `sensor` | Optional display sources; not used for control |

Thermostat (`climate`), native humidifier devices, variable fan speed, dimming/ramping, CO₂ injection, multiple independently scheduled lighting zones, PPFD/DLI, nutrient dosing, and multi-pump irrigation are not implemented in 0.1.0. Multiple greenhouse entries share the same sidebar selector; each has its own settings, storage, device and controllers. Assigning the same actuator to multiple greenhouse entries is rejected.

The tab content scrolls within the viewport while navigation and the bottom Save/Discard bar stay visible. Drafts survive navigation and incoming state updates. Drag the photoperiod ON/OFF edges to resize, or its middle grip to move both boundaries while preserving duration. Arrow keys move 15 minutes; Shift+Arrow moves an hour.

## Light and manual modes

- Automatic control and Light schedule must both be on for scheduled lighting.
- A photoperiod starts inclusively and ends exclusively. Presets change the duration, preserving the chosen start time.
- Schedules follow HA local wall time, including DST changes. A DST transition can change actual runtime by an hour; it does not change the configured interval.
- Explicit timed overrides work while automatic control is paused. They are persisted with absolute deadlines. Heater overrides are limited to an hour; other non-pump overrides to 24 hours.
- Auto cancels the channel's override. If automatic control is paused, an integration-owned output is released to off (the air pump is released to on); externally owned outputs are left alone.
- **Stop all** pauses automatic control, clears overrides, ends watering, and sends off commands to all mapped actuators. It is a software stop request: always check actual device feedback.

## Climate behavior

Choose **Imperial** or **Metric** in Settings → Dashboard preferences. Imperial is the default: temperatures and setpoints use °F, and absolute humidity uses grains/ft³. Metric uses °C and g/m³. Temperature hysteresis converts as a difference (without a 32-degree offset). VPD remains in kPa in both systems. Controller targets are stored internally in Celsius, so changing display units never changes their physical meaning. Native HA entities follow HA’s own unit settings.

The default day profile is 20°C heat / 28°C cool / 45–75% RH; night is 16°C heat / 26°C cool / 40–75% RH. These are editable starting points, not crop-specific recommendations. Automatic profile selection follows the configured photoperiod even if the light schedule is not enabled. Set a fixed Day or Night profile when desired.

Heating turns on below target minus hysteresis, and off at target. Cooling turns on at the upper threshold and off below threshold minus hysteresis. RH control uses an analogous dead band. The controller avoids heating/humidifying against an active exhaust request. Fresh temperature and RH are required for climate output; missing/stale data issues off requests immediately, bypassing switching limits. Optional outside readings are required for humidity-driven drying but not for high-temperature cooling.

Analog freshness uses HA's last-reported time, not merely last-changed. Binary interlocks frequently report only on changes, so their health relies on HA availability; configure their source devices to expose loss of communication correctly.

## Aeration

Assign an air pump under **Settings**, then set it up on the **Aeration** page. Both Automatic control and Aeration control must be on. The default is continuous air; add a rest time to cycle the pump, or limit it to the light period, dark period or a time window. Times are in whole minutes of HA local time, and cycles restart at the start of each scheduled period (midnight for Always). Aeration does not depend on any sensor or on the climate switching interval.

Submerged roots need oxygen, so whenever the integration lets go of the air pump it leaves it **on**, even if it was resting: when automatic or aeration control is paused, a manual override ends while paused, the pump is unassigned, the integration reloads or unloads, or Home Assistant shuts down normally. If the pump is unavailable at that moment, the request is retried. Once released, the integration does not touch the pump until it is controlled again.

The pump turns off when the schedule calls for it, for a timed manual Off, or for **Stop all**. After Stop all it stays off until you turn it or automatic control back on. Assigning a different device turns the previous one off.

**A crash, power cut or lost connection during a rest leaves the pump off until HA recovers.** For protection against that, run the pump continuously, and use a plug or relay that defaults to on after a power loss. Routine schedule switching is not listed in Activity; failures and manual actions are.

## Irrigation limits

Automatic watering needs both Automatic control and Automatic watering enabled. A mapped pump alone never enables watering.

The default window is 08:00–18:00, interval 360 minutes, pulse 10 seconds, maximum pulse 30 seconds, and daily reserved budget 120 seconds. A reservoir-empty sensor is required by default. You can explicitly disable that requirement for setups without a sensor. If a leak or reservoir sensor is mapped, it must be available and off. A mapped soil sensor must be available, in %, and below its target.

One pulse is allowed per interval bucket in the daily window; the last bucket is persisted. Overnight windows are supported. The same local bucket during a DST fallback is not watered twice. Equal start/end times means a full-day window. On recovery after downtime, the current unwatered bucket may run if enabled and interlocks are healthy; missed buckets are not replayed.

The requested runtime is reserved from the budget **before** pump activation, even if the pulse is interrupted or the start fails. This conservative accounting prevents repeated retries from consuming unlimited water. Budget resets at local midnight. Watering settings changes stop an active run before applying new limits. An interrupted pulse is stopped on recovery and never resumed.

The pump deadline task sends its off request independently of the general controller lock so a slow heater/fan command cannot queue the stop. Device calls have a five-second application timeout. **HA cannot enforce an off deadline while its host, network, integration, or relay is unavailable. Use a relay/pump with a local automatic shutoff for unattended watering.** This is a concrete limit of software control, not a hardware safety guarantee.

## Notifications

Monitoring thresholds, issue duration, and repeat interval are configured in Settings. Alerts remain visible even when delivery is disabled/snoozed. Acknowledgement suppresses that issue's delivery until it clears. Mobile actions must be `notify.mobile_app_*`; otherwise notifications stay in HA. Recovery creates a controller activity event and clears the integration's persistent notification when all issues recover; phone trays are not automatically cleared.

CO₂ thresholds are plant-monitoring settings, not life-safety alarms. Actuator service success means a request was accepted, not proof that the load is physically operating. Unavailable devices and failed commands are surfaced in the panel.

## History and camera

Charts use authenticated HA History/Recorder requests, at most once a minute for the selected metric/range. VPD can be reconstructed from recorded temperature and humidity when those inputs are available; other missing Recorder data cannot be recreated. Charts use raw retained history, not long-term statistics; the 7-day view needs seven days retained. Temperature history converts source units to the selected dashboard units. Summaries are labeled sample averages; light on/off durations are time-weighted from reported state history.

Select existing Greenhouse VPD / Outside VPD sensors in Settings to use their readings and retained history. A selected source is authoritative; an unavailable, stale or invalid source is shown as unavailable. Leave either VPD assignment blank to calculate its current value from temperature/RH and reconstruct history from those recorded inputs. Historical estimates align the most recent reported inputs at each timestamp, convert temperature units, and preserve unavailable/invalid-input gaps. Calculated history is labeled and does not create or rewrite Recorder entries. Older coverage is limited by retained temperature/RH history. In Settings, select the first camera under Device & sensor assignments, then use Additional cameras to add more. Save your changes and open Overview. The panel uses Home Assistant's live picture-entity card when its dashboard helpers are loaded; otherwise it shows a periodically refreshed camera snapshot. Open a Home Assistant dashboard first to load those helpers, or use Open camera to access Home Assistant's camera dialog. Live playback also depends on the camera and Home Assistant stream support. Existing single-camera assignments remain in place.

## Existing automation conflicts

Before enabling automatic control, disable other schedules and automations controlling the same equipment. Existing dashboards, ESPHome devices and unrelated automations are preserved. Verify the replacement before removing previous dashboard cards or helper entities.

## Development and tests

```sh
python -m unittest discover -s tests -v
python -m compileall -q custom_components
node --check custom_components/ha_greenhouse/frontend/panel.js
python tools/build_preview.py
node tools/browser_check.cjs
node tools/browser_check.cjs mobile
```

Python tests use only the standard library. Runtime tests use fake HA transport/storage/event objects, exercising the real runtime; they are not a running HA server. Browser checks use the actual bundled panel with clearly labeled simulated backend responses. Chrome is required for the browser checks; set `BROWSER` if it is not in the default location. Open `docs/preview.html` for the offline interactive preview.

GitHub CI includes a separate real-HA import/API compatibility job and publication checks after repository metadata is prepared. Those jobs have not run locally. See `docs/VALIDATION.md` for the exact verification performed and remaining limitations.

## Release preparation

After choosing a GitHub destination:

```sh
python tools/prepare_release.py YOUR_GITHUB_OWNER YOUR_REPOSITORY --version 0.1.0
python tools/check_repository.py --release
```

This fills the real documentation/issue tracker URLs and code owner, and updates version/cache keys. It does not create a repository, add a remote, push code, publish a release, or submit to the HACS default catalog. Review and commit those metadata changes before pushing. A public GitHub custom repository is the simplest HACS distribution path; private-repository support depends on the user's HACS/Marketplace version and access configuration.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). All runtime files, including frontend assets, are inside `custom_components/ha_greenhouse/`, as required for a single HACS integration repository. Settings live in the config entry's options; bounded operational state lives in HA's storage managed by `Store`. No secrets are served as static files.
