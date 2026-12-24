"""HA Greenhouse: one integration owns its panel, entities and controllers."""
from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HassJob

from .const import DOMAIN, PANEL_PATH, PLATFORMS, VERSION
from .runtime import GreenhouseRuntime
from .websocket import async_register_commands


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN,{"runtimes":{},"static":False,"commands":False})
    return True


async def async_setup_entry(hass, entry):
    root=hass.data.setdefault(DOMAIN,{"runtimes":{},"static":False,"commands":False})
    if not root["commands"]:
        async_register_commands(hass);root["commands"]=True
    if not root["static"]:
        await hass.http.async_register_static_paths([StaticPathConfig("/ha_greenhouse_static",str(Path(__file__).parent/"frontend"),True)])
        root["static"]=True
    runtime=GreenhouseRuntime(hass,entry)
    root["runtimes"][entry.entry_id]=runtime
    try:
        await runtime.async_start()
        await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
        if not root.get("panel"):
            await panel_custom.async_register_panel(hass=hass,webcomponent_name="ha-greenhouse-panel",
                frontend_url_path=PANEL_PATH,sidebar_title="HA Greenhouse",sidebar_icon="mdi:sprout",
                module_url=f"/ha_greenhouse_static/panel.js?v={VERSION}",require_admin=True,
                config={"version":VERSION})
            root["panel"]=True
    except Exception:
        await runtime.async_stop()
        root["runtimes"].pop(entry.entry_id,None)
        raise
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    entry.async_on_unload(hass.async_add_shutdown_job(HassJob(runtime.async_shutdown)))
    return True


async def _options_updated(hass,entry):
    runtime=hass.data[DOMAIN]["runtimes"].get(entry.entry_id)
    if runtime:
        await runtime.async_configure(dict(entry.options),update_entry=False)


async def async_unload_entry(hass,entry):
    root=hass.data[DOMAIN]
    runtime=root["runtimes"].get(entry.entry_id)
    if runtime:await runtime.async_stop()
    if not await hass.config_entries.async_unload_platforms(entry,PLATFORMS):
        # Keep the stopped runtime available for diagnostics if HA cannot unload.
        return False
    root["runtimes"].pop(entry.entry_id,None)
    if not root["runtimes"] and root.get("panel"):
        frontend.async_remove_panel(hass,PANEL_PATH)
        root["panel"]=False
    return True
