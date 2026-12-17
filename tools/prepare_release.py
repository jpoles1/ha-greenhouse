"""Set chosen GitHub metadata locally. This tool never performs network/Git writes."""
import argparse
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('owner');p.add_argument('repository');p.add_argument('--version',default='0.1.0');p.add_argument('--codeowner')
args=p.parse_args()
if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}',args.owner) or args.owner.upper()=='OWNER':p.error('Provide the real GitHub owner')
if not re.fullmatch(r'[A-Za-z0-9_.-]+',args.repository) or args.repository.upper()=='REPOSITORY':p.error('Provide the real repository name')
if not re.fullmatch(r'\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?',args.version):p.error('Use a semantic/PEP440 release version')
codeowner=(args.codeowner or args.owner).lstrip('@')
if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}',codeowner):p.error('Invalid code owner')
manifest=ROOT/'custom_components/ha_greenhouse/manifest.json'
data=json.loads(manifest.read_text(encoding='utf-8'))
data.update(version=args.version,documentation=f'https://github.com/{args.owner}/{args.repository}',issue_tracker=f'https://github.com/{args.owner}/{args.repository}/issues',codeowners=['@'+codeowner])
manifest.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
for name,pattern,replacement in [
 ('custom_components/ha_greenhouse/const.py',r'VERSION = "[^"]+"',f'VERSION = "{args.version}"'),
 ('custom_components/ha_greenhouse/frontend/panel.js',r"const VERSION='[^']+'",f"const VERSION='{args.version}'")]:
    path=ROOT/name;path.write_text(re.sub(pattern,replacement,path.read_text(encoding='utf-8')),encoding='utf-8')
print('Metadata prepared locally. Review the diff, rebuild the preview, and commit before pushing.')
