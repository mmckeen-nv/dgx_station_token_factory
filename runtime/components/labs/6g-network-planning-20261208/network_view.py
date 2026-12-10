"""Render overview and full view from the same saved coordinates and decisions."""
from pathlib import Path
from io import BytesIO
import hashlib
import json

from PIL import Image, ImageDraw, ImageFont
from plan_network import write_atomic
from receiver_evidence import replay
from ray_navigation import has_comparison, navigation


def poster(d, geometry):
    image = Image.new('RGB', (1000,580), '#172525')
    draw = ImageDraw.Draw(image)
    def font(n):
        return ImageFont.truetype('DejaVuSans.ttf', n)
    study = d.get('placement_study')
    selected = next((r for r in study['counts'] if r['count'] == study['selected_count']), None) if study else None
    base = d['history'][selected['baseline_step'] if selected else 0]
    final = d['history'][selected['final_step'] if selected else -1]
    draw.text((23,12), d['city'].title()+' street coverage',font=font(34),fill='#eff3e8')
    draw.text((26,60),f"{len(base['sites'])} active towers   /   {len(d['receivers'])} street samples   /   {d['frequency_hz']/1e9:g} GHz",font=font(18),fill='#adc2b3')
    xmin,ymin,xmax,ymax=d['bounds']
    for xoffset,r,title in [(22,base,'Starting network'),(514,final,'Optimized network')]:
        tile=Image.new('RGB',(460,420),'#172525')
        layer=ImageDraw.Draw(tile)
        scale = min(460 / ((xmax-xmin)*1.48), 400 / ((ymax-ymin)*1.21))
        def xy(p):
            x,y,*height = p
            z = height[0] if height else 0
            return (round(230+scale*(.78*x+.625*y)),
                    round(227+scale*(.40*x-.50*y-.77*z)))
        for road, heights in zip(d['roads'], geometry['road_z']):
            if len(road)>1:
                layer.line([xy([*p,z]) for p,z in zip(road,heights)],fill='#53685e',width=1)
        objects=[]
        for rings,(base_z,height) in zip(d['buildings'],geometry['envelopes']):
            box=rings[0]
            depth=sum(.625*x-.78*y for x,y in box)/len(box)
            objects.append((depth,'building',(rings,base_z,height)))
        for i,p in enumerate(d['receivers']):
            objects.append((.625*p[0]-.78*p[1], 'sample', (p,r['served'][i])))
        for sid in r['sites']:
            p=d['sites'][sid]
            objects.append((.625*p[0]-.78*p[1], 'tower', p))
        for _,kind,record in sorted(objects,key=lambda o:o[0]):
            if kind=='building':
                rings,z,h=record
                floor=[xy([*p,z]) for p in rings[0]]
                roof=[xy([*p,z+h]) for p in rings[0]]
                for j in range(1,len(roof)):
                    layer.polygon([floor[j-1],floor[j],roof[j],roof[j-1]],fill='#4b605d')
                layer.polygon(roof,fill='#83938c')
                for hole in rings[1:]:
                    layer.polygon([xy([*p,z+h]) for p in hole],fill='#2c403a')
            elif kind=='sample':
                p,served=record;x,y=xy(p)
                layer.ellipse((x-2,y-2,x+2,y+2),fill='#53d0b0' if served else '#dc917d')
            else:
                x,y=xy(record);layer.line([xy([*record[:2],record[2]-12]),(x,y)],fill='#f8dd86',width=2)
                layer.polygon([(x,y-4),(x+3,y),(x,y+3),(x-3,y)],fill='#ffe391')
        image.paste(tile,(xoffset,94))
        percent=100*(r['train']+r['holdout'])/len(d['receivers'])
        draw.text((xoffset,527),f'{title}   {percent:.1f}%',font=font(21),fill='#e7eece')
    buf=BytesIO();image.save(buf,format='PNG');return buf.getvalue()


def scene_geometry(plan):
    root = Path(__file__).resolve().parent
    city_name = plan['city']
    if not city_name.isalpha():
        raise ValueError('Invalid city identifier')
    raw = (root/'data-v2'/(city_name + '.json')).read_bytes()
    if hashlib.sha256(raw).hexdigest() != plan['city_sha256']:
        raise ValueError('3D city differs from the traced geometry')
    city = json.loads(raw)
    terrain = city['terrain']
    return {
        'terrain': {k: terrain[k] for k in ('bounds','nx','ny','heights_m')},
        'road_z': [[round(p[2], 2) for p in road['points_m']] for road in city['roads']],
        'envelopes': [[b['base_z_m'], b['height_m']] for b in city['buildings']],
    }


def publish(plan,out,source=None):
    geometry = scene_geometry(plan)
    receiver_data = replay(plan,out,source)
    preview = poster(plan,geometry)
    sha = hashlib.sha256(preview).hexdigest()
    data = json.dumps(plan,separators=(',',':'),allow_nan=False)
    page = Path(__file__).with_name('network.html').read_text()
    library = Path(__file__).with_name('network_scene.bundle.js').read_text()
    geometry = json.dumps(geometry, separators=(',', ':'), allow_nan=False)
    page = page.replace('__RECEIVER_CONTROLS__',Path(__file__).with_name('receiver_replay.js').read_text())
    page = page.replace('__RECEIVER_DATA__',json.dumps(receiver_data,separators=(',', ':'),allow_nan=False))
    page = page.replace('__SCENE_LIBRARY__',library).replace('__SCENE_GEOMETRY__',geometry)
    page = page.replace('__LINKS_SHA__',plan['links_sha256']).replace('__PLAN_SHA__',hashlib.sha256(data.encode()).hexdigest())
    page = page.replace('__POSTER_SHA__',sha).replace('__PLAN__',data.replace('<','\\u003c'))
    # Keep the original propagation controls available even when a worker's
    # evolving analysis panels have a syntax error in their shared JS module.
    aerial_name=plan['city']+'.jpg'
    aerial=Path(__file__).parent/'data-v2'/'imagery'/aerial_name
    image_dir=out.parent/'imagery'
    if aerial.is_file() and not image_dir.is_symlink() and not (image_dir/aerial_name).exists():
        image_dir.mkdir(exist_ok=True)
        write_atomic(image_dir/aerial_name,aerial.read_bytes())
    comparison = has_comparison(out.parent)
    page = page.replace('__RAY_NAVIGATION__',navigation(comparison))
    if comparison:
        write_atomic(out.parent/'ray-paths.html',Path(__file__).with_name('ray-paths.html').read_bytes())
    write_atomic(out/'plan.json',data.encode())
    write_atomic(out/'preview.png',preview)
    write_atomic(out/'index.html',page.encode())
