# Changelog

## Unreleased

- Replace device/sensor dropdowns in Settings with searchable entity pickers: type-ahead by friendly name, entity ID, area or device; keyboard navigation; live state; clear button. The camera list uses the same picker.
- Add a dedicated circulation fan controller (Climate tab): Always / Light period / Dark period / Time window schedules, run/rest duty cycling, humidity and temperature boosts, and air mixing while the heater or humidifier runs, with a 24-hour schedule preview. Adds native `Circulation control` switch and `Circulation mode` select entities.
- Add an Aeration page and air pump role for deep water culture: the same schedules and run/rest cycling as circulation, continuous by default, with a warning when the schedule leaves long gaps. The pump is left on, not off, when control is paused or unloaded or Home Assistant shuts down. Adds native `Aeration control` switch and `Aeration mode` select entities.
- Circulation now runs independently of climate control and keeps its schedule when climate sensors are stale. The old `climate.circulation` setting (Off/Day/Always) is migrated automatically.
- Move the camera view to the top of the Overview.

## 0.3.0

- Show one or more configured cameras with Home Assistant live view when available and snapshot fallback.

## 0.2.0

- Add persisted Imperial/Metric dashboard units, defaulting to Imperial, with converted temperature inputs, charts, dew point, absolute humidity and notification temperatures.
- Use selected VPD sensors for live monitoring and history; calculate live values and reconstruct history from recorded temperature/RH when no VPD source is mapped.
- Keep a prominent Save/Discard bar visible outside the scrolling tab body.
- Resize photoperiod edges or move the full interval with a middle grip; support keyboard controls, overnight and zero/full-day boundaries.


## 0.1.1

- Restore the official persistent_notification dependency and notification calls after the branding rename.
- Validate the exact Home Assistant dependency list during repository checks.

## 0.1.0 — local pre-release

- Introduce one integration that bundles its Python controllers and sidebar UI.
- Add configuration/option flows, persistent settings and operational recovery.
- Add monitoring/psychrometrics, photoperiods, day/night relay climate control,
  bounded irrigation, manual overrides, notifications and activity.
- Add native entities and admin-only WebSocket interfaces.
- Add dependency-free backend tests, simulated browser checks and CI scaffolding.
- Leave GitHub publication metadata pending the user's chosen repository.
