"""Dependency-free structure and publication-metadata checks."""
import argparse
import ast
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--release',action='store_true');args=p.parse_args()
base=ROOT/'custom_components/ha_greenhouse'
manifest=json.loads((base/'manifest.json').read_text(encoding='utf-8'))
hacs=json.loads((ROOT/'hacs.json').read_text(encoding='utf-8'))
assert manifest['domain']=='ha_greenhouse' and manifest['config_flow'] is True
assert set(manifest['dependencies']) == {'http','frontend','panel_custom','persistent_notification','websocket_api'}, 'Unexpected Home Assistant dependency'
assert hacs['name']=='HA Greenhouse'
assert len([x for x in (ROOT/'custom_components').iterdir() if x.is_dir() and x.name!='__pycache__'])==1
for file in ['__init__.py','config_flow.py','runtime.py','engine.py','websocket.py','sensor.py','switch.py','binary_sensor.py','number.py','select.py','time.py','frontend/panel.js','frontend/styles.css','translations/en.json','strings.json']:
    assert (base/file).is_file(),file
for path in base.rglob('*.py'):ast.parse(path.read_text(encoding='utf-8'),filename=str(path))
for path in base.rglob('*.json'):json.loads(path.read_text(encoding='utf-8'))
tree=ast.parse((base/'websocket.py').read_text(encoding='utf-8'))
for node in tree.body:
    if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name.startswith('ws_'):
        assert any(isinstance(d,ast.Attribute) and d.attr=='require_admin' for d in node.decorator_list),node.name
if args.release:
    assert 'OWNER/REPOSITORY' not in json.dumps(manifest),'Run prepare_release.py with your chosen GitHub repository first'
    assert manifest['codeowners'],'Set the real code owner before publication'
print('Repository structure, JSON/Python syntax and WebSocket admin guards checked.')
if 'OWNER/REPOSITORY' in manifest['documentation']:print('Publication metadata is intentionally pending the GitHub destination.')
