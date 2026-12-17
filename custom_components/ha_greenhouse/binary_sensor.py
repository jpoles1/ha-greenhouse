"""Health sensors grouped under the integration device."""
from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorDeviceClass
from .const import DOMAIN
from .entity import GreenhouseEntity


async def async_setup_entry(hass,entry,async_add_entities):
    rt=hass.data[DOMAIN]["runtimes"][entry.entry_id]
    async_add_entities([GreenhouseHealth(rt,key,name,kind) for key,name,kind in [
        ("problem","Needs attention",BinarySensorDeviceClass.PROBLEM),
        ("sensors_healthy","Climate sensors healthy",BinarySensorDeviceClass.CONNECTIVITY),
        ("watering","Watering",BinarySensorDeviceClass.RUNNING)]])


class GreenhouseHealth(GreenhouseEntity,BinarySensorEntity):
    def __init__(self,rt,key,name,kind):super().__init__(rt,key,name);self._attr_device_class=kind
    @property
    def is_on(self):
        if self.key=="problem":return bool(self.runtime.current and self.runtime.current.alerts)
        if self.key=="watering":return bool(self.runtime.water["until"])
        return bool(self.runtime.current and all(self.runtime.current.metrics.get(k) is not None for k in ("temperature","humidity")))
