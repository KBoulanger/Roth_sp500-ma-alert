"""Rebuild offline shared-source pins and the local midday wrapper integrity hash."""
import hashlib
import json
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]
FILES=('send_spy_ma_telegram.py','short_report.py','joint_strategy.py','joint_runtime.py',
       'joint_state_seed.json','top7_basket.json','household_policy.py')
manifest={'purpose':'Offline review only; Claude must merge and re-pin production revision and hashes',
          'files':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in FILES}}
(ROOT/'monitor/review_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
p=ROOT/'monitor/moc_reminder.py'
digest=hashlib.sha256((ROOT/'monitor/monitor.py').read_bytes()).hexdigest()
s=re.sub("EXPECTED_MONITOR_SHA256 = '[^']+'",f"EXPECTED_MONITOR_SHA256 = '{digest}'",p.read_text())
p.write_text(s)
