"""Run in CI/a development HA environment, never against fake HA modules."""
import importlib
import inspect
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
try:
    from homeassistant.components import panel_custom,frontend
except ImportError as err:
    raise SystemExit('Install Home Assistant in a development environment before running this real-HA compatibility check.') from err
for module in ['__init__','config_flow','runtime','websocket','entity','sensor','binary_sensor','switch','select','number','time','diagnostics']:
    importlib.import_module('custom_components.ha_greenhouse'+('' if module=='__init__' else '.'+module))
inspect.signature(panel_custom.async_register_panel).bind_partial(hass=None,webcomponent_name='ha-greenhouse-panel',frontend_url_path='ha-greenhouse-control',sidebar_title='HA Greenhouse',sidebar_icon='mdi:sprout',module_url='/ha_greenhouse_static/panel.js',require_admin=True,config={})
assert callable(frontend.async_remove_panel)
print('All integration modules imported with real HA; panel registration API checked.')
