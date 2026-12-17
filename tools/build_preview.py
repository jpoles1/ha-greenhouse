"""Build a credential-free, self-contained preview of the actual bundled panel."""
from pathlib import Path
import importlib.util
import json
import sys
import types

ROOT=Path(__file__).resolve().parents[1]
pkg=types.ModuleType('preview_engine');pkg.__path__=[str(ROOT/'custom_components/ha_greenhouse')];sys.modules[pkg.__name__]=pkg
from preview_engine.const import DEFAULTS, CHANNELS
from copy import deepcopy
settings=deepcopy(DEFAULTS)
settings['entities'].update({key:('fan.' if key in ('exhaust','circulation') else 'switch.')+key for key in CHANNELS})
settings['entities'].update(temperature='sensor.greenhouse_temperature',humidity='sensor.greenhouse_humidity',outside_temperature='sensor.outside_temperature',outside_humidity='sensor.outside_humidity',co2='sensor.greenhouse_co2',vpd='sensor.greenhouse_vpd',outside_vpd='sensor.outside_vpd',power='sensor.light_power',energy='sensor.light_energy',reservoir_empty='binary_sensor.empty',leak='binary_sensor.leak')
data={
 'entry_id':'preview-greenhouse','title':'Greenhouse','settings':settings,
 'metrics':{'temperature':24.6,'humidity':64,'vpd':1.12,'co2':612,'outside_temperature':11.2,'outside_humidity':78,'outside_vpd':.29,'dew_point':17.4,'outside_dew_point':7.5,'absolute_humidity':14.5,'outside_absolute_humidity':7.9,'outside_adjusted_rh':34},
 'profile':'Day','devices':{role:{'entity_id':settings['entities'][role],'on':role=='light','owned':False,'reason':'Not controlled'} for role in CHANNELS},
 'alerts':[],'overrides':{},'water':{'until':0,'day':'2026-12-17','used':0,'last_slot':''},'water_block':'',
 'snoozed_until':0,'events':[{'time':'2026-12-17T12:00:00Z','message':'Preview initialized · no real devices are connected','level':'info'}],
 'timezone':'America/New_York','entity_ids':{'vpd':'sensor.greenhouse_vpd','outside_vpd':'sensor.outside_vpd'},
}
mock=r'''
const seed=__DATA__;const calls=[];let listener=null;const states={};
function put(id,state,unit=''){states[id]={entity_id:id,state:String(state),attributes:{friendly_name:id.replace(/^[^.]+\./,'').replaceAll('_',' '),unit_of_measurement:unit},last_updated:new Date().toISOString()};}
for(const [key,value]of Object.entries(seed.metrics)){const id=seed.settings.entities[key];if(id)put(id,value,key.includes('temperature')?'°C':key.includes('vpd')?'kPa':key==='co2'?'ppm':'%');}
for(const role of Object.keys(seed.devices))put(seed.devices[role].entity_id,seed.devices[role].on?'on':'off');
put('binary_sensor.empty','off');put('binary_sensor.leak','off');put('sensor.light_power',256.5,'W');put('sensor.light_energy',2.17,'kWh');
function merge(a,b){for(const [k,v]of Object.entries(b))if(v&&typeof v==='object'&&!Array.isArray(v))merge(a[k],v);else a[k]=v;}
const hass={states,config:{time_zone:'America/New_York'},services:{notify:{mobile_app_preview_phone:{}}},hassUrl:path=>path,
 connection:{connected:true,async subscribeMessage(fn,msg){listener=fn;fn(structuredClone(seed));return ()=>{listener=null;};}},
 async callWS(msg){
   if(msg.type==='ha_greenhouse/status')return {entries:[structuredClone(seed)]};
   calls.push(structuredClone(msg));const v=msg.values||{};
   if(msg.command==='configure'){
     if(v.light&&(!Number.isFinite(v.light.hours??seed.settings.light.hours)||(v.light.hours??0)>24||(v.light.hours??0)<0))throw Error('Light hours must be from 0 to 24');
     if(v.climate?.day?.heat>= (v.climate?.day?.cool??seed.settings.climate.day.cool)-1)throw Error('Cooling threshold must be at least 2°C above heating target');
     merge(seed.settings,v);
   }
   if(msg.command==='override'){
     if(v.mode==='auto')delete seed.overrides[v.channel];else seed.overrides[v.channel]={mode:v.mode,until:Date.now()/1000+v.seconds};
     if(v.mode!=='auto'){seed.devices[v.channel].on=v.mode==='on';put(seed.devices[v.channel].entity_id,v.mode==='on'?'on':'off');}
   }
   if(msg.command==='water'){
     if(v.seconds>seed.settings.irrigation.max_run_seconds)throw Error('Maximum watering pulse exceeded');
     seed.water.until=Date.now()/1000+v.seconds;seed.water.used+=v.seconds;seed.devices.pump.on=true;
   }
   if(msg.command==='stop'){seed.settings.enabled=false;seed.overrides={};seed.water.until=0;for(const d of Object.values(seed.devices))d.on=false;}
   if(msg.command==='snooze')seed.snoozed_until=Date.now()/1000+v.minutes*60;
   if(msg.command==='acknowledge')seed.alerts.forEach(a=>a.acknowledged=true);
   seed.events.unshift({time:new Date().toISOString(),message:'Simulated '+msg.command,level:'info'});
   listener?.(structuredClone(seed));return structuredClone(seed);
 },
 async callApi(method,path){const u=new URL('http://preview/'+path),ids=u.searchParams.get('filter_entity_id').split(','),end=Date.parse(u.searchParams.get('end_time')),start=Date.parse(u.pathname.split('/period/')[1]);return ids.map(id=>Array.from({length:220},(_,i)=>{const t=start+(end-start)*i/219;const base=Number(states[id]?.state)||0;return {entity_id:id,last_changed:new Date(t).toISOString(),state:id==='switch.light'?(i%100<70?'on':'off'):String(base+Math.sin(i/24)*(base>300?50:base>50?5:base>10?1.3:.1))};}));}
};
const panel=document.createElement('ha-greenhouse-panel');panel._demo=true;document.querySelector('#mount').append(panel);panel.panel={config:{version:'0.1.0'}};panel.hass=hass;
window.demo={panel,hass,seed,calls,put};
'''.replace('__DATA__',json.dumps(data,ensure_ascii=False))
js=(ROOT/'custom_components/ha_greenhouse/frontend/panel.js').read_text(encoding='utf-8')
css=(ROOT/'custom_components/ha_greenhouse/frontend/styles.css').read_text(encoding='utf-8')
# Embed the CSS instead of loading an HA static route in this offline preview.
js=js.replace('<link rel="stylesheet" href="/ha_greenhouse_static/styles.css?v=${VERSION}">','<style>'+css+'</style>')
html='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HA Greenhouse Integration — Simulated Preview</title><style>body{margin:0;background:#0d1510}#mount{height:100vh}</style><div id="mount"></div><script>'+js+'</script><script>'+mock+'</script></html>'
(ROOT/'docs').mkdir(exist_ok=True)
(ROOT/'docs/preview.html').write_text(html,encoding='utf-8')
tests=(ROOT/'tests/browser_checks.js').read_text(encoding='utf-8') if (ROOT/'tests/browser_checks.js').exists() else ''
(ROOT/'dist').mkdir(exist_ok=True)
(ROOT/'dist/browser-test.html').write_text(html.replace('</html>','<script>'+tests+'</script></html>'),encoding='utf-8')
print('Built preview and browser test page')
