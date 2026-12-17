# Changelog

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
