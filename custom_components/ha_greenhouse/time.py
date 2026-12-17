"""The integration's native daily light start time."""
from datetime import time
from homeassistant.components.time import TimeEntity
from .const import DOMAIN
from .entity import GreenhouseEntity


async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([GreenhouseStart(hass.data[DOMAIN]["runtimes"][entry.entry_id])])


class GreenhouseStart(GreenhouseEntity,TimeEntity):
    def __init__(self,rt):super().__init__(rt,"light_start","Light period start")
    @property
    def native_value(self):return time.fromisoformat(self.runtime.settings["light"]["start"])
    async def async_set_value(self,value):await self.runtime.async_configure({"light":{"start":value.strftime("%H:%M")}})
