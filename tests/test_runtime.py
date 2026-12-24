"""Exercise the real runtime with fake HA transport, storage and a fixed clock.

This is not an HA server test: the adapter's decisions and command ordering are
real, while state/service/event/storage objects are controlled test doubles.
"""
import asyncio
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import importlib
from types import SimpleNamespace,ModuleType
from unittest.mock import patch
import unittest

from support import engine, const
from test_engine import config


clock=SimpleNamespace(now=datetime(2026,12,17,12,tzinfo=timezone.utc))
stores={}

class FakeStore:
    def __init__(self,hass,version,key):self.hass=hass;self.key=key
    async def async_load(self):return deepcopy(stores.get(self.key))
    async def async_save(self,value):
        stores[self.key]=deepcopy(value);self.hass.order.append(('save',deepcopy(value)))

def fake_module(name,**attrs):
    obj=ModuleType(name)
    for key,val in attrs.items():setattr(obj,key,val)
    return obj

stubs={
 'homeassistant':fake_module('homeassistant'),
 'homeassistant.core':fake_module('homeassistant.core',callback=lambda f:f),
 'homeassistant.helpers':fake_module('homeassistant.helpers'),
 'homeassistant.helpers.event':fake_module('homeassistant.helpers.event',async_track_state_change_event=lambda *a:lambda:None,async_track_time_interval=lambda *a:lambda:None),
 'homeassistant.helpers.storage':fake_module('homeassistant.helpers.storage',Store=FakeStore),
 'homeassistant.util':fake_module('homeassistant.util'),
 'homeassistant.util.dt':fake_module('homeassistant.util.dt',utcnow=lambda:clock.now,now=lambda:clock.now),
}
stubs['homeassistant.util'].dt=stubs['homeassistant.util.dt']
with patch.dict('sys.modules',stubs):runtime_module=importlib.import_module('gt_test.runtime')
Runtime=runtime_module.GreenhouseRuntime

class FakeServices:
    def __init__(self,hass):self.hass=hass;self.calls=[];self.fail=set();self.no_feedback=set();self.notifications={}
    def has_service(self,domain,service):return domain in ('switch','fan','light','persistent_notification','notify')
    async def async_call(self,domain,service,data,blocking=True):
        self.calls.append((domain,service,deepcopy(data)));self.hass.order.append(('service',domain,service,deepcopy(data)))
        if domain=='persistent_notification':
            if service=='create':self.notifications[data['notification_id']]=data['message']
            else:self.notifications.pop(data['notification_id'],None)
        elif domain in ('switch','fan','light'):
            entity=data['entity_id']
            if entity in self.fail:raise RuntimeError('Simulated device transport error')
            if entity not in self.no_feedback:self.hass.set(entity,'on' if service=='turn_on' else 'off')

class FakeHass:
    def __init__(self):
        self.states={};self.order=[];self.services=FakeServices(self);self.config=SimpleNamespace(time_zone='UTC')
        self.config_entries=SimpleNamespace(async_update_entry=lambda entry,options:setattr(entry,'options',deepcopy(options)))
    def set(self,id,state,unit=''):
        self.states[id]=SimpleNamespace(state=str(state),attributes={'unit_of_measurement':unit},last_reported=clock.now,last_updated=clock.now)

