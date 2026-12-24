# Unified integration architecture

The integration is the owner of the interface and controller. It does not require an assortment of Lovelace cards, independently configured helpers, template YAML, scripts, Node-RED flows, or Scheduler entries.

| Module | Responsibility |
|---|---|
| `config_flow.py` | Initial entity selection and native HA options entry point |
| `engine.py` | Pure, deterministic validation, psychrometrics, schedule/slot calculation, climate decisions and interlocks |
| `runtime.py` | State acquisition, output ownership, service calls, persistence, timers, overrides and delivery |
| `websocket.py` | Admin-only status subscription and validated commands |
| `frontend/panel.js`, `styles.css` | Automatically installed interface, charts, editing and source assignment |
| Entity platforms | HA-native sensors, binary sensors, switches, numbers, time and selectors on the greenhouse's integration device |
| `__init__.py` | Config-entry lifecycle, frontend asset serving and sidebar registration |

## Persistence and ownership

HA config-entry options are the canonical settings. A panel save validates a complete merged configuration before applying it. The native entity controls and options flow use the same configuration method; they are alternative interfaces to one controller, not separate automation systems.

Operational state uses a versioned per-entry `Store`: owned output identities, override deadlines, watering deadline/budget/last slot, last switching times, alert acknowledgement/snooze/cooldowns, and a bounded activity log. Pump deadline/budget and output ownership are persisted before activation. Commands and general control decisions are serialized with a lock. Source updates are coalesced; a 15-second reconciliation interval also handles static readings and clock boundaries.

The controller distinguishes mapped devices from owned outputs. It leaves externally on devices alone when the integration is merely monitoring. Enabling control or explicitly issuing an override authorizes control of that channel. Pausing releases owned channels to off (keep-running devices to on, see below); the explicit Stop all command requests off for every mapped actuator. Failed or unconfirmed stops retain ownership so reconciliation/recovery can retry. Remapping an owned output first stops the old entity and fails if that cannot be confirmed.

## Periodic devices

`PERIODIC` in `const.py` is a registry of on/off devices driven only by a base schedule and a run/rest cycle. Aeration is the first entry. The registry supplies the role, allowed domains, default settings, validation, control loop and native switch/select. Adding another device takes one registry entry, a matching `PERIODIC` entry in `panel.js` (its page and wording), and a role label in `strings.json` and `translations/en.json`. Circulation shares the same schedule functions and panel editor but keeps its own climate boosts.

Devices with `keep_running` are released to on instead of off. Ownership alone cannot express this because a resting device is off and therefore not owned, so the runtime also persists a `held` map of the devices it controls. A held device leaves that map only once it is confirmed on, or on Stop all, which clears the map so failed stops are retried as off. An unexpired manual Off is respected on unload. Home Assistant shutdown uses a shutdown job, which runs before integrations disconnect. A storage failure does not block these devices from turning on.

## Irrigation deadline path

Watering uses a separate task. At its deadline it requests off independently of the general lock, then finalizes state under the lock. The deadline has a pulse identity so a stale task cannot stop a later pulse. Recovery always ends an interrupted pulse; it does not resume remaining duration. Software cannot enforce a relay's physical deadline when HA/transport is unavailable.

## Frontend security

Only generic versioned JS/CSS are served statically. Settings, mapped entities, telemetry and activity are delivered through HA's authenticated WebSocket API. The sidebar and every custom WebSocket handler require an administrator. The panel uses the current HA session and does not ask for or store a long-lived token. Source entity IDs and notification actions are constrained by role; arbitrary service names, code execution, file access and shell commands are not exposed.

## Future extension boundaries

The relay-based engine can later be extended with proper thermostat/humidifier adapters, fan percentages, multiple lighting/irrigation zones, PPFD/DLI, and calibration profiles without changing how the user installs the integration. These are outside 0.1.0, and the UI does not claim to control unsupported hardware types.
