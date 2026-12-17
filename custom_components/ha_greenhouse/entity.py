"""Common device and update lifecycle for HA Greenhouse entities."""
from homeassistant.helpers.entity import DeviceInfo, Entity
from .const import DOMAIN, VERSION


class GreenhouseEntity(Entity):
    _attr_should_poll=False
    _attr_has_entity_name=True

    def __init__(self,runtime,key,name):
        self.runtime=runtime
        self.key=key
        self._attr_unique_id=f"{runtime.entry.entry_id}_{key}"
        self._attr_name=name
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,runtime.entry.entry_id)},name=runtime.entry.title,
            manufacturer="HA Greenhouse",model="Unified controller",sw_version=VERSION)

    async def async_added_to_hass(self):
        self.runtime.entity_ids[self.key]=self.entity_id
        self.async_on_remove(self.runtime.add_listener(self.async_write_ha_state))

    def setting(self,path):
        value=self.runtime.settings
        for key in path.split("."):value=value[key]
        return value

    async def update_setting(self,path,value):
        patch=value
        for key in reversed(path.split(".")):patch={key:patch}
        await self.runtime.async_configure(patch)
