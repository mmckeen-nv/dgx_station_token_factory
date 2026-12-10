"""Label only the operator-owned baseline while the agent owns its next release."""
from pathlib import Path
import json,html
w=Path.home()/'work/autonomous-fleet-20261027/workers/openclaw-06'
r=w/'workspace/deliverables/job-000015';p=r/'tire-studio.html';s=p.read_text()
marker='id="design-origin"'
if marker in s:raise SystemExit()
assert 'OpenSCAD geometry is an operator-provided embodiment' in s
data=json.loads((r/'raw/spoke_geometry_sensitivity.json').read_bytes())
rows=' · '.join(f'{int(x["N_spokes"])} spokes: {float(x["F_N_per_mm"]):.2f}' for x in data)
note=f'''<aside {marker} style="margin:16px 0;border-left:3px solid #a9d47e;padding:8px 16px;background:#142530"><b>Design origin: operator baseline</b><br>This CAD is the reference tire. OpenClaw’s saved flat-ground study at 25 mm displacement returned {html.escape(rows)} N/mm of tire width (E = 0.8 MPa). This is a spoke-count study, not a new spoke topology. The baseline viewer’s separate six runs use E = 10 MPa; their loads are not a matched comparison to this study.</aside>'''
q=p.with_suffix('.pending');q.write_text(s.replace('<nav aria-label=',note+'<nav aria-label=',1));q.replace(p)
