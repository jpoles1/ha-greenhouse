"""Integration-owned enable switches; no scattered input_boolean helpers."""
from homeassistant.components.switch import SwitchEntity
from .const import DOMAIN, PERIODIC
from .entity import GreenhouseEntity


async def async_setup_entry(hass,entry,async_add_entities):
    rt=hass.data[DOMAIN]["runtimes"][entry.entry_id]
    async_add_entities([GreenhouseSwitch(rt,key,name) for key,name in [
        ("enabled","Automatic control"),("light.enabled","Light schedule"),("climate.enabled","Climate control"),("circulation.enabled","Circulation control"),
        *((f"{role}.enabled",f"{spec['name']} control") for role,spec in PERIODIC.items()),
        ("irrigation.enabled","Automatic watering"),("alerts.enabled","Notifications")]])


class GreenhouseSwitch(GreenhouseEntity,SwitchEntity):
    def __init__(self,rt,key,name):super().__init__(rt,key.replace(".","_"),name);self.path=key
    @property
    def is_on(self):return self.setting(self.path)
    async def async_turn_on(self,**kwargs):await self.update_setting(self.path,True)
    async def async_turn_off(self,**kwargs):await self.update_setting(self.path,False)
