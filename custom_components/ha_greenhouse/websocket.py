"""Authenticated, admin-only commands. Static assets contain no user data."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import callback

from .const import DOMAIN


@callback
def async_register_commands(hass):
    for handler in (ws_status,ws_subscribe,ws_command):
        websocket_api.async_register_command(hass,handler)


@websocket_api.websocket_command({vol.Required("type"):"ha_greenhouse/status"})
@websocket_api.require_admin
@callback
def ws_status(hass,connection,msg):
    runtimes=hass.data[DOMAIN]["runtimes"]
    connection.send_result(msg["id"],{"entries":[runtime.snapshot() for runtime in runtimes.values()]})


@websocket_api.websocket_command({vol.Required("type"):"ha_greenhouse/subscribe",vol.Required("entry_id"):str})
@websocket_api.require_admin
@callback
def ws_subscribe(hass,connection,msg):
    runtime=hass.data[DOMAIN]["runtimes"].get(msg["entry_id"])
    if runtime is None:
        connection.send_error(msg["id"],"not_found","HA Greenhouse entry is not loaded");return
    def update():
        connection.send_event(msg["id"],runtime.snapshot())
    connection.subscriptions[msg["id"]]=runtime.add_listener(update)
    connection.send_result(msg["id"])
    update()


@websocket_api.websocket_command({vol.Required("type"):"ha_greenhouse/command",vol.Required("entry_id"):str,
    vol.Required("command"):str,vol.Optional("values",default=dict):dict})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_command(hass,connection,msg):
    runtime=hass.data[DOMAIN]["runtimes"].get(msg["entry_id"])
    if runtime is None:
        connection.send_error(msg["id"],"not_found","HA Greenhouse entry is not loaded");return
    try:
        result=await runtime.async_command(msg["command"],msg["values"])
    except ValueError as err:
        connection.send_error(msg["id"],"invalid_settings",str(err));return
    connection.send_result(msg["id"],result)
