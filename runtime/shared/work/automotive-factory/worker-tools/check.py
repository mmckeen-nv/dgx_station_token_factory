from pathlib import Path
import json,sys,tempfile
from engine import load_plan
candidate=Path(sys.argv[1]) if len(sys.argv)>1 else Path('C:/Swarm/work/windows-01/deliverables/job-000000/automotive-factory/automotive-plan.json')
try:
 with tempfile.TemporaryDirectory() as tmp:
  folder=Path(tmp);(folder/'automotive-plan.json').write_bytes(candidate.read_bytes());plan=load_plan(folder)
 print('PASS',candidate,len(plan['network']['recipes']),'recipes',len(plan['floor']['routes']),'material routes')
except Exception as exc:
 print('REJECT',candidate,type(exc).__name__,str(exc))
 if any(term in str(exc) for term in ('Each material edge','Missing item-specific physical routes','purchased','material path','fixed aisle','material router')):
  print('To compile the connections implied by your saved BOM, run this in the candidate directory using a fresh filename: factory-route "'+candidate.name+'" next-validated-layout.json --from-recipes')
  print('Resolve any reported ambiguous suppliers or disconnected aisles, run factory-check next-validated-layout.json, then review and publish your passing candidate yourself.')
 sys.exit(1)