class FakeEntry:
    entry_id='test-entry';title='Test Greenhouse';data={}
    def __init__(self,settings):self.options=settings;self.tasks=[]
    def async_create_background_task(self,hass,coro,name):
        task=asyncio.create_task(coro,name=name);self.tasks.append(task);return task


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stores.clear();clock.now=datetime(2026,12,17,12,tzinfo=timezone.utc)
        self.hass=FakeHass();self.runtimes=[]
        for role in const.CHANNELS:self.hass.set(('fan.' if role in ('exhaust','circulation') else 'switch.')+role,'off')
        for id,value,unit in [('sensor.temp',22,'°C'),('sensor.rh',60,'%'),('sensor.outside',10,'°C'),('sensor.outside_rh',50,'%'),('sensor.co2',500,'ppm')]:self.hass.set(id,value,unit)

    def make(self,**patch):
        rt=Runtime(self.hass,FakeEntry(config(**patch)));self.runtimes.append(rt);return rt

    async def asyncTearDown(self):
        for rt in self.runtimes:
            await rt.async_stop()
            for task in rt.entry.tasks:
                if not task.done():task.cancel()
            await asyncio.gather(*rt.entry.tasks,return_exceptions=True)

    async def test_initial_setup_does_not_toggle_existing_light(self):
        self.hass.set('switch.light','on');rt=self.make();await rt.async_start()
        self.assertFalse([c for c in self.hass.services.calls if c[0]=='switch'])
        self.assertEqual(self.hass.states['switch.light'].state,'on')

    async def test_persist_override_and_expire_after_elapsed_time(self):
        rt=self.make();await rt.async_start()
        await rt.async_command('override',{'channel':'light','mode':'on','seconds':60})
        self.assertEqual(self.hass.states['switch.light'].state,'on')
        clock.now+=timedelta(seconds=61);await rt.async_tick()
        self.assertEqual(self.hass.states['switch.light'].state,'off')
        self.assertFalse(rt.overrides)

    async def test_manual_override_remains_on_across_ticks(self):
        rt=self.make();await rt.async_start();await rt.async_command('override',{'channel':'light','mode':'on','seconds':300})
        await rt.async_tick();self.assertEqual(self.hass.states['switch.light'].state,'on')

    async def test_adopting_existing_on_state_persists_ownership(self):
        rt=self.make();self.hass.set('switch.light','on');await rt.async_start()
        await rt.async_command('override',{'channel':'light','mode':'on','seconds':60})
        self.assertEqual(stores['ha_greenhouse.test-entry']['owned']['light'],'switch.light')

    async def test_heat_cycle_limit_and_guard_override(self):
        rt=self.make(enabled=True,climate={'enabled':True});self.hass.set('sensor.temp',18,'°C');await rt.async_start()
        self.assertEqual(self.hass.states['switch.heater'].state,'on')
        self.hass.set('sensor.temp',21,'°C');await rt.async_tick()
        self.assertEqual(self.hass.states['switch.heater'].state,'on')
        self.hass.set('sensor.temp',40,'°C');await rt.async_tick()
        self.assertEqual(self.hass.states['switch.heater'].state,'off')

    async def test_failed_off_command_retains_ownership_for_retry(self):
        rt=self.make();await rt.async_start();await rt.async_command('override',{'channel':'light','mode':'on','seconds':10})
        self.hass.services.fail.add('switch.light');clock.now+=timedelta(seconds=11);await rt.async_tick()
        self.assertIn('light',rt.owned);self.assertIn('light',rt.failures)
        self.hass.services.fail.clear();await rt.async_tick()
        self.assertEqual(self.hass.states['switch.light'].state,'off');self.assertNotIn('light',rt.owned)

    async def test_no_feedback_does_not_release_ownership(self):
        rt=self.make();await rt.async_start();await rt.async_command('override',{'channel':'light','mode':'on','seconds':10})
        self.hass.services.no_feedback.add('switch.light');clock.now+=timedelta(seconds=11);await rt.async_tick()
        self.assertIn('light',rt.owned)

    async def test_missing_device_feedback_is_reported(self):
        rt=self.make();await rt.async_start();self.hass.services.no_feedback.add('switch.light')
        await rt.async_command('override',{'channel':'light','mode':'on','seconds':300})
        clock.now+=timedelta(seconds=16);await rt.async_tick()
        self.assertIn('control_feedback_light',rt.current.alerts)

    async def test_stop_intent_survives_unavailable_device(self):
        rt=self.make();await rt.async_start();self.hass.set('switch.light','unavailable')
        await rt.async_command('stop',{})
        self.assertIn('light',rt.owned)
        self.hass.set('switch.light','on');await rt.async_tick()
        self.assertEqual(self.hass.states['switch.light'].state,'off')

    async def test_mapping_change_stops_old_owned_device_first(self):
        rt=self.make();self.hass.set('switch.new_light','off');await rt.async_start()
        await rt.async_command('override',{'channel':'light','mode':'on','seconds':60})
        await rt.async_configure({'entities':{'light':'switch.new_light'}})
        self.assertEqual(self.hass.states['switch.light'].state,'off')
        self.assertEqual(rt.settings['entities']['light'],'switch.new_light')
        self.assertNotIn('light',rt.overrides)

    async def test_failed_remapping_stop_preserves_previous_mapping(self):
        rt=self.make();self.hass.set('switch.new_light','off');await rt.async_start()
        await rt.async_command('override',{'channel':'light','mode':'on','seconds':60});self.hass.services.fail.add('switch.light')
        with self.assertRaises(ValueError):await rt.async_configure({'entities':{'light':'switch.new_light'}})
        self.assertEqual(rt.settings['entities']['light'],'switch.light')

    async def test_manual_watering_deadline_is_saved_before_pump_on(self):
        rt=self.make(irrigation={'require_reservoir':False});await rt.async_start()
        await rt.async_command('water',{'seconds':10})
        on_index=next(i for i,x in enumerate(self.hass.order) if x[0]=='service' and x[1:3]==('switch','turn_on') and x[3]['entity_id']=='switch.pump')
        previous=[x[1] for x in self.hass.order[:on_index] if x[0]=='save'][-1]
        self.assertGreater(previous['water']['until'],clock.now.timestamp());self.assertEqual(previous['water']['used'],10)
        self.assertEqual(self.hass.states['switch.pump'].state,'on')

    async def test_watering_stops_at_deadline(self):
        rt=self.make(irrigation={'require_reservoir':False});await rt.async_start();await rt.async_command('water',{'seconds':10})
        clock.now+=timedelta(seconds=11);await rt.async_tick()
        self.assertEqual(self.hass.states['switch.pump'].state,'off');self.assertEqual(rt.water['until'],0)

    async def test_slow_climate_service_does_not_queue_pump_deadline(self):
        rt=self.make(enabled=True,climate={'enabled':True},irrigation={'require_reservoir':False});await rt.async_start()
        await rt.async_command('water',{'seconds':1})
        original=self.hass.services.async_call;gate=asyncio.Event()
        async def delayed(domain,service,data,blocking=True):
            if data.get('entity_id')=='fan.exhaust' and service=='turn_on':await gate.wait()
            await original(domain,service,data,blocking)
        self.hass.services.async_call=delayed
        self.hass.set('sensor.temp',35,'°C');tick=asyncio.create_task(rt.async_tick())
        try:
            await asyncio.sleep(1.1)
            self.assertEqual(self.hass.states['switch.pump'].state,'off')
        finally:
            gate.set();await tick

    async def test_watering_rejected_when_interlock_unknown(self):
        self.hass.set('binary_sensor.empty','unavailable')
        rt=self.make(entities={'reservoir_empty':'binary_sensor.empty'});await rt.async_start()
        with self.assertRaises(ValueError):await rt.async_command('water',{'seconds':10})
        self.assertFalse([c for c in self.hass.services.calls if c[1]=='turn_on'])

    async def test_watering_stops_when_leak_becomes_active(self):
        self.hass.set('binary_sensor.leak','off')
        rt=self.make(entities={'leak':'binary_sensor.leak'},irrigation={'require_reservoir':False});await rt.async_start();await rt.async_command('water',{'seconds':10})
        self.hass.set('binary_sensor.leak','on');await rt.async_tick()
        self.assertEqual(self.hass.states['switch.pump'].state,'off')

    async def test_water_budget_cannot_be_exceeded_by_manual_commands(self):
        rt=self.make(irrigation={'require_reservoir':False,'max_daily_seconds':30});await rt.async_start()
        rt.water['used']=25
        with self.assertRaises(ValueError):await rt.async_command('water',{'seconds':10})

    async def test_nan_watering_never_starts_a_pump(self):
        rt=self.make(irrigation={'require_reservoir':False});await rt.async_start()
        with self.assertRaises(ValueError):await rt.async_command('water',{'seconds':float('nan')})
        self.assertFalse(rt.water['until'])

    async def test_interrupted_watering_is_stopped_not_resumed(self):
        rt=self.make(irrigation={'require_reservoir':False});await rt.async_start();await rt.async_command('water',{'seconds':10})
        saved=deepcopy(stores['ha_greenhouse.test-entry']);await rt.async_stop()
        stores['ha_greenhouse.test-entry']=saved;self.hass.set('switch.pump','on')
        recovered=self.make(irrigation={'require_reservoir':False});await recovered.async_start()
        self.assertEqual(self.hass.states['switch.pump'].state,'off');self.assertEqual(recovered.water['used'],10)
        self.assertEqual(recovered.water['until'],0)

    async def test_one_pulse_per_window_slot_across_ticks(self):
        rt=self.make(enabled=True,irrigation={'enabled':True,'require_reservoir':False});await rt.async_start()
        clock.now+=timedelta(seconds=11);await rt.async_tick();await rt.async_tick()
        starts=[c for c in self.hass.services.calls if c[:2]==('switch','turn_on') and c[2]['entity_id']=='switch.pump']
        self.assertEqual(len(starts),1)

    async def test_settings_pause_stops_running_pulse(self):
        rt=self.make(enabled=True,irrigation={'enabled':True,'require_reservoir':False});await rt.async_start()
        await rt.async_configure({'enabled':False})
        self.assertEqual(self.hass.states['switch.pump'].state,'off')

    async def test_alerts_require_sustained_condition_and_support_ack(self):
        rt=self.make(alerts={'enabled':True,'delay_seconds':10,'repeat_minutes':1});await rt.async_start()
        self.hass.set('sensor.temp',40,'°C');await rt.async_tick()
        self.assertFalse(self.hass.services.notifications)
        clock.now+=timedelta(seconds=11);await rt.async_tick();self.assertTrue(self.hass.services.notifications)
        await rt.async_command('acknowledge',{});self.assertFalse(self.hass.services.notifications)
        clock.now+=timedelta(seconds=61);await rt.async_tick();self.assertFalse(self.hass.services.notifications)

    async def test_snooze_suppresses_delivery_without_hiding_issue(self):
        rt=self.make(alerts={'enabled':True,'delay_seconds':10});await rt.async_start()
        await rt.async_command('snooze',{'minutes':60});self.hass.set('sensor.temp',40,'°C');await rt.async_tick()
        clock.now+=timedelta(seconds=11);await rt.async_tick()
        self.assertFalse(self.hass.services.notifications);self.assertTrue(rt.current.alerts)

    async def test_recovery_clears_persisted_acknowledgement(self):
        rt=self.make(alerts={'enabled':True,'delay_seconds':10});await rt.async_start()
        self.hass.set('sensor.temp',40,'°C');await rt.async_tick();await rt.async_command('acknowledge',{})
        self.assertIn('temperature',stores['ha_greenhouse.test-entry']['acknowledged'])
        self.hass.set('sensor.temp',22,'°C');await rt.async_tick()
        self.assertNotIn('temperature',stores['ha_greenhouse.test-entry']['acknowledged'])

    async def test_cross_greenhouse_actuator_assignment_is_rejected(self):
        rt=self.make();self.hass.data={'ha_greenhouse':{'runtimes':{'other-entry':SimpleNamespace(settings=config())}}}
        with self.assertRaises(ValueError):await rt.async_start()

    async def test_stop_command_stops_all_mapped_devices(self):
        rt=self.make();await rt.async_start();self.hass.set('switch.light','on');self.hass.set('switch.heater','on')
        await rt.async_command('stop',{})
        self.assertEqual(self.hass.states['switch.light'].state,'off');self.assertEqual(self.hass.states['switch.heater'].state,'off')

    async def test_storage_failure_blocks_activation_but_not_stop_requests(self):
        rt=self.make();await rt.async_start()
        async def broken_save(value):raise OSError('Simulated full disk')
        rt.store.async_save=broken_save
        with self.assertRaises(OSError):await rt.async_command('override',{'channel':'light','mode':'on','seconds':60})
        self.assertEqual(self.hass.states['switch.light'].state,'off')
        self.hass.set('switch.light','on')
        await rt.async_command('stop',{})
        self.assertEqual(self.hass.states['switch.light'].state,'off')

    async def test_settings_and_commands_reject_invalid_targets(self):
        rt=self.make();await rt.async_start()
        with self.assertRaises(ValueError):await rt.async_configure({'entities':{'heater':'switch.does_not_exist'}})
        with self.assertRaises(ValueError):await rt.async_command('override',{'channel':'heater','mode':'on','seconds':7200})
        with self.assertRaises(ValueError):await rt.async_command('water',{'seconds':True})


    def air(self,**patch):
        """12:00 is the start of a run; 12:10-12:15 is a rest."""
        return self.make(**{'enabled':True,'entities':{'aeration':'switch.aeration'},'aeration':{'enabled':True,'on_minutes':10,'off_minutes':5},**patch})
    def air_state(self):return self.hass.states['switch.aeration'].state
    async def resting(self,**patch):
        rt=self.air(**patch);await rt.async_start();clock.now+=timedelta(minutes=10);await rt.async_tick()
        self.assertEqual(self.air_state(),'off');return rt

    async def test_aeration_cycles_regardless_of_climate_switching_limit(self):
        rt=self.air(climate={'min_cycle_seconds':1800});await rt.async_start();self.assertEqual(self.air_state(),'on')
        clock.now+=timedelta(minutes=10);await rt.async_tick();self.assertEqual(self.air_state(),'off')
        clock.now+=timedelta(minutes=5);await rt.async_tick();self.assertEqual(self.air_state(),'on')
        self.assertFalse([x for x in rt.events if 'Aeration' in x['message']])

    async def test_pausing_during_rest_leaves_air_on_then_lets_go(self):
        for patch in ({'enabled':False},{'aeration':{'enabled':False}}):
            with self.subTest(patch=patch):
                clock.now=datetime(2026,12,17,12,tzinfo=timezone.utc);rt=await self.resting()
                await rt.async_configure(patch);self.assertEqual(self.air_state(),'on')
                self.assertFalse(rt.held);self.assertNotIn('aeration',rt.owned)
                self.hass.set('switch.aeration','off');await rt.async_tick();self.assertEqual(self.air_state(),'off')

    async def test_unload_and_shutdown_during_rest_leave_air_on(self):
        for method in ('async_stop','async_shutdown'):
            with self.subTest(method=method):
                clock.now=datetime(2026,12,17,12,tzinfo=timezone.utc);rt=await self.resting()
                await getattr(rt,method)();self.assertEqual(self.air_state(),'on')
                await rt.async_tick();self.assertEqual(self.air_state(),'on')
                self.assertFalse(stores['ha_greenhouse.test-entry']['held'])

    async def test_tick_waiting_on_unload_does_not_restart_the_rest(self):
        rt=await self.resting();await rt.lock.acquire()
        stop=asyncio.create_task(rt.async_stop());await asyncio.sleep(0)
        rt.stopping=False;tick=asyncio.create_task(rt.async_tick());await asyncio.sleep(0);rt.stopping=True
        rt.lock.release();await stop;await tick
        self.assertEqual(self.air_state(),'on')

    async def test_stop_all_turns_air_off_and_keeps_it_off(self):
        rt=self.air();await rt.async_start();await rt.async_command('stop',{})
        self.assertEqual(self.air_state(),'off')
        await rt.async_tick();await rt.async_stop();self.assertEqual(self.air_state(),'off')

    async def test_failed_stop_all_keeps_retrying_off(self):
        rt=self.air();await rt.async_start();self.hass.services.fail.add('switch.aeration')
        await rt.async_command('stop',{});self.assertEqual(self.air_state(),'on')
        self.hass.services.fail.clear();await rt.async_tick();self.assertEqual(self.air_state(),'off')

    async def test_manual_off_is_respected_until_it_ends(self):
        rt=self.air();await rt.async_start()
        await rt.async_command('override',{'channel':'aeration','mode':'off','seconds':600})
        await rt.async_configure({'enabled':False});self.assertEqual(self.air_state(),'off')
        await rt.async_stop();self.assertEqual(self.air_state(),'off')
        recovered=self.air(enabled=False);await recovered.async_start();self.assertEqual(self.air_state(),'off')
        clock.now+=timedelta(seconds=601);await recovered.async_tick();self.assertEqual(self.air_state(),'on')

    async def test_manual_off_on_an_idle_pump_does_not_start_it_later(self):
        rt=self.air(enabled=False);await rt.async_start()
        await rt.async_command('override',{'channel':'aeration','mode':'off','seconds':60})
        clock.now+=timedelta(seconds=61);await rt.async_tick();self.assertEqual(self.air_state(),'off')

    async def test_unavailable_pump_is_left_on_once_it_returns(self):
        rt=await self.resting();self.hass.set('switch.aeration','unavailable')
        await rt.async_configure({'enabled':False});self.assertIn('aeration',rt.held)
        self.assertIn('control_aeration',rt.current.alerts)
        await rt.async_stop();recovered=self.air(enabled=False);self.hass.set('switch.aeration','off')
        await recovered.async_start();self.assertEqual(self.air_state(),'on');self.assertFalse(recovered.held)

    async def test_crash_during_rest_recovers_when_paused(self):
        await self.resting();recovered=self.air(enabled=False);await recovered.async_start()
        self.assertEqual(self.air_state(),'on')

    async def test_unmapping_leaves_air_on_and_replacing_stops_the_old_device(self):
        rt=await self.resting();await rt.async_configure({'aeration':{'enabled':False},'entities':{'aeration':''}})
        self.assertEqual(self.air_state(),'on');self.assertFalse(rt.held)
        clock.now=datetime(2026,12,17,12,tzinfo=timezone.utc);self.hass.set('switch.new_air','off')
        rt=self.air();await rt.async_start();await rt.async_configure({'entities':{'aeration':'switch.new_air'}})
        self.assertEqual(self.air_state(),'off');self.assertEqual(self.hass.states['switch.new_air'].state,'on')

    async def test_dead_air_pump_can_be_replaced(self):
        rt=self.air();await rt.async_start();self.hass.set('switch.new_air','off');self.hass.set('switch.aeration','unavailable')
        await rt.async_configure({'entities':{'aeration':'switch.new_air'}})
        self.assertEqual(self.hass.states['switch.new_air'].state,'on');self.assertNotIn('aeration',rt.failures)

    async def test_storage_failure_does_not_cut_air(self):
        rt=await self.resting(light={'enabled':True})
        async def broken_save(value):raise OSError('Simulated full disk')
        rt.store.async_save=broken_save;self.hass.set('switch.light','off');clock.now+=timedelta(minutes=5)
        with self.assertRaises(OSError):await rt.async_tick()
        self.assertEqual(self.air_state(),'on')

    async def test_mapping_an_air_pump_does_not_switch_it(self):
        for state in ('on','off'):
            self.hass.set('switch.aeration',state);rt=self.air(enabled=False);await rt.async_start();await rt.async_stop()
            self.assertEqual(self.air_state(),state)


if __name__=='__main__':unittest.main()
