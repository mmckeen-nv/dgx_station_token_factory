"""Publish a compact, immutable reader for the two Quantum Lab experiment formats."""
import argparse
import hashlib
import io
import json
import math
import os
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
LIMIT = 4 * 1024**2


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    if path.is_symlink() or path.stat().st_size > LIMIT:
        raise ValueError(f"Unsupported source {path.name}")
    return path.read_bytes()


def write(path, data):
    if path.is_file() and not path.is_symlink() and path.stat().st_size == len(data) and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(), 0o644)
    os.replace(f.name, path)


def topology(raw):
    vals = raw['records']
    if not 0 < len(vals) == raw['records_count'] <= 2048:
        raise ValueError("Invalid topology table")
    rows = []
    for r in vals:
        if r['topology'] not in ('star', 'chain', 'ring'):
            raise ValueError('Unknown topology')
        row = [r['n_qubits'], r['depth'], r['noise_p'], r['topology'], r['mc_trials'],
               r['fidelity_mean'], r['min_fidelity'], r['max_fidelity'], r['fidelity_std']]
        if not all(math.isfinite(v) for i, v in enumerate(row) if i != 3) or not 0 <= row[6] <= row[5]+1e-12 or not row[5] <= row[7]+1e-12 <= 1.0000001 or row[4] < 1:
            raise ValueError('Invalid fidelity record')
        rows.append(row)
    if len(set(tuple(r[:4]) for r in rows)) != len(rows):
        raise ValueError('Repeated parameter combination')
    return dict(mode='topology', title='Fidelity under noise', subtitle='How closely do three connection patterns preserve the target state as circuit depth and noise change?', rows=rows,
                metric='State fidelity', cases=len(rows), trials=sum(r[4] for r in rows), norm=raw['max_normalization_error'])


def structure(raw, probe):
    shift = int(re.search(r'_s(\d+)_',raw['experiment']).group(1))
    rows = {}
    for line in probe.splitlines():
        m = re.match(r'^PROBE s(\d+) q=(\d+) rows_k2\.\.(\d+): ([0-9, ]+)$',line)
        if m and int(m[1]) == shift:
            v = list(map(int, m[4].split(',')))
            if len(v) != int(m[3])-1: raise ValueError('Incomplete per-row sweep')
            rows[int(m[2])] = v
    if not rows: raise ValueError('Missing probe rows')
    key = f's{shift}_q{min(rows)}_to_q{max(rows)}'
    totals = raw['new_totals'][key]
    if sorted(rows) != list(range(min(rows),max(rows)+1)) or totals != [sum(rows[q]) for q in sorted(rows)]:
        raise ValueError('Probe and result totals disagree')
    return dict(mode='structure', title='Counting the exterior band', subtitle='Does a closed-form count reproduce the exhaustive search over the simulator’s integer grid?', shift=shift,
                rows=rows, turn=int(raw['turn']), passed=bool(raw['guards_true']), wall=raw['wall_s'])


def latest(job, mode):
    pattern = '*monte_carlo*topology*results.json' if mode == 'topology' else 'results_z*_shift*_law.json'
    for p in sorted(job.glob(pattern), key=lambda f: f.stat().st_mtime_ns, reverse=True):
        try:
            content = read(p); raw = json.loads(content); refs = [(p.name, content)]
            if mode == 'structure':
                name = raw['probe_file']
                if not re.fullmatch(r'z\d+_probe\.txt',name): continue
                proof = read(job/name)
                data = structure(raw, proof.decode())
                refs.append((name, proof))
            else:
                data = topology(raw)
            return data, refs
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
            continue
    raise ValueError(f'No complete {mode} experiment in {job}')


def poster(data):
    im = Image.new('RGB',(1056,620),'#f7f5ec')
    d = ImageDraw.Draw(im)
    serif='/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf'
    sans='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    def label(x,y,t,size=18,ink='#252339',font=sans):
        d.text((x,y),str(t),fill=ink,font=ImageFont.truetype(font,size))
    ink='#292440';accent='#7352ac';line='#bfbac7'
    label(54,36,'Quantum Lab',24,ink,serif)
    label(691,45,'CLASSICAL SIMULATION',16,ink)
    d.line((54,87,1002,87),fill=ink,width=2)
    label(52,105,data['title'],55,ink,serif)
    if data['mode']=='topology':
        keys=max(tuple(r[:3]) for r in data['rows']);rs=sorted([r for r in data['rows'] if tuple(r[:3])==keys],key=lambda r:r[3])
        label(54,203,f'{keys[0]} qubits   /   depth {keys[1]}   /   noise parameter {keys[2]:g}',23)
        low=min(r[6] for r in rs);low=1-max(.005,math.ceil((1-low)*200)/200)
        x=lambda v:246+int((min(v,1)-low)/(1-low)*680)
        for i,r in enumerate(rs):
            y=314+i*83;label(56,y-20,r[3].title(),25)
            d.line((246,y,926,y),fill=line,width=1)
            d.line((x(r[6]),y,x(r[7]),y),fill=accent,width=6)
            for value in [r[6],r[7]]:d.line((x(value),y-10,x(value),y+10),fill=accent,width=3)
            d.ellipse((x(r[5])-9,y-9,x(r[5])+9,y+9),fill=ink)
        label(246,530,f'{100*low:.1f}%',19);label(872,530,'100%',19)
        note='State fidelity  ·  mean and observed range'
    else:
        q=max(data['rows']);vals=data['rows'][q];shift=data['shift']
        label(54,203,f'Shift {shift}   /   q = {q}   /   {sum(vals):,} qualifying cells',23)
        n=len(vals);x=73;w=900/n
        for i,v in enumerate(vals):
            h=v/max(vals)*200;d.rectangle((x+i*w,501-h,x+(i+1)*w-6,501),fill=accent if i+2>q else ink)
        d.line((65,503,983,503),fill=ink,width=2);label(65,516,'k = 2',19);label(913,516,str(n+1),19)
        note='Qualifying grid cells in each row k'
    label(54,573,note,18)
    buf=io.BytesIO();im.save(buf,format='PNG',optimize=True);return buf.getvalue()


def publish(job, mode):
    data, refs=latest(job,mode)
    out=job/'quantum-review'
    if out.is_symlink(): raise ValueError('Invalid review destination')
    out.mkdir(exist_ok=True)
    template=(HERE/'review.html').read_bytes()
    key=sha(b''.join(c for _,c in refs)+template+HERE.joinpath('build_review.py').read_bytes())
    stamp=out/'.source'
    if stamp.is_file() and stamp.read_text()==key and all((out/p).is_file() for p in ['index.html','preview.png',*(n for n,_ in refs)]):
        return
    data['sources']=[dict(name=n,sha256=sha(content)) for n,content in refs]
    data['task']=job.name
    pic=poster(data)
    page=template.decode().replace('Q_POSTER_HASH',sha(pic)).replace('Q_DATA',json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c'))
    for n,content in refs: write(out/n,content)
    write(out/'preview.png',pic)
    write(out/'index.html',page.encode())
    write(stamp,key.encode())
    print(json.dumps(dict(task=job.name,sources=data['sources'],mode=mode,poster=sha(pic))))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('job',type=Path);p.add_argument('mode',choices=['topology','structure'])
    a=p.parse_args();publish(a.job.resolve(),a.mode)
