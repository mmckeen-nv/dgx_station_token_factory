"""Repair the compact Windows Earth Observation entry from its saved numerical grids."""
import json
import math
from pathlib import Path
import re
import sys

def load_grid(root, name, layer='heights'):
    data = json.loads((root/'data'/name).read_bytes())
    n = data['grid_n']
    values = data[layer]
    if layer == 'accumulation':
        if len(values) != n or any(len(row) != n for row in values):
            raise ValueError('Invalid flow grid')
    elif len(values) != n*n:
        raise ValueError(f'Invalid dimensions in {name}')
    return data

def sampled(grid, side):
    n = grid['grid_n']
    indices = [min(n-1, int((i+.5)*n/side)) for i in range(side)]
    values = [grid['heights'][row*n+col] for row in indices for col in indices]
    if not all(v is None or math.isfinite(v) for v in values):
        raise ValueError('Nonfinite sample')
    valid = [v for v in values if v is not None]
    return {**{k:grid[k] for k in ('north','south','east','west','units') if k in grid},
            'grid_n':side, 'source_grid_n':n,'heights':values,'min_m':min(valid),'max_m':max(valid)}

def repair(root):
    path = root/'index.html'
    original = path.read_bytes()
    html = original.decode('utf-8-sig')
    if 'data-eo-shader-repair' in html and 'data-eo-grid-repair="1"' in html:
        return
    # Link shared uniforms with identical precision across both shader stages.
    html=html.replace('uniform float uExag;', 'uniform mediump float uExag;')
    html=html.replace('gl.linkProgram(prog); gl.useProgram(prog);', "gl.linkProgram(prog); if (!gl.getProgramParameter(prog,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog)); gl.useProgram(prog);")
    html=html.replace('<head>', '<head><meta data-eo-shader-repair>',1)
    if 'data-eo-grid-repair="1"' in html:
        tmp=path.with_suffix('.shader-repair.tmp')
        tmp.write_text(html,encoding='utf-8')
        if path.read_bytes()!=original:raise RuntimeError('Worker saved a newer entry; retry')
        tmp.replace(path)
        return
    mesh_meta = re.search(r'^const MESH\s*=\s*(.*);\s*$', html, re.M)
    if not mesh_meta or 'const ERR_GRID' not in html:
        raise ValueError('Unrecognized terrain entry')
    meta = json.loads(mesh_meta[1])
    if isinstance(meta,list) or meta.get('heights'):
        raise ValueError('This repair applies to the compact entry with missing grids')
    elev = load_grid(root,'sample_grid.json')
    error = load_grid(root,'downsample_error_grid.json')
    if any(elev[k]!=error[k] or elev[k]!=meta[k] for k in ('north','south','east','west')):
        raise ValueError('Terrain bounds disagree')
    side = min(180,elev['grid_n'],error['grid_n'])
    mesh = sampled(elev,side)
    flow=load_grid(root,'flow_accumulation_540.json','accumulation')
    layers={'MESH':mesh,'SGRID':mesh,'ERR_GRID':sampled(error,side),
            'SLOPE_GRID':sampled(load_grid(root,'slope_grid.json'),side),
            'ASPECT_GRID':sampled(load_grid(root,'aspect_grid.json'),side),
            'FLOW':{**{k:elev[k] for k in ('north','south','east','west')},**flow}}
    for name, value in layers.items():
        expr='MESH' if name=='SGRID' else json.dumps(value,separators=(',',':'),allow_nan=False)
        html,count=re.subn(r'^const '+name+r'\s*=\s*.*;\s*$',lambda m:'const '+name+' = '+expr+';',html,count=1,flags=re.M)
        if count!=1:raise ValueError('Missing grid declaration '+name)
    # The original shared hover listener looked up latitude-independent row zero.
    html=re.sub(r'const eVal = id===.*? : elev;', 'const eVal = SGRID.heights[Math.min(SGRID.grid_n-1,Math.max(0,Math.floor((SGRID.north-lat)/(SGRID.north-SGRID.south)*SGRID.grid_n)))*SGRID.grid_n+Math.min(SGRID.grid_n-1,Math.max(0,Math.floor((lon-SGRID.west)/(SGRID.east-SGRID.west)*SGRID.grid_n)))];', html)
    html=html.replace('All heights are measured source elevations, block-averaged to 1080x1080.',f'The display mesh uses {side}×{side} samples from the saved {elev["grid_n"]}×{elev["grid_n"]} elevation grid. Map probes use the display sampling.')
    # The mirrored mesh export can be truncated. Offer the actual source used here.
    html=html.replace('href="data/mesh.json">mesh.json','href="data/sample_grid.json">mesh source elevation grid')
    html=html.replace('<head>','<head><meta data-eo-grid-repair="1">',1)
    if len(html.encode())>8*1024**2:raise ValueError('Entry exceeds publication size')
    if path.read_bytes()!=original:raise RuntimeError('Worker saved a newer entry; retry')
    temp=path.with_suffix('.grid-repair.tmp');temp.write_text(html,encoding='utf-8');temp.replace(path)
    print('Restored six terrain layers from saved files:',elev['grid_n'],'source cells per side,',side,'display cells per side.')
if __name__=='__main__':
    repair(Path(sys.argv[1]) if len(sys.argv)>1 else Path('C:/Swarm/work/windows-03/deliverables/job-000000'))
