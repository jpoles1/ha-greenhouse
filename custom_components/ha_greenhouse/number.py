"""Native setpoints for use in other HA automations if desired."""
from homeassistant.components.number import NumberEntity, NumberMode
from .const import DOMAIN
from .entity import GreenhouseEntity


async def async_setup_entry(hass,entry,async_add_entities):
    rt=hass.data[DOMAIN]["runtimes"][entry.entry_id]
    specs=[("light.hours","Photoperiod",0,24,.25,"h"),
           ("irrigation.seconds","Watering pulse",1,300,1,"s")]
    for profile in ("day","night"):
        for key,name,lo,hi,step,unit in [("heat","Heating target",-10,50,.5,"°C"),("cool","Cooling threshold",-10,50,.5,"°C"),
                                      ("rh_low","Humidity minimum",5,95,1,"%"),("rh_high","Humidity maximum",5,95,1,"%")]:
            specs.append((f"climate.{profile}.{key}",f"{profile.title()} {name.lower()}",lo,hi,step,unit))
    async_add_entities([GreenhouseNumber(rt,*spec) for spec in specs])


class GreenhouseNumber(GreenhouseEntity,NumberEntity):
    _attr_mode=NumberMode.BOX
    def __init__(self,rt,path,name,low,high,step,unit):
        super().__init__(rt,path.replace(".","_"),name);self.path=path
        self._attr_native_min_value=low;self._attr_native_max_value=high;self._attr_native_step=step;self._attr_native_unit_of_measurement=unit
    @property
    def native_value(self):return self.setting(self.path)
    async def async_set_native_value(self,value):
        if self.path=="light.hours":await self.runtime.async_configure({"light":{"hours":value,"preset":"Custom"}})
        else:await self.update_setting(self.path,value)
