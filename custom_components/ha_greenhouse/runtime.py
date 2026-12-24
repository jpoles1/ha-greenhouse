"""Own all control, persistence, alerts and timer lifecycle in one runtime."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CHANNELS, DOMAIN, KEEP_RUNNING, METRICS, PERIODIC
from .engine import Reading, plan, validate, watering_block, water_slot

_LOGGER = logging.getLogger(__name__)


class GreenhouseRuntime:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.settings = validate(dict(entry.options) if entry.options else {"entities":dict(entry.data.get("entities", {}))})
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.lock = asyncio.Lock()
        self.listeners = set()
        self.unsubscribers = []
        self.owned: dict[str,str] = {}
        # Keep-running devices under control, including while resting (off).
        # They are switched on, not off, when control ends.
        self.held: dict[str,str] = {}
        self.overrides: dict[str,dict] = {}
        self.last_change = {}
        self.events = []
        self.failures = {}
        self.alert_onset = {}
        self.alert_last_sent = {}
        self.acknowledged = set()
        self.snoozed_until = 0.0
        self.water = {"until":0.0,"day":"","used":0.0,"last_slot":""}
        self.current = None
        self.stopping = False
        self.water_timer = None
        self.entity_ids = {}
        self.refresh_task = None
        self.source_dirty = False
        self.pending = {}

    def _check_actuator_assignments(self,settings):
        proposed={value for key,value in settings["entities"].items() if key in CHANNELS and value}
        others=getattr(self.hass,"data",{}).get(DOMAIN,{}).get("runtimes",{})
        for entry_id,other in others.items():
            if entry_id==self.entry.entry_id:continue
            assigned={other.settings["entities"][key] for key in CHANNELS if other.settings["entities"][key]}
            if overlap:=proposed & assigned:
                raise ValueError("Actuator already assigned to another greenhouse: "+", ".join(sorted(overlap)))

    async def async_start(self):
        self._check_actuator_assignments(self.settings)
        saved = await self.store.async_load() or {}
        self.owned = {key:value for key,value in saved.get("owned",{}).items() if key in CHANNELS and isinstance(value,str)}
        self.held = {key:value for key,value in saved.get("held",{}).items() if key in KEEP_RUNNING and value==self.settings["entities"][key]}
        self.overrides = saved.get("overrides",{})
        self.water.update(saved.get("water",{}))
        self.snoozed_until = saved.get("snoozed_until",0)
        self.alert_last_sent = saved.get("alert_last_sent",{})
        self.acknowledged = set(saved.get("acknowledged",[]))
        self.events = saved.get("events",[])[-100:]
        self.last_change = saved.get("last_change",{})
        # A pump is always stopped on recovery; an interrupted pulse is never
        # resumed. The last slot and reserved daily budget are retained.
        async with self.lock:
            if self.water["until"] or "pump" in self.owned:
                await self._stop_water("Stopped interrupted watering after restart")
            for role, entity in list(self.owned.items()):
                if entity != self.settings["entities"][role]:
                    await self._set_output(role,False,entity=entity,force=True)
        self._watch_sources()
        self.unsubscribers.append(async_track_time_interval(self.hass,self._tick_event,timedelta(seconds=15)))
        await self.async_tick()

    def _watch_sources(self):
        if hasattr(self,"_unsub_sources"):
            self._unsub_sources()
        ids=[value for value in self.settings["entities"].values() if value]
        self._unsub_sources=async_track_state_change_event(self.hass,ids,self._state_event) if ids else lambda:None

    @callback
    def _state_event(self, event):
        self.source_dirty=True
        if not self.stopping and (self.refresh_task is None or self.refresh_task.done()):
            self.refresh_task=self.entry.async_create_background_task(self.hass,self._drain_source_events(),"ha_greenhouse source update")

    async def _drain_source_events(self):
        while self.source_dirty and not self.stopping:
            self.source_dirty=False
            await self.async_tick()

    async def _tick_event(self, now):
        await self.async_tick()

    def _readings(self):
        readings, actual = {}, {}
        now=dt_util.utcnow().timestamp()
        for role, entity in self.settings["entities"].items():
            state=self.hass.states.get(entity) if entity else None
            if role in CHANNELS:
                actual[role]=state.state=="on" if state and state.state in ("on","off") else None
            elif state:
                age=max(0,now-getattr(state,"last_reported",state.last_updated).timestamp())
                # Binary sensors often only report when their state changes;
                # their HA availability, not last_changed, is the health signal.
                if role in ("leak","reservoir_empty"):
                    age=0
                readings[role]=Reading(state.state,state.attributes.get("unit_of_measurement",""),age)
        return readings,actual

    async def _persist(self,required=True):
        try:
            await self.store.async_save({"owned":self.owned,"held":self.held,"overrides":self.overrides,"water":self.water,
                "snoozed_until":self.snoozed_until,"alert_last_sent":self.alert_last_sent,
                "acknowledged":sorted(self.acknowledged),"events":self.events[-100:],"last_change":self.last_change})
        except Exception as err:
            self.failures["storage"]="Controller state could not be saved; new output activation is blocked"
            _LOGGER.error("HA Greenhouse persistence failed: %s",err)
            if required:raise
        else:self.failures.pop("storage",None)

    def event(self,message,level="info"):
        self.events.append({"time":dt_util.utcnow().isoformat(),"message":message,"level":level})
        self.events=self.events[-100:]

    @callback
    def add_listener(self,listener):
        self.listeners.add(listener)
        return lambda:self.listeners.discard(listener)

    @callback
    def _publish(self):
        for listener in list(self.listeners):
            listener()

    async def async_configure(self,patch,update_entry=True):
        updated=validate(patch,self.settings)
        self._check_actuator_assignments(updated)
        for role,entity in updated["entities"].items():
            if entity and self.hass.states.get(entity) is None:
                raise ValueError(f"The {role} entity does not exist: {entity}")
        async with self.lock:
            if updated==self.settings:
                return
            for role,entity in list(self.held.items()):
                if updated["entities"][role]!=entity:
                    await self._unmap_held(role,replaced=bool(updated["entities"][role]))
            for role,entity in list(self.owned.items()):
                if updated["entities"][role]!=entity:
                    await self._set_output(role,False,entity=entity,force=True)
                    if role in self.owned:
                        raise ValueError(f"Could not stop old {role}; restore device connectivity before remapping")
                    self.overrides.pop(role,None)
            if self.water["until"] and (updated["irrigation"]!=self.settings["irrigation"] or self.settings["enabled"] and not updated["enabled"]):
                await self._stop_water("Watering stopped while control settings changed")
            self.settings=updated
            if update_entry:
                self.hass.config_entries.async_update_entry(self.entry,options=updated)
            self._watch_sources()
            self.event("Controller settings updated")
            await self._persist()
        await self.async_tick()

    async def async_command(self,command,values):
        if command=="configure":
            await self.async_configure(values)
            return self.snapshot()
        async with self.lock:
            now=dt_util.utcnow().timestamp()
            if command=="override":
                role,mode=values.get("channel"),values.get("mode")
                if role not in CHANNELS or role=="pump" or mode not in ("on","off","auto"):
                    raise ValueError("Choose a control channel and on, off, or auto")
                if not self.settings["entities"][role]:
                    raise ValueError("Map that device first")
                seconds=values.get("seconds",1800)
                if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not 1<=seconds<=86400:
                    raise ValueError("Override duration must be between 1 second and 24 hours")
                if role=="heater" and seconds>3600:
                    raise ValueError("Heater overrides are limited to one hour")
                if mode=="auto":self.overrides.pop(role,None)
                else:self.overrides[role]={"mode":mode,"until":now+seconds}
                self.event(f"{role.title()} override: {mode}")
                await self._persist(required=mode=="on")
            elif command=="water":
                seconds=values.get("seconds",self.settings["irrigation"]["seconds"])
                if isinstance(seconds,bool) or not isinstance(seconds,(int,float)):
                    raise ValueError("Watering duration must be numeric")
                await self._start_water(seconds,"Manual watering")
            elif command=="stop":
                self.settings=validate({"enabled":False},self.settings)
                self.hass.config_entries.async_update_entry(self.entry,options=self.settings)
                self.overrides.clear()
                # An explicit stop also applies to keep-running devices.
                self.held.clear()
                await self._stop_water("Watering stopped")
                for role in CHANNELS:
                    if entity:=self.settings["entities"][role]:
                        await self._set_output(role,False,entity=entity,force=True)
                self.event("Automatic control paused; stop commands sent to mapped outputs","warning")
                await self._persist(required=False)
            elif command=="snooze":
                minutes=values.get("minutes",60)
                if isinstance(minutes,bool) or not isinstance(minutes,(int,float)) or not 1<=minutes<=1440:
                    raise ValueError("Snooze must be 1–1440 minutes")
                self.snoozed_until=now+minutes*60;await self._persist()
            elif command=="acknowledge":
                self.acknowledged.update(self.current.alerts if self.current else [])
                await self._dismiss_alert();await self._persist()
            else:
                raise ValueError("Unknown controller command")
        await self.async_tick()
        return self.snapshot()

    def _reset_budget(self):
        today=dt_util.now().date().isoformat()
        if self.water["day"]!=today:
            self.water.update(day=today,used=0.0)

    async def _start_water(self,seconds,reason,slot=None):
        self._reset_budget()
        readings,actual=self._readings()
        if self.water["until"] or "pump" in self.owned:
            raise ValueError("A watering pulse is already running")
        block=watering_block(self.settings,readings,seconds,self.water["used"])
        if block:raise ValueError(block)
        if actual["pump"] is None:raise ValueError("Pump is unavailable")
        if actual["pump"] and "pump" not in self.owned:
            raise ValueError("Pump is already on outside this integration; turn it off before starting a bounded pulse")
        self.water["until"]=dt_util.utcnow().timestamp()+seconds
        self.water["used"]+=seconds
        if slot is None and self.settings["enabled"] and self.settings["irrigation"]["enabled"]:
            slot=water_slot(dt_util.now(),self.settings["irrigation"])
        if slot:self.water["last_slot"]=slot
        self.owned["pump"]=self.settings["entities"]["pump"]
        # Persist deadline and budget before starting the physical pump.
        await self._persist()
        success=await self._set_output("pump",True,force=True)
        if not success:
            self.water["until"]=0
            await self._set_output("pump",False,force=True)
            await self._persist(required=False)
            raise ValueError("Pump start failed; a stop command was attempted")
        self.event(f"{reason}: {seconds:g} seconds")
        self.failures.pop("watering",None)
        if self.water_timer:self.water_timer.cancel()
        self.water_timer=self.entry.async_create_background_task(self.hass,self._water_deadline(seconds,self.owned["pump"],self.water["until"]),"ha_greenhouse watering deadline")

    async def _water_deadline(self,seconds,entity,deadline):
        try:
            await asyncio.sleep(seconds)
            # A slow heater/fan command must not queue the pump stop behind the
            # general controller lock. Issue the off request first, then commit
            # the resulting state under the lock. Pulse identity prevents a
            # stale timer from stopping a later watering run.
            if self.water["until"]!=deadline:return
            try:
                async with asyncio.timeout(5):
                    await self.hass.services.async_call("switch","turn_off",{"entity_id":entity},blocking=True)
            except Exception as err:
                self.failures["pump"]=f"Pump deadline stop failed: {type(err).__name__}"
            async with self.lock:
                if self.water["until"]==deadline:
                    await self._stop_water("Watering pulse complete")
            self._publish()
        except asyncio.CancelledError:
            pass

    async def _stop_water(self,reason):
        current=asyncio.current_task()
        if self.water_timer and self.water_timer is not current:
            self.water_timer.cancel()
        self.water_timer=None
        running=bool(self.water["until"] or "pump" in self.owned)
        self.water["until"]=0
        if "pump" in self.owned:
            await self._set_output("pump",False,entity=self.owned["pump"],force=True)
        if running:self.event(reason)
        await self._persist(required=False)

    def _held_off(self,role):
        """Whether an unexpired manual Off is in effect for a role."""
        override=self.overrides.get(role,{})
        return override.get("mode")=="off" and override.get("until",0)>dt_util.utcnow().timestamp()

    async def _hold(self,actual):
        """Record keep-running devices before the plan may switch them off."""
        changed=False
        for role in KEEP_RUNNING:
            entity=self.settings["entities"][role]
            if not entity or role not in self.current.desired or self.held.get(role)==entity:continue
            if self._held_off(role):
                # A manual Off on a device that was already off takes nothing over.
                if not actual.get(role):continue
            elif role in self.current.force_off:continue  # Retrying an explicit stop.
            self.held[role]=entity;changed=True
        if changed:await self._persist(required=False)

    async def _release(self,role):
        """Leave a keep-running device on; it stays held until confirmed on."""
        entity=self.held[role]
        await self._set_output(role,True,entity=entity,force=True)
        state=self.hass.states.get(entity)
        if state and state.state=="on":
            self.owned.pop(role,None);self.held.pop(role,None)
            self.event(f"{role.title()}: control released, device left on")
            await self._persist(required=False)

    async def _unmap_held(self,role,replaced):
        """Best effort, so a dead device can always be unassigned or replaced."""
        if replaced:await self._set_output(role,False,entity=self.held[role],force=True)
        elif not self._held_off(role):await self._release(role)
        self.held.pop(role,None);self.owned.pop(role,None);self.overrides.pop(role,None)
        self.pending.pop(role,None);self.failures.pop(role,None);self.failures.pop("feedback_"+role,None)

    async def _release_all(self):
        for role in list(self.held):
            if not self._held_off(role):await self._release(role)

    async def _set_output(self,role,on,entity=None,force=False):
        entity=entity or self.settings["entities"][role]
        if not entity:return False
        # Failing to record ownership must not keep a keep-running device off.
        durable=on and role not in KEEP_RUNNING
        state=self.hass.states.get(entity)
        if state is None or state.state not in ("on","off"):
            self.failures[role]=f"{role.title()} device unavailable; requested {'on' if on else 'off'}"
            if not on and force:
                self.owned[role]=entity
                await self._persist(required=False)
            return False
        wanted="on" if on else "off"
        if state.state==wanted:
            previous=self.owned.get(role)
            if on:self.owned[role]=entity
            elif self.owned.get(role)==entity:self.owned.pop(role,None)
            self.failures.pop(role,None)
            self.pending.pop(role,None);self.failures.pop("feedback_"+role,None)
            if previous!=self.owned.get(role):await self._persist(required=durable)
            return True
        if not force and role not in ("light","pump",*PERIODIC) and dt_util.utcnow().timestamp()-self.last_change.get(role,0)<self.settings["climate"]["min_cycle_seconds"]:
            if self.current:
                remaining=self.settings["climate"]["min_cycle_seconds"]-(dt_util.utcnow().timestamp()-self.last_change.get(role,0))
                self.current.reasons[role]=f"Waiting for minimum switching interval ({remaining:.0f}s)"
            return False
        domain=entity.split(".",1)[0]
        if domain not in ("switch","fan","light"):
            raise ValueError("Unsupported actuator domain")
        self.owned[role]=entity
        # Starting requires a durable ownership record. Stopping must not wait
        # for a healthy storage device: issue the off request before saving.
        if on:await self._persist(required=durable)
        try:
            async with asyncio.timeout(5):
                await self.hass.services.async_call(domain,"turn_on" if on else "turn_off",{"entity_id":entity},blocking=True)
        except Exception as err:
            self.failures[role]=f"{role.title()} command failed: {type(err).__name__}"
            _LOGGER.warning("HA Greenhouse %s command failed: %s",role,err)
            return False
        self.last_change[role]=dt_util.utcnow().timestamp()
        self.failures.pop(role,None)
        confirmed=self.hass.states.get(entity)
        if not on and confirmed and confirmed.state=="off":self.owned.pop(role,None)
        if confirmed and confirmed.state==wanted:
            self.pending.pop(role,None);self.failures.pop("feedback_"+role,None)
        elif self.pending.get(role,{}).get("state")!=on:
            self.pending[role]={"state":on,"since":dt_util.utcnow().timestamp()}
        # Routine run/rest switching would push everything else out of the log.
        if force or role not in PERIODIC:self.event(f"{role.title()}: {'on' if on else 'off'} requested")
        await self._persist(required=durable)
        return True

    async def async_tick(self):
        if self.stopping:return
        async with self.lock:
            # Unloading may have finished while this tick waited for the lock.
            if self.stopping:return
            self._reset_budget()
            readings,actual=self._readings()
            now=dt_util.utcnow().timestamp()
            for role,pending in list(self.pending.items()):
                if actual.get(role) is pending["state"]:
                    self.pending.pop(role,None);self.failures.pop("feedback_"+role,None)
                elif now-pending["since"]>=15:
                    self.failures["feedback_"+role]=role.title()+" has not confirmed its requested state"
            expired=[key for key,value in self.overrides.items() if value.get("until",0)<=now]
            for key in expired:self.overrides.pop(key)
            if expired:await self._persist(required=False)
            self.current=plan(self.settings,readings,actual,dt_util.now(),set(self.owned),self.overrides,self.water["used"],set(self.held))
            await self._hold(actual)
            if self.water["until"]:
                # Budget was reserved at start, so don't count this pulse twice.
                block=watering_block(self.settings,readings,1,max(0,self.water["used"]-1))
                if now>=self.water["until"] or block:
                    await self._stop_water("Watering stopped: "+(block or "deadline"))
            elif "pump" in self.owned:
                await self._stop_water("Retrying pump stop")
            # After any watering stop, keep-running devices go first so another device's failure cannot delay them.
            for role in self.current.release:await self._release(role)
            for role in KEEP_RUNNING:
                if role in self.current.desired and self.settings["entities"][role]:
                    await self._set_output(role,self.current.desired[role],force=role in self.current.force_off)
            for role,wanted in self.current.desired.items():
                if role not in KEEP_RUNNING and self.settings["entities"][role]:
                    await self._set_output(role,wanted,force=role in self.current.force_off)
            slot=self.current.water_slot
            if slot and slot!=self.water["last_slot"] and not self.water["until"]:
                try:await self._start_water(self.settings["irrigation"]["seconds"],"Scheduled watering",slot)
                except ValueError as err:self.failures["watering"]=str(err)
            self.current.alerts.update({"control_"+key:value for key,value in self.failures.items()})
            await self._alerts()
        self._publish()

    async def _dismiss_alert(self):
        await self.hass.services.async_call("persistent_notification","dismiss",{"notification_id":f"ha_greenhouse_{self.entry.entry_id}"},blocking=True)

    async def _alerts(self):
        now=dt_util.utcnow().timestamp()
        active=self.current.alerts
        cleared=(set(self.alert_onset)|set(self.alert_last_sent)|self.acknowledged)-set(active)
        for key in cleared:
            self.alert_onset.pop(key,None);self.alert_last_sent.pop(key,None);self.acknowledged.discard(key)
        for key in active:self.alert_onset.setdefault(key,now)
        if cleared:await self._persist()
        a=self.settings["alerts"]
        if not active and cleared:
            await self._dismiss_alert()
            if a["recovery"]:self.event("All monitored conditions recovered")
        if not a["enabled"] or now<self.snoozed_until:return
        due=[key for key in active if key not in self.acknowledged and now-self.alert_onset[key]>=a["delay_seconds"] and now-self.alert_last_sent.get(key,0)>=a["repeat_minutes"]*60]
        if not due:return
        message="\n".join(active[key] for key in due)
        for key in due:self.alert_last_sent[key]=now
        await self._persist()
        await self.hass.services.async_call("persistent_notification","create",{"notification_id":f"ha_greenhouse_{self.entry.entry_id}","title":self.entry.title+" needs attention","message":message},blocking=True)
        if action:=a["notify_action"]:
            domain,service=action.split(".",1)
            if self.hass.services.has_service(domain,service):
                try:
                    await self.hass.services.async_call(domain,service,{"title":self.entry.title,"message":message,"data":{"tag":f"ha_greenhouse_{self.entry.entry_id}","url":"/ha-greenhouse-control"}},blocking=True)
                except Exception as err:_LOGGER.warning("HA Greenhouse mobile notification failed: %s",err)
        self.event(message,"warning")

    def snapshot(self):
        readings,actual=self._readings()
        current=self.current
        return {"entry_id":self.entry.entry_id,"title":self.entry.title,"settings":deepcopy(self.settings),
            "metrics":current.metrics if current else {},"profile":current.profile if current else "Day",
            "devices":{role:{"entity_id":self.settings["entities"][role],"on":actual.get(role),"owned":role in self.owned,"reason":current.reasons.get(role,"Not controlled") if current else "Starting"} for role in CHANNELS},
            "alerts":[{"key":key,"message":message,"since":self.alert_onset.get(key),"acknowledged":key in self.acknowledged} for key,message in (current.alerts.items() if current else [])],
            "overrides":deepcopy(self.overrides),"water":dict(self.water),"water_block":current.water_block if current else "Starting",
            "snoozed_until":self.snoozed_until,"events":list(reversed(self.events[-100:])),
            "timezone":self.hass.config.time_zone,"entity_ids":dict(self.entity_ids)}

    async def async_shutdown(self):
        """Home Assistant is stopping: do not strand a device mid-rest."""
        self.stopping=True
        async with self.lock:
            await self._release_all()

    async def async_stop(self):
        self.stopping=True
        if self.refresh_task and self.refresh_task is not asyncio.current_task():
            self.refresh_task.cancel()
        for unsub in self.unsubscribers:unsub()
        if hasattr(self,"_unsub_sources"):self._unsub_sources()
        async with self.lock:
            await self._release_all()
            await self._stop_water("Controller unloading")
            for role,entity in list(self.owned.items()):
                if role in self.held and not self._held_off(role):continue
                await self._set_output(role,False,entity=entity,force=True)
            await self._persist(required=False)
        self.listeners.clear()
