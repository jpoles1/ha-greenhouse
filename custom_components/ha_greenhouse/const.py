"""Integration constants. There are no device IDs or credentials in this module."""

DOMAIN = "ha_greenhouse"
VERSION = "0.3.0"
PANEL_PATH = "ha-greenhouse-control"
PLATFORMS = ["sensor", "binary_sensor", "switch", "select", "number", "time"]
SCHEDULE_MODES = ("Always", "Light period", "Dark period", "Time window")

# Simple on/off devices driven only by a base schedule and a run/rest cycle.
# Each entry gets its own settings section, entity role, native switch/select
# and control loop. To add one, also describe it in PERIODIC in panel.js and
# label its role in strings.json and translations/en.json.
# ``keep_running`` devices are left on, never off, when control is released.
PERIODIC = {
    "aeration": {
        "name": "Aeration", "domains": ("switch", "fan"), "keep_running": True,
        "defaults": {"enabled": False, "mode": "Always", "start": "06:00", "end": "22:00",
                     "on_minutes": 15, "off_minutes": 0},
    },
}
KEEP_RUNNING = tuple(role for role, spec in PERIODIC.items() if spec["keep_running"])
CHANNELS = ("light", "heater", "exhaust", "circulation", *PERIODIC, "humidifier", "pump")
METRICS = ("temperature", "humidity", "co2", "outside_temperature", "outside_humidity", "soil_moisture", "power", "energy")
SENSOR_ROLES = METRICS + ("vpd", "outside_vpd", "reservoir_empty", "leak", "camera")

DEFAULTS = {
    "display_units": "Imperial",
    "additional_cameras": [],
    "enabled": False,
    "entities": {key: "" for key in CHANNELS + SENSOR_ROLES},
    "light": {"enabled": False, "start": "06:00", "hours": 16.0, "preset": "16/8"},
    "climate": {
        "enabled": False,
        "profile": "Auto",
        "day": {"heat": 20.0, "cool": 28.0, "rh_low": 45.0, "rh_high": 75.0},
        "night": {"heat": 16.0, "cool": 26.0, "rh_low": 40.0, "rh_high": 75.0},
        "temperature_hysteresis": 0.5,
        "humidity_hysteresis": 3.0,
        "min_cycle_seconds": 60,
        "ventilate_co2_above": 0,
    },
    "circulation": {
        "enabled": False,
        "mode": "Light period",
        "start": "06:00", "end": "22:00",
        "on_minutes": 15, "off_minutes": 0,
        "humidity_above": None, "temperature_above": None,
        "with_heater": True, "with_humidifier": True,
    },
    **{role: dict(spec["defaults"]) for role, spec in PERIODIC.items()},
    "irrigation": {
        "enabled": False, "start": "08:00", "end": "18:00",
        "interval_minutes": 360, "seconds": 10, "max_run_seconds": 30,
        "max_daily_seconds": 120, "soil_target": 35.0, "require_reservoir": True,
    },
    "alerts": {
        "enabled": False, "delay_seconds": 300, "repeat_minutes": 30,
        "vpd_low": 0.4, "vpd_high": 1.6, "temperature_low": 7.0,
        "temperature_high": 35.0, "co2_high": 2000,
        "notify_action": "", "recovery": True,
    },
    "sensor_max_age_seconds": 300,
}


def role_domains(role: str) -> tuple[str, ...]:
    """Entity domains that may be assigned to a control or sensor role."""
    if role in PERIODIC:
        return PERIODIC[role]["domains"]
    if role == "light":
        return ("switch", "light")
    if role in ("exhaust", "circulation"):
        return ("switch", "fan")
    if role in CHANNELS:
        return ("switch",)
    if role in ("leak", "reservoir_empty"):
        return ("binary_sensor",)
    return ("camera",) if role == "camera" else ("sensor",)
