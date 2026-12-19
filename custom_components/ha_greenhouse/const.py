"""Integration constants. There are no device IDs or credentials in this module."""

DOMAIN = "ha_greenhouse"
VERSION = "0.3.0"
PANEL_PATH = "ha-greenhouse-control"
PLATFORMS = ["sensor", "binary_sensor", "switch", "select", "number", "time"]
CHANNELS = ("light", "heater", "exhaust", "circulation", "humidifier", "pump")
METRICS = ("temperature", "humidity", "co2", "outside_temperature", "outside_humidity", "soil_moisture", "power", "energy")
CIRCULATION_MODES = ("Always", "Light period", "Dark period", "Time window")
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
