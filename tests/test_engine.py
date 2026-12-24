"""Behavioral tests of real control decisions, limits and failure paths."""
import math
import unittest
from datetime import datetime, timezone
from copy import deepcopy

from support import engine as e


def now(h=12,m=0,day=17):return datetime(2026,12,day,h,m,tzinfo=timezone.utc)
def config(**kwargs):
    mapping={key:"switch."+key for key in ("light","heater","humidifier","pump")}
    mapping.update(exhaust="fan.exhaust",circulation="fan.circulation",temperature="sensor.temp",humidity="sensor.rh",outside_temperature="sensor.outside",outside_humidity="sensor.outside_rh",co2="sensor.co2")
    mapping.update(kwargs.pop("entities",{}))
    return e.validate({"entities":mapping,**kwargs})
def readings(t=22,rh=60,ot=10,oh=50):
    return {"temperature":e.Reading(t,"°C"),"humidity":e.Reading(rh,"%"),"outside_temperature":e.Reading(ot,"°C"),"outside_humidity":e.Reading(oh,"%"),"co2":e.Reading(500,"ppm")}


class EngineTests(unittest.TestCase):
    def test_camera_assignments_validate(self):
        self.assertEqual(e.validate({"additional_cameras": ["camera.second"]})["additional_cameras"], ["camera.second"])
        for patch in ({"additional_cameras": "camera.second"}, {"additional_cameras": ["sensor.bad"]}, {"additional_cameras": ["camera.same", "camera.same"]}, {"entities": {"camera": "camera.same"}, "additional_cameras": ["camera.same"]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                e.validate(patch)

    def test_dashboard_units_default_to_imperial_and_validate(self):
        self.assertEqual(config()["display_units"], "Imperial")
        self.assertEqual(config(display_units="Metric")["display_units"], "Metric")
        for value in ("Kelvin", None, 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                config(display_units=value)

    def test_selected_vpd_sensor_overrides_calculation(self):
        s=config(entities={"vpd":"sensor.vpd", "outside_vpd":"sensor.outside_vpd"})
        r=readings();r.update(vpd=e.Reading(1.73,"kPa"),outside_vpd=e.Reading(850,"Pa"))
        result=e.plan(s,r,{},now(),set())
        self.assertEqual(result.metrics["vpd"],1.73)
        self.assertAlmostEqual(result.metrics["outside_vpd"],.85)
        self.assertIn("vpd",result.alerts)

    def test_no_vpd_source_uses_calculated_value(self):
        result=e.plan(config(),readings(t=25,rh=60),{},now(),set())
        self.assertAlmostEqual(result.metrics["vpd"],1.2671,places=3)

    def test_invalid_selected_vpd_is_not_silently_replaced(self):
        s=config(entities={"vpd":"sensor.vpd"})
        for value in (e.Reading(1,"kPa",99999),e.Reading("unavailable","kPa"),e.Reading(-1,"kPa"),e.Reading(1,"%")):
            r=readings();r["vpd"]=value
            result=e.plan(s,r,{},now(),set())
            self.assertIsNone(result.metrics["vpd"])
            self.assertIn("missing_vpd",result.alerts)

    def test_temperature_notifications_follow_selected_units(self):
        self.assertIn("°F",e.plan(config(),readings(t=50),{},now(),set()).alerts["temperature"])
        self.assertIn("°C",e.plan(config(display_units="Metric"),readings(t=50),{},now(),set()).alerts["temperature"])

    def test_first_install_has_no_automatic_side_effects(self):
        p=e.plan(config(),readings(),{},now(),set())
        self.assertEqual(p.desired,{})
        self.assertIsNone(p.water_slot)

    def test_air_vpd_reference_and_saturation(self):
        self.assertAlmostEqual(e.psychrometrics(25,60)["vpd"],1.267111,delta=.0001)

    def test_dew_point_and_absolute_humidity_reference(self):
        p=e.psychrometrics(25,60)
        self.assertAlmostEqual(p["dew_point"],16.7,delta=.1)
        self.assertAlmostEqual(p["absolute_humidity"],13.81,delta=.05)
        self.assertEqual(e.psychrometrics(25,100)["vpd"],0)

    def test_zero_rh_does_not_divide_by_zero(self):
        p=e.psychrometrics(20,0)
        self.assertIsNone(p["dew_point"])
        self.assertEqual(p["absolute_humidity"],0)

    def test_temperature_units_and_stale_data(self):
        self.assertAlmostEqual(e.temperature(e.Reading(77,"°F"),300),25)
        for r in (e.Reading(25,"K"),e.Reading(25,"°C",301),e.Reading(float("nan"),"°C")):
            self.assertIsNone(e.temperature(r,300))

    def test_invalid_humidity_cannot_drive_equipment(self):
        s=config(enabled=True,climate={"enabled":True})
        for value,unit in [(101,"%"),(-1,"%"),(50,"kPa"),(float("nan"),"%")]:
            r=readings();r["humidity"]=e.Reading(value,unit)
            p=e.plan(s,r,{"heater":True},now(),{"heater"})
            self.assertFalse(p.desired["heater"])
            self.assertIn("missing_humidity",p.alerts)

    def test_overnight_schedule_boundaries(self):
        light={"start":"20:00","hours":10}
        for h,m,want in [(19,59,False),(20,0,True),(0,0,True),(5,59,True),(6,0,False)]:
            with self.subTest(h=h,m=m):self.assertEqual(e.light_phase(now(h,m),light),want)

    def test_zero_and_24_hour_photoperiods(self):
        for h in range(24):
            self.assertFalse(e.light_phase(now(h),{"start":"06:00","hours":0}))
            self.assertTrue(e.light_phase(now(h),{"start":"06:00","hours":24}))

    def test_profiles_follow_schedule_and_can_be_forced(self):
        s=config();self.assertEqual(e.plan(s,readings(),{},now(23),set()).profile,"Night")
        s=e.validate({"climate":{"profile":"Day"}},s)
        self.assertEqual(e.plan(s,readings(),{},now(23),set()).profile,"Day")

    def test_heat_hysteresis(self):
        s=config(enabled=True,climate={"enabled":True})
        self.assertTrue(e.plan(s,readings(19),{},now(),set()).desired["heater"])
        self.assertFalse(e.plan(s,readings(19.7),{},now(),set()).desired["heater"])
        self.assertTrue(e.plan(s,readings(19.7),{"heater":True},now(),set()).desired["heater"])
        self.assertFalse(e.plan(s,readings(20.1),{"heater":True},now(),set()).desired["heater"])

    def test_cooling_stops_heater_and_humidifier_without_waiting(self):
        s=config(enabled=True,climate={"enabled":True})
        p=e.plan(s,readings(30,20),{"heater":True,"humidifier":True},now(),{"heater","humidifier"})
        self.assertTrue(p.desired["exhaust"])
        self.assertFalse(p.desired["heater"])
        self.assertFalse(p.desired["humidifier"])
        self.assertTrue({"heater","humidifier"}<=p.force_off)

    def test_humidity_ventilation_needs_drier_outside_air(self):
        s=config(enabled=True,climate={"enabled":True})
        self.assertTrue(e.plan(s,readings(24,85,10,95),{},now(),set()).desired["exhaust"])
        self.assertFalse(e.plan(s,readings(24,85,30,95),{},now(),set()).desired["exhaust"])

    def test_humidity_ventilation_is_blocked_when_cold(self):
        p=e.plan(config(enabled=True,climate={"enabled":True}),readings(18,90,5,50),{},now(),set())
        self.assertFalse(p.desired["exhaust"])
        self.assertTrue(p.desired["heater"])

    def test_co2_ventilation_is_opt_in(self):
        r=readings();r["co2"]=e.Reading(2500,"ppm")
        s=config(enabled=True,climate={"enabled":True})
        self.assertFalse(e.plan(s,r,{},now(),set()).desired["exhaust"])
        s=e.validate({"climate":{"ventilate_co2_above":2000}},s)
        self.assertTrue(e.plan(s,r,{},now(),set()).desired["exhaust"])

    def test_pausing_releases_only_owned_outputs(self):
        p=e.plan(config(),readings(),{"heater":True,"light":True},now(),{"heater"})
        self.assertFalse(p.desired["heater"])
        self.assertNotIn("light",p.desired)

    def test_manual_override_works_while_auto_is_paused(self):
        s=config();over={"light":{"mode":"on","until":now().timestamp()+1800}}
        p=e.plan(s,readings(),{"light":True},now(),{"light"},over)
        self.assertTrue(p.desired["light"])
        self.assertNotIn("light",p.force_off)

    def test_expired_manual_override_releases_owned_light(self):
        p=e.plan(config(),readings(),{"light":True},now(),{"light"},{"light":{"mode":"on","until":now().timestamp()-1}})
        self.assertFalse(p.desired["light"])

    def test_manual_heat_cannot_defeat_high_temperature_guard(self):
        over={"heater":{"mode":"on","until":now().timestamp()+600}}
        p=e.plan(config(),readings(35),{},now(),set(),over)
        self.assertFalse(p.desired["heater"])

    def test_manual_heat_requires_valid_climate_sensors(self):
        r=readings();r["temperature"]=e.Reading("unavailable","°C")
        p=e.plan(config(),r,{},now(),set(),{"heater":{"mode":"on","until":now().timestamp()+600}})
        self.assertFalse(p.desired["heater"])

    def test_manual_exhaust_interlocks_heater(self):
        s=config(enabled=True,climate={"enabled":True})
        p=e.plan(s,readings(18),{},now(),set(),{"exhaust":{"mode":"on","until":now().timestamp()+600}})
        self.assertTrue(p.desired["exhaust"])
        self.assertFalse(p.desired["heater"])

    def test_cold_outside_rh_comparison(self):
        p=e.plan(config(),readings(25,60,5,90),{},now(),set())
        self.assertAlmostEqual(p.metrics["outside_adjusted_rh"],24.79,delta=.1)

    def test_bounded_watering_requires_configured_reservoir_by_default(self):
        s=config()
        self.assertEqual(e.watering_block(s,readings(),10,0),"Reservoir sensor required")

    def test_watering_limits_and_invalid_numbers(self):
        s=config(irrigation={"require_reservoir":False})
        for duration in [-1,0,31,float('nan'),float('inf'),True]:
            self.assertTrue(e.watering_block(s,readings(),duration,0))
        self.assertEqual(e.watering_block(s,readings(),10,115),"Daily watering budget reached")
        self.assertFalse(e.watering_block(s,readings(),10,110))

    def test_leak_and_reservoir_interlocks(self):
        s=config(entities={"leak":"binary_sensor.leak","reservoir_empty":"binary_sensor.empty"})
        r=readings();r.update(leak=e.Reading("off"),reservoir_empty=e.Reading("off"))
        self.assertFalse(e.watering_block(s,r,10,0))
        r["leak"]=e.Reading("on");self.assertEqual(e.watering_block(s,r,10,0),"Leak detected")
        r["leak"]=e.Reading("off");r["reservoir_empty"]=e.Reading("on")
        self.assertEqual(e.watering_block(s,r,10,0),"Reservoir empty")
        r["reservoir_empty"]=e.Reading("unavailable")
        self.assertTrue(e.watering_block(s,r,10,0))

    def test_soil_target_skips_watering_and_rejects_raw_adc(self):
        s=config(entities={"soil_moisture":"sensor.soil"},irrigation={"require_reservoir":False})
        r=readings();r["soil_moisture"]=e.Reading(40,"%")
        self.assertEqual(e.watering_block(s,r,10,0),"Soil moisture already at target")
        r["soil_moisture"]=e.Reading(20,"%")
        self.assertFalse(e.watering_block(s,r,10,0))
        r["soil_moisture"]=e.Reading(20,"V")
        self.assertTrue(e.watering_block(s,r,10,0))

    def test_water_slots_across_midnight_and_date(self):
        i={"start":"20:00","end":"06:00","interval_minutes":120}
        self.assertIsNone(e.water_slot(now(19),i))
        self.assertEqual(e.water_slot(now(20),i),"2026-12-17:0")
        self.assertEqual(e.water_slot(now(1,day=18),i),"2026-12-17:2")
        self.assertIsNone(e.water_slot(now(6,day=18),i))

    def test_dst_fallback_bucket_does_not_duplicate(self):
        # Same wall-clock slot has the same key regardless of fold/UTC offset.
        i={"start":"00:00","end":"04:00","interval_minutes":60}
        self.assertEqual(e.water_slot(now(1).replace(fold=0),i),e.water_slot(now(1).replace(fold=1),i))

    def test_alerts_and_device_unavailability(self):
        r=readings(40,10);r["co2"]=e.Reading(3000,"ppm")
        p=e.plan(config(),r,{"heater":None},now(),set())
        self.assertTrue({"vpd","temperature","co2","unavailable_heater"}<=p.alerts.keys())

    def test_validation_rejects_unsafe_or_ambiguous_configuration(self):
        patches=[{"unknown":True},{"enabled":"false"},{"light":{"hours":float('nan')}},
          {"light":{"start":"25:00"}},{"entities":{"heater":"climate.house"}},
          {"entities":{"heater":"switch.same","pump":"switch.same"}},
          {"climate":{"day":{"heat":27,"cool":28}}},{"climate":{"day":{"rh_low":70,"rh_high":75}}},
          {"irrigation":{"seconds":60,"max_run_seconds":30}}, {"alerts":{"notify_action":"shell_command.anything"}},
          {"alerts":{"vpd_low":2,"vpd_high":1}},{"sensor_max_age_seconds":0}]
        for patch in patches:
            with self.subTest(patch=patch),self.assertRaises(ValueError):e.validate(patch)

    def test_enabled_device_requirements(self):
        for patch in [{"light":{"enabled":True}},{"climate":{"enabled":True}},{"irrigation":{"enabled":True}}]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):e.validate(patch)

    def test_defaults_are_not_mutated(self):
        a=config();a['climate']['day']['heat']=1
        self.assertEqual(config()['climate']['day']['heat'],20)

    def circ(self,**kwargs):
        return config(enabled=True,circulation={"enabled":True,**kwargs})

    def test_legacy_circulation_setting_migrates(self):
        legacy={"climate":{"enabled":False,"circulation":"Always"},"entities":{"circulation":"fan.circulation"}}
        s=e.validate(legacy)
        self.assertNotIn("circulation",s["climate"])
        self.assertEqual((s["circulation"]["mode"],s["circulation"]["enabled"]),("Always",False))
        self.assertIn("circulation",legacy["climate"])
        s=config(enabled=True,climate={"enabled":True,"circulation":"Day"})
        self.assertEqual((s["circulation"]["mode"],s["circulation"]["enabled"]),("Light period",True))
        self.assertFalse(e.validate({"climate":{"circulation":"Off"}})["circulation"]["enabled"])

    def test_circulation_modes_follow_the_clock(self):
        light={"start":"06:00","hours":16}
        for mode,h,want in [("Always",3,True),("Light period",12,True),("Light period",23,False),
                            ("Dark period",23,True),("Dark period",12,False)]:
            with self.subTest(mode=mode,h=h):
                self.assertIs(e.plan(self.circ(mode=mode),readings(),{},now(h),set()).desired["circulation"],want)
        window=self.circ(mode="Time window",start="22:00",end="02:00")
        for h,want in [(21,False),(22,True),(1,True),(2,False)]:
            with self.subTest(window=h):self.assertIs(e.plan(window,readings(),{},now(h),set()).desired["circulation"],want)

    def test_circulation_duty_cycle_is_anchored_to_period_start(self):
        s=self.circ(mode="Time window",start="08:00",end="20:00",on_minutes=10,off_minutes=20)
        for h,m,want in [(8,0,True),(8,9,True),(8,10,False),(8,29,False),(8,30,True),(19,59,False)]:
            with self.subTest(h=h,m=m):
                p=e.plan(s,readings(),{},now(h,m),set())
                self.assertIs(p.desired["circulation"],want)
                self.assertIn("Cycle running" if want else "Cycle resting",p.reasons["circulation"])

    def test_circulation_boosts_and_hysteresis(self):
        s=self.circ(mode="Time window",start="08:00",end="09:00",humidity_above=80,temperature_above=30,with_heater=False)
        self.assertFalse(e.plan(s,readings(22,79),{},now(12),set()).desired["circulation"])
        p=e.plan(s,readings(22,80),{},now(12),set())
        self.assertTrue(p.desired["circulation"]);self.assertIn("high humidity",p.reasons["circulation"])
        self.assertTrue(e.plan(s,readings(22,78),{"circulation":True},now(12),set()).desired["circulation"])
        self.assertFalse(e.plan(s,readings(22,76),{"circulation":True},now(12),set()).desired["circulation"])
        self.assertTrue(e.plan(s,readings(31,50),{},now(12),set()).desired["circulation"])

    def test_circulation_mixes_air_while_heating(self):
        s=config(enabled=True,climate={"enabled":True},circulation={"enabled":True,"mode":"Time window","start":"08:00","end":"09:00"})
        p=e.plan(s,readings(15,60),{},now(12),set())
        self.assertTrue(p.desired["heater"]);self.assertTrue(p.desired["circulation"])
        self.assertIn("heating",p.reasons["circulation"])
        s=e.validate({"circulation":{"with_heater":False}},s)
        self.assertFalse(e.plan(s,readings(15,60),{},now(12),set()).desired["circulation"])

    def test_circulation_runs_without_climate_sensors_or_control(self):
        s=self.circ(mode="Always")
        r=readings();del r["temperature"]
        self.assertTrue(e.plan(s,r,{},now(),set()).desired["circulation"])
        self.assertNotIn("circulation",e.plan(config(enabled=True,climate={"enabled":True}),readings(),{},now(),set()).desired)

    def test_circulation_override_is_not_blocked_by_missing_climate_sensors(self):
        r=readings();del r["humidity"]
        p=e.plan(config(),r,{},now(),set(),{"circulation":{"mode":"on","until":now().timestamp()+60}})
        self.assertTrue(p.desired["circulation"])

    def test_circulation_validation(self):
        for patch in [{"circulation":{"mode":"Sometimes"}},{"circulation":{"on_minutes":0}},{"circulation":{"off_minutes":-1}},
                      {"circulation":{"humidity_above":120}},{"circulation":{"temperature_above":"hot"}},{"circulation":{"start":"7:00"}},
                      {"circulation":{"enabled":True},"entities":{"circulation":""}}]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):config(**patch)


    def test_aeration_defaults_are_off_and_continuous(self):
        s=e.validate({"entities":{"aeration":"switch.air"}})
        self.assertFalse(s["aeration"]["enabled"])
        s=config(enabled=True,entities={"aeration":"switch.air"},aeration={"enabled":True})
        for h in (0,3,12,23):self.assertTrue(e.plan(s,{},{},now(h),set()).desired["aeration"])

    def test_aeration_cycle_ignores_sensors_and_climate(self):
        s=config(enabled=True,entities={"aeration":"switch.air"},aeration={"enabled":True,"on_minutes":10,"off_minutes":5})
        for m,want in [(0,True),(9,True),(10,False),(14,False),(15,True)]:
            with self.subTest(m=m):self.assertIs(e.plan(s,{},{},now(12,m),set()).desired["aeration"],want)

    def test_aeration_is_released_on_but_other_devices_off(self):
        s=config(entities={"aeration":"switch.air"})
        p=e.plan(s,readings(),{},now(),{"aeration","light"},held={"aeration"})
        self.assertEqual(p.release,{"aeration"});self.assertEqual(p.force_off,{"light"})
        # Owned but no longer held means an explicit stop still being retried.
        self.assertEqual(e.plan(s,readings(),{},now(),{"aeration"}).force_off,{"aeration"})

    def test_aeration_validation(self):
        for patch in [{"aeration":{"mode":"Sometimes"}},{"aeration":{"on_minutes":0}},{"aeration":{"off_minutes":None}},{"aeration":{"enabled":1}},
                      {"aeration":{"end":"25:00"}},{"aeration":{"enabled":True}},{"entities":{"aeration":"light.air"}},{"entities":{"aeration":"switch.pump"}}]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):config(**patch)


if __name__=='__main__':unittest.main()
