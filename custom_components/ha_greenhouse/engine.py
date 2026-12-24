"""Pure control logic, unit conversion and validation, independent of HA.

Temperatures inside the controller are always Celsius. All deadlines/budgets use
UTC timestamps; photoperiod/window boundaries use the supplied local wall clock.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math
import re
from typing import Any

from .const import CHANNELS, DEFAULTS, KEEP_RUNNING, PERIODIC, SCHEDULE_MODES, role_domains


def merge(base: dict, patch: dict) -> dict:
    result = deepcopy(base)
    for key, value in patch.items():
        if key not in result:
            raise ValueError(f"Unknown setting: {key}")
        if isinstance(result[key], dict):
            if not isinstance(value, dict):
                raise ValueError(f"{key} must be an object")
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def _number(value: Any, low: float, high: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number from {low} to {high}")
    return float(value)


def minute_of_day(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Times must be HH:MM in 24-hour format")
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def migrate(patch: dict) -> dict:
    """Upgrade settings saved by earlier versions without mutating the input.

    0.3.0 and earlier stored circulation as ``climate.circulation`` (Off/Day/
    Always) and only ran it while climate control was enabled.
    """
    climate = patch.get("climate")
    if not isinstance(climate, dict) or "circulation" not in climate:
        return patch
    patch = {**patch, "climate": {k: v for k, v in climate.items() if k != "circulation"}}
    old = climate["circulation"]
    if "circulation" not in patch and old in ("Off", "Day", "Always"):
        patch["circulation"] = {"enabled": old != "Off" and climate.get("enabled") is True,
                                "mode": "Always" if old == "Always" else "Light period"}
    return patch


def _optional_number(value: Any, low: float, high: float, name: str) -> float | None:
    return None if value is None else _number(value, low, high, name)


def _validate_schedule(schedule: dict, name: str) -> None:
    if schedule["mode"] not in SCHEDULE_MODES:
        raise ValueError(f"Unknown {name.lower()} mode")
    minute_of_day(schedule["start"]); minute_of_day(schedule["end"])
    _number(schedule["on_minutes"], 1, 1440, f"{name} run time")
    _number(schedule["off_minutes"], 0, 1440, f"{name} rest time")


def validate(patch: dict, base: dict | None = None) -> dict:
    """Reject bad inputs before any configuration or device state is changed."""
    if not isinstance(patch, dict):
        raise ValueError("Settings must be an object")
    s = merge(DEFAULTS if base is None else base, migrate(patch))
    if s["display_units"] not in ("Imperial", "Metric"):
        raise ValueError("Dashboard units must be Imperial or Metric")
    for obj, key in [(s, "enabled"), (s["light"], "enabled"), (s["climate"], "enabled"),
                     (s["irrigation"], "enabled"), (s["irrigation"], "require_reservoir"),
                     (s["alerts"], "enabled"), (s["alerts"], "recovery"), (s["circulation"], "enabled"),
                     (s["circulation"], "with_heater"), (s["circulation"], "with_humidifier"),
                     *((s[role], "enabled") for role in PERIODIC)]:
        if not isinstance(obj[key], bool):
            raise ValueError(f"{key} must be a boolean")
    for key, entity in s["entities"].items():
        if not isinstance(entity, str) or entity and not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", entity):
            raise ValueError(f"Invalid entity for {key}")
        if not entity:
            continue
        domain = entity.split(".", 1)[0]
        allowed = role_domains(key)
        if domain not in allowed:
            raise ValueError(f"{key} requires one of these domains: {', '.join(allowed)}")
    cameras = s["additional_cameras"]
    if not isinstance(cameras, list) or any(not isinstance(camera, str) or not re.fullmatch(r"camera\.[a-z0-9_]+", camera) for camera in cameras):
        raise ValueError("Additional cameras must be camera entity IDs")
    if len(cameras) != len(set(cameras)) or s["entities"]["camera"] in cameras:
        raise ValueError("Each camera can only be added once")
    assigned = [s["entities"][key] for key in CHANNELS if s["entities"][key]]
    if len(assigned) != len(set(assigned)):
        raise ValueError("An actuator cannot be assigned to more than one control role")
    minute_of_day(s["light"]["start"])
    _number(s["light"]["hours"], 0, 24, "Light hours")
    if s["light"]["preset"] not in ("Custom", "12/12", "14/10", "16/8", "18/6", "20/4"):
        raise ValueError("Unknown light preset")
    c = s["climate"]
    if c["profile"] not in ("Auto", "Day", "Night"):
        raise ValueError("Invalid climate profile")
    for name in ("day", "night"):
        p = c[name]
        for key in ("heat", "cool"):
            _number(p[key], -10, 50, f"{name} {key}")
        for key in ("rh_low", "rh_high"):
            _number(p[key], 5, 95, f"{name} {key}")
        if p["cool"] - p["heat"] < 2:
            raise ValueError("Cooling threshold must be at least 2°C above heating target")
        if p["rh_high"] - p["rh_low"] < 10:
            raise ValueError("Humidity bounds must be at least 10 percentage points apart")
    _number(c["temperature_hysteresis"], 0.1, 3, "Temperature hysteresis")
    _number(c["humidity_hysteresis"], 1, 10, "Humidity hysteresis")
    if c["humidity_hysteresis"] >= min(c[x]["rh_high"]-c[x]["rh_low"] for x in ("day", "night")) / 2:
        raise ValueError("Humidity hysteresis is too large for the target range")
    _number(c["min_cycle_seconds"], 0, 1800, "Minimum switching interval")
    _number(c["ventilate_co2_above"], 0, 10000, "CO2 ventilation threshold")
    f = s["circulation"]
    _validate_schedule(f, "Circulation")
    _optional_number(f["humidity_above"], 5, 100, "Circulation humidity boost")
    _optional_number(f["temperature_above"], -10, 50, "Circulation temperature boost")
    for role, spec in PERIODIC.items():
        _validate_schedule(s[role], spec["name"])
    i = s["irrigation"]
    minute_of_day(i["start"]); minute_of_day(i["end"])
    _number(i["interval_minutes"], 5, 1440, "Irrigation interval")
    _number(i["seconds"], 1, 300, "Watering duration")
    _number(i["max_run_seconds"], 1, 300, "Maximum watering pulse")
    _number(i["max_daily_seconds"], 1, 3600, "Daily watering budget")
    _number(i["soil_target"], 0, 100, "Soil moisture target")
    if i["seconds"] > i["max_run_seconds"] or i["max_run_seconds"] > i["max_daily_seconds"]:
        raise ValueError("Watering pulse must fit within the maximum run and daily budget")
    a = s["alerts"]
    for key in ("vpd_low", "vpd_high"):
        _number(a[key], 0, 5, key)
    for key in ("temperature_low", "temperature_high"):
        _number(a[key], -20, 60, key)
    if a["vpd_low"] >= a["vpd_high"] or a["temperature_low"] >= a["temperature_high"]:
        raise ValueError("Alert minimums must be below maximums")
    _number(a["co2_high"], 400, 10000, "CO2 alert threshold")
    _number(a["delay_seconds"], 10, 3600, "Alert delay")
    _number(a["repeat_minutes"], 1, 1440, "Alert repeat interval")
    if not isinstance(a["notify_action"], str) or a["notify_action"] and not re.fullmatch(r"notify\.mobile_app_[a-z0-9_]+", a["notify_action"]):
        raise ValueError("Choose a notify.mobile_app_* action or leave notifications in HA only")
    _number(s["sensor_max_age_seconds"], 30, 3600, "Maximum sensor age")
    if s["light"]["enabled"] and not s["entities"]["light"]:
        raise ValueError("Map a light before enabling its schedule")
    if s["climate"]["enabled"] and not all(s["entities"][k] for k in ("temperature", "humidity")):
        raise ValueError("Climate control needs temperature and humidity sensors")
    if f["enabled"] and not s["entities"]["circulation"]:
        raise ValueError("Map a circulation fan before enabling its controller")
    for role, spec in PERIODIC.items():
        if s[role]["enabled"] and not s["entities"][role]:
            raise ValueError(f"Map the {spec['name'].lower()} device before enabling its controller")
    if i["enabled"] and not s["entities"]["pump"]:
        raise ValueError("Map an irrigation pump before enabling automatic watering")
    if i["enabled"] and i["require_reservoir"] and not s["entities"]["reservoir_empty"]:
        raise ValueError("Map the reservoir-empty sensor or explicitly disable that requirement")
    return s


@dataclass(frozen=True)
class Reading:
    value: Any
    unit: str = ""
    age: float = 0

    def number(self, max_age: float) -> float | None:
        try:
            if isinstance(self.value, bool) or not 0 <= self.age <= max_age:
                return None
            n = float(self.value)
            return n if math.isfinite(n) else None
        except (ValueError, TypeError, OverflowError):
            return None


def temperature(reading: Reading | None, max_age: float) -> float | None:
    if reading is None or (v := reading.number(max_age)) is None:
        return None
    if reading.unit in ("°F", "F"):
        v = (v-32)*5/9
    elif reading.unit not in ("°C", "C"):
        return None
    return v if -60 <= v <= 100 else None


def saturation(t: float) -> float:
    return 0.6108 * math.exp(17.27*t/(t+237.3))


def psychrometrics(t: float | None, rh: float | None) -> dict:
    if t is None or rh is None or not 0 <= rh <= 100:
        return {"vpd": None, "dew_point": None, "absolute_humidity": None, "vapor_pressure": None}
    vapor = saturation(t)*rh/100
    gamma = math.log(rh/100)+17.27*t/(237.3+t) if rh else None
    return {"vpd": saturation(t)-vapor, "dew_point": 237.3*gamma/(17.27-gamma) if gamma is not None else None,
            "absolute_humidity": 2166.79*vapor/(t+273.15), "vapor_pressure": vapor}


def light_phase(now: datetime, light: dict) -> bool:
    elapsed = (now.hour*60+now.minute-minute_of_day(light["start"])) % 1440
    return light["hours"] >= 24 or light["hours"] > 0 and elapsed < light["hours"]*60


def schedule_window(minute: int, schedule: dict, light: dict) -> tuple[bool, int]:
    """Return (inside the base schedule, minutes since that period began)."""
    mode = schedule["mode"]
    if mode == "Always":
        return True, minute
    if mode == "Time window":
        start, end = minute_of_day(schedule["start"]), minute_of_day(schedule["end"])
        duration = (end - start) % 1440 or 1440
    else:
        light_start, light_minutes = minute_of_day(light["start"]), round(light["hours"] * 60)
        if mode == "Light period":
            start, duration = light_start, light_minutes
        else:
            start, duration = (light_start + light_minutes) % 1440, 1440 - light_minutes
    elapsed = (minute - start) % 1440
    return (duration >= 1440 or elapsed < duration), elapsed


def schedule_state(minute: int, schedule: dict, light: dict) -> tuple[bool, str]:
    """Base schedule plus optional run/rest duty cycle, from the wall clock alone."""
    inside, elapsed = schedule_window(minute, schedule, light)
    label = schedule["mode"].lower()
    if not inside:
        return False, f"Outside {label} schedule"
    on, off = schedule["on_minutes"], schedule["off_minutes"]
    if off <= 0:
        return True, "Scheduled" if schedule["mode"] == "Always" else f"Scheduled ({label})"
    if elapsed % (on + off) < on:
        return True, f"Cycle running ({on:g} min on / {off:g} min off)"
    return False, f"Cycle resting ({on:g} min on / {off:g} min off)"


def water_slot(now: datetime, irrigation: dict) -> str | None:
    start, end = minute_of_day(irrigation["start"]), minute_of_day(irrigation["end"])
    m = now.hour*60+now.minute
    duration = (end-start) % 1440 or 1440
    elapsed = (m-start) % 1440
    if elapsed >= duration:
        return None
    anchor = now.date()-timedelta(days=1 if m < start else 0)
    return f"{anchor.isoformat()}:{int(elapsed//irrigation['interval_minutes'])}"


@dataclass
class Plan:
    desired: dict[str, bool] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    force_off: set[str] = field(default_factory=set)
    release: set[str] = field(default_factory=set)
    metrics: dict[str, float | None] = field(default_factory=dict)
    alerts: dict[str, str] = field(default_factory=dict)
    water_slot: str | None = None
    water_block: str = ""
    profile: str = "Day"


def watering_block(s: dict, readings: dict[str, Reading], seconds: float, used: float) -> str:
    i, mapping, age = s["irrigation"], s["entities"], s["sensor_max_age_seconds"]
    if not mapping["pump"]:
        return "Pump not configured"
    if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or seconds <= 0 or seconds > i["max_run_seconds"] or not math.isfinite(seconds):
        return "Requested run exceeds the maximum watering pulse"
    if not isinstance(used,(int,float)) or not math.isfinite(used) or used < 0:
        return "Daily watering budget is invalid"
    if used+seconds > i["max_daily_seconds"]:
        return "Daily watering budget reached"
    if i["require_reservoir"] and not mapping["reservoir_empty"]:
        return "Reservoir sensor required"
    for role, active_message in (("reservoir_empty", "Reservoir empty"), ("leak", "Leak detected")):
        if mapping[role]:
            r = readings.get(role)
            if not r or r.age > age or r.value not in ("on", "off"):
                return f"{role.replace('_', ' ').title()} sensor unavailable"
            if r.value == "on":
                return active_message
    if mapping["soil_moisture"]:
        r = readings.get("soil_moisture")
        value = r.number(age) if r and r.unit == "%" else None
        if value is None or not 0 <= value <= 100:
            return "Soil moisture sensor unavailable or not a percentage"
        if value >= i["soil_target"]:
            return "Soil moisture already at target"
    return ""


def plan(s: dict, readings: dict[str, Reading], actual: dict[str, bool | None], now: datetime,
         owned: set[str], overrides: dict | None = None, used_water: float = 0,
         held: set[str] = frozenset()) -> Plan:
    out = Plan()
    age = s["sensor_max_age_seconds"]
    t = temperature(readings.get("temperature"), age)
    ot = temperature(readings.get("outside_temperature"), age)
    def number(role, low, high):
        r=readings.get(role); value=r.number(age) if r else None
        if role in ("humidity","outside_humidity") and r and r.unit!="%":
            return None
        if role=="co2" and r and r.unit!="ppm":
            return None
        return value if value is not None and low <= value <= high else None
    rh, oh, co2 = number("humidity", 0, 100), number("outside_humidity", 0, 100), number("co2", 0, 100000)
    psych, outside = psychrometrics(t, rh), psychrometrics(ot, oh)
    out.metrics = {"temperature":t,"humidity":rh,"outside_temperature":ot,"outside_humidity":oh,"co2":co2,**psych,
                   **{"outside_"+key:value for key,value in outside.items()},
                   "outside_adjusted_rh": outside["vapor_pressure"]/saturation(t)*100 if t is not None and outside["vapor_pressure"] is not None else None}
    # A selected VPD source is authoritative for both monitoring and history.
    # Never mask an unavailable/invalid mapped source with a calculated value.
    for role in ("vpd", "outside_vpd"):
        if s["entities"][role]:
            reading = readings.get(role)
            value = reading.number(age) if reading else None
            scale = {"kPa": 1, "Pa": 0.001, "hPa": 0.1, "mbar": 0.1}.get(reading.unit) if reading else None
            out.metrics[role] = value * scale if value is not None and scale is not None and 0 <= value * scale <= 20 else None
    day = light_phase(now,s["light"])
    out.profile = s["climate"]["profile"] if s["climate"]["profile"] != "Auto" else "Day" if day else "Night"
    profile, c = s["climate"][out.profile.lower()], s["climate"]
    enabled = s["enabled"]
    active_climate = enabled and c["enabled"]
    if enabled and s["light"]["enabled"]:
        out.desired["light"] = day; out.reasons["light"] = "Scheduled light period" if day else "Scheduled dark period"
    if active_climate:
        if t is None or rh is None:
            out.force_off.update(("heater","exhaust","humidifier"))
            out.reasons.update({role:"Climate sensor unavailable/stale" for role in out.force_off})
        else:
            heat = t < profile["heat"] if actual.get("heater") else t <= profile["heat"]-c["temperature_hysteresis"]
            cooling = t > profile["cool"]-c["temperature_hysteresis"] if actual.get("exhaust") else t >= profile["cool"]
            humidity_high = rh > profile["rh_high"]-c["humidity_hysteresis"] if actual.get("exhaust") else rh >= profile["rh_high"]
            dry_air = outside["vapor_pressure"] is not None and psych["vapor_pressure"]-outside["vapor_pressure"] > 0.05
            high_co2 = bool(c["ventilate_co2_above"] and co2 is not None and co2 >= c["ventilate_co2_above"])
            exhaust = cooling or high_co2 or (humidity_high and dry_air and t > profile["heat"]+c["temperature_hysteresis"])
            humidify = rh < profile["rh_low"] if actual.get("humidifier") else rh <= profile["rh_low"]-c["humidity_hysteresis"]
            out.desired.update(heater=heat and not exhaust,exhaust=exhaust,humidifier=humidify and not exhaust)
            out.reasons.update(heater="Heating target" if heat and not exhaust else "Heating target satisfied / ventilation priority",
                               exhaust="Cooling" if cooling else "CO2 ventilation" if high_co2 else "Drying with outside air" if exhaust else "Ventilation not needed / outside air not drier",
                               humidifier="Low humidity" if humidify and not exhaust else "Humidity satisfied / ventilation priority")
            if t >= profile["cool"] or exhaust:
                out.force_off.add("heater")
            if rh >= profile["rh_high"] or exhaust:
                out.force_off.add("humidifier")
    f = s["circulation"]
    if enabled and f["enabled"]:
        running = bool(actual.get("circulation"))
        scheduled, reason = schedule_state(now.hour*60+now.minute, f, s["light"])
        boosts = []
        if f["humidity_above"] is not None and rh is not None and (rh > f["humidity_above"]-c["humidity_hysteresis"] if running else rh >= f["humidity_above"]):
            boosts.append(f"high humidity ({rh:.0f}%)")
        if f["temperature_above"] is not None and t is not None and (t > f["temperature_above"]-c["temperature_hysteresis"] if running else t >= f["temperature_above"]):
            boosts.append("high temperature")
        if f["with_heater"] and out.desired.get("heater"):
            boosts.append("mixing while heating")
        if f["with_humidifier"] and out.desired.get("humidifier"):
            boosts.append("mixing while humidifying")
        out.desired["circulation"] = scheduled or bool(boosts)
        out.reasons["circulation"] = reason if scheduled or not boosts else "Boost: " + ", ".join(boosts)
    for role in PERIODIC:
        if enabled and s[role]["enabled"]:
            out.desired[role], out.reasons[role] = schedule_state(now.hour*60+now.minute, s[role], s["light"])
    for role in (owned|held)-{"pump"}:
        active_override=(overrides or {}).get(role,{})
        if role not in out.desired and active_override.get("until",0)<=now.timestamp():
            if role in KEEP_RUNNING and role in held:
                out.release.add(role);out.reasons[role]="Automatic controller paused; leaving device on"
                continue
            out.force_off.add(role);out.reasons[role]="Automatic controller paused"
    for role, override in (overrides or {}).items():
        if role not in CHANNELS or role == "pump" or override.get("until",0) <= now.timestamp():
            continue
        on = override.get("mode") == "on"
        if on and role in ("heater","humidifier","exhaust"):
            if t is None or rh is None:
                out.force_off.add(role);out.reasons[role]="Manual override blocked: climate sensors unavailable";continue
            if role=="heater" and t >= profile["cool"] or role=="humidifier" and rh >= profile["rh_high"]:
                out.force_off.add(role);out.reasons[role]="Manual override blocked by upper bound";continue
        out.desired[role]=on;out.reasons[role]="Timed manual override"
        if not on:out.force_off.add(role)
    # Do not permit a manual override to defeat heater/exhaust or humidity interlocks.
    if out.desired.get("exhaust"):
        out.force_off.update(("heater","humidifier"))
    for role in out.force_off:
        out.desired[role]=False
    for role in ("temperature","humidity","co2","outside_temperature","outside_humidity","vpd","outside_vpd"):
        if s["entities"][role] and out.metrics[role] is None:
            out.alerts["missing_"+role]=role.title()+" sensor unavailable or stale"
    for role in ("reservoir_empty","leak"):
        if s["entities"][role]:
            reading=readings.get(role)
            if not reading or reading.value not in ("on","off"):
                out.alerts["missing_"+role]=role.replace("_"," ").title()+" sensor unavailable"
            elif reading.value=="on":
                out.alerts[role]="Reservoir empty" if role=="reservoir_empty" else "Leak detected"
    for role in CHANNELS:
        if s["entities"][role] and actual.get(role) is None:
            out.alerts["unavailable_"+role]=role.title()+" device unavailable"
    a=s["alerts"]
    for key,low,high,unit in (("vpd",a["vpd_low"],a["vpd_high"],"kPa"),("temperature",a["temperature_low"],a["temperature_high"],"°C"),("co2",0,a["co2_high"],"ppm")):
        value=out.metrics[key]
        if value is not None and not low <= value <= high:
            if key == "temperature" and s["display_units"] == "Imperial":
                value, unit = value * 9 / 5 + 32, "°F"
            out.alerts[key]=f"{key.replace('_',' ').upper()} {value:.2f} {unit} is outside its monitoring range"
    out.water_block=watering_block(s,readings,s["irrigation"]["seconds"],used_water)
    if enabled and s["irrigation"]["enabled"] and not out.water_block:
        out.water_slot=water_slot(now,s["irrigation"])
    return out
