"""Preset/profile selectors integrated with the controller."""
from homeassistant.components.select import SelectEntity
from .const import DOMAIN, PERIODIC, SCHEDULE_MODES
from .entity import GreenhouseEntity


async def async_setup_entry(hass,entry,async_add_entities):
    rt=hass.data[DOMAIN]["runtimes"][entry.entry_id]
    async_add_entities([GreenhouseSelect(rt,"light.preset","Photoperiod preset",["Custom","12/12","14/10","16/8","18/6","20/4"]),
        GreenhouseSelect(rt,"climate.profile","Climate profile",["Auto","Day","Night"]),
        GreenhouseSelect(rt,"circulation.mode","Circulation mode",list(SCHEDULE_MODES)),
        *(GreenhouseSelect(rt,f"{role}.mode",f"{spec['name']} mode",list(SCHEDULE_MODES)) for role,spec in PERIODIC.items())])


class GreenhouseSelect(GreenhouseEntity,SelectEntity):
    def __init__(self,rt,path,name,options):super().__init__(rt,path.replace(".","_"),name);self.path=path;self._attr_options=options
    @property
    def current_option(self):return self.setting(self.path)
    async def async_select_option(self,option):
        if self.path=="light.preset" and option!="Custom":
            await self.runtime.async_configure({"light":{"preset":option,"hours":float(option.split("/")[0])}})
        else:await self.update_setting(self.path,option)
