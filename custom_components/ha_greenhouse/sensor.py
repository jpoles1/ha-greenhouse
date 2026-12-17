"""Computed climate and controller telemetry."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from .const import DOMAIN
from .entity import GreenhouseEntity

DESCRIPTIONS = {
    "temperature":("Temperature","°C",SensorDeviceClass.TEMPERATURE),
    "humidity":("Humidity","%",SensorDeviceClass.HUMIDITY),
    "vpd":("Air VPD","kPa",None),
    "co2":("CO₂","ppm",SensorDeviceClass.CO2),
    "dew_point":("Dew point","°C",SensorDeviceClass.TEMPERATURE),
    "absolute_humidity":("Absolute humidity","g/m³",None),
    "outside_temperature":("Outside temperature","°C",SensorDeviceClass.TEMPERATURE),
    "outside_humidity":("Outside humidity","%",SensorDeviceClass.HUMIDITY),
    "outside_vpd":("Outside air VPD","kPa",None),
    "outside_dew_point":("Outside dew point","°C",SensorDeviceClass.TEMPERATURE),
    "outside_absolute_humidity":("Outside absolute humidity","g/m³",None),
    "outside_adjusted_rh":("Outside RH at greenhouse temperature","%",None),
}


async def async_setup_entry(hass,entry,async_add_entities):
    runtime=hass.data[DOMAIN]["runtimes"][entry.entry_id]
    async_add_entities([GreenhouseSensor(runtime,key,*description) for key,description in DESCRIPTIONS.items()]+[GreenhouseStatus(runtime)])


class GreenhouseSensor(GreenhouseEntity,SensorEntity):
    _attr_state_class=SensorStateClass.MEASUREMENT

    def __init__(self,runtime,key,name,unit,device_class):
        super().__init__(runtime,key,name)
        self._attr_native_unit_of_measurement=unit
        self._attr_device_class=device_class
        self._attr_suggested_display_precision=2 if "vpd" in key else 1

    @property
    def native_value(self):
        return self.runtime.current.metrics.get(self.key) if self.runtime.current else None

    @property
    def available(self):return self.native_value is not None


class GreenhouseStatus(GreenhouseEntity,SensorEntity):
    def __init__(self,runtime):super().__init__(runtime,"status","Controller status")

    @property
    def native_value(self):
        return "Attention" if self.runtime.current and self.runtime.current.alerts else "Automatic" if self.runtime.settings["enabled"] else "Monitoring"

    @property
    def extra_state_attributes(self):
        return {"profile":self.runtime.current.profile if self.runtime.current else None,
            "watering_seconds_reserved_today":self.runtime.water["used"],
            "watering_until":self.runtime.water["until"],
            "issues":list(self.runtime.current.alerts.values()) if self.runtime.current else []}
