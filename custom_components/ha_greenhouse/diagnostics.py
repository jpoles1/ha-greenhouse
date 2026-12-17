"""A local diagnostic snapshot; no passwords, tokens or external telemetry."""
from .const import DOMAIN


async def async_get_config_entry_diagnostics(hass,entry):
    runtime=hass.data[DOMAIN]["runtimes"].get(entry.entry_id)
    return runtime.snapshot() if runtime else {"loaded":False}
