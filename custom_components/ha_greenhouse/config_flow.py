"""UI setup for existing HA devices; no credentials or YAML are needed."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import CHANNELS, DOMAIN, SENSOR_ROLES


def role_selector(role):
    domains = ["switch", "light"] if role == "light" else ["switch", "fan"] if role in ("exhaust", "circulation") else ["switch"] if role in CHANNELS else ["binary_sensor"] if role in ("reservoir_empty", "leak") else ["camera"] if role == "camera" else ["sensor"]
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domains))


class GreenhouseConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title=user_input.pop("name"), data={"entities": user_input})
        schema = vol.Schema({
            vol.Required("name", default="HA Greenhouse"): str,
            vol.Required("temperature"): role_selector("temperature"),
            vol.Required("humidity"): role_selector("humidity"),
            vol.Optional("co2"): role_selector("co2"),
            vol.Optional("outside_temperature"): role_selector("outside_temperature"),
            vol.Optional("outside_humidity"): role_selector("outside_humidity"),
            vol.Optional("vpd"): role_selector("vpd"),
            vol.Optional("outside_vpd"): role_selector("outside_vpd"),
            vol.Optional("light"): role_selector("light"),
        })
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GreenhouseOptionsFlow(config_entry)


class GreenhouseOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, entry):
        self._entry = entry

    async def async_step_init(self, user_input=None):
        # All configuration is available in the bundled panel. This form is a
        # second, native HA entry point for changing device assignments.
        from .engine import validate
        current = validate(dict(self._entry.options) if self._entry.options else {"entities": dict(self._entry.data.get("entities", {}))})
        if user_input is not None:
            mapping = {key: user_input.get(key, "") for key in CHANNELS+SENSOR_ROLES}
            try:
                updated = validate({"entities": mapping}, current)
            except ValueError:
                return self.async_show_form(step_id="init", data_schema=self._schema(mapping), errors={"base":"invalid_settings"})
            return self.async_create_entry(title="", data=updated)
        return self.async_show_form(step_id="init", data_schema=self._schema(current["entities"]))

    def _schema(self, mapping):
        schema = {}
        for key in CHANNELS+SENSOR_ROLES:
            optional = vol.Optional(key, description={"suggested_value":mapping[key]}) if mapping.get(key) else vol.Optional(key)
            schema[optional] = role_selector(key)
        return vol.Schema(schema)
