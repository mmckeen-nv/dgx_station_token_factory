"""Present saved ESOL predictions and select the most recently published complete report."""
from collections import defaultdict
from functools import lru_cache
import csv
import html
import json
import math
from pathlib import Path, PurePosixPath
import re


@lru_cache(maxsize=8)
def manifest_entry(path):
    try:
        if path.stat().st_size > 2*1024**2:
            return None
        manifest = json.loads(path.read_bytes())
        entry = manifest.get('entrypoint')
        if not entry:
            files = manifest.get('artifact_manifest', manifest).get('artifacts', [])
            if any(isinstance(f,dict) and f.get('path')=='index.html' for f in files):
                entry = 'index.html'
        if isinstance(entry, str) and PurePosixPath(entry).name == 'index.html':
            return entry
    except (OSError, ValueError, AttributeError):
        pass
    return None


STRATIFIED = 'raw/holdout_with_stratification.csv'


def stratified_report(text):
    return 'Scaffold Family Size Error Stratification' in text and 'Complexity correlation' in text


@lru_cache(maxsize=8)
def standalone_report(path):
    if path.stat().st_size > 4*1024**2:
        return False
    text=path.read_text(errors='replace')
    return bool(re.search(r'<(?:table|svg|canvas)\b',text,re.I) and
                not re.search(r'''<(?:script|img|link)\b[^>]*\b(?:src|href)=["'](?!data:)''',text,re.I))


def select(catalog, rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[row[4]][row[1]] = row
    candidates = []
    for task, assets in groups.items():
        manifest = assets.get('artifact-manifest.json')
        entry = manifest_entry(catalog.asset(manifest[0])[0]) if manifest else 'index.html'
        if entry in assets and assets[entry][2] == 'html':
            candidates.append(assets[entry])
    # The VM numbering reflects import order. Use the source file timestamp.
    for row in sorted(candidates, key=lambda r:(r[3],r[4]), reverse=True):
        identity, path, _, stamp, task, _, sha = row
        images = groups[task]
        # Legacy persistent overview pages have no evidence or poster and can
        # otherwise outlive every real study. A complete direct output needs both.
        if not any(name.startswith(('constellation/report-', 'raw/')) or name in
                   ('preview.png', 'plot_model_comparison.png') for name in images):
            continue
        if not any(n.startswith('constellation/report-') or n in ('preview.png','plot_model_comparison.png') for n in images):
            continue
        if not catalog.html_ready(identity) and not has_embedded_study(catalog.asset(identity)[0]):
            if not standalone_report(catalog.asset(identity)[0]):
                continue
        result = {'task':task, 'path':path, 'url':'/api/preview/'+identity, 'saved_at':stamp}
        images = groups[task]
        for name in (f'constellation/report-{sha}.png', 'preview.png', 'plot_model_comparison.png'):
            picture = images.get(name)
            if picture and picture[2] == 'image':
                result['thumbnail'] = {'path':name, 'url':'/api/preview/'+picture[0], 'task':task}
                return result
    return None


def records(text):
    if 'ESOL Scaffold Explorer' in text[:1000]:
        key='const D='
        if key in text:
            content=json.JSONDecoder().raw_decode(text.split(key,1)[1].lstrip())[0]
            rows=[[item.get('scaffold') if isinstance(item.get('scaffold'),str) else 'No scaffold',
                   item['mae_counts'],item['mae_morgan'],item['n_test']] for item in content['folds']]
            return 'scaffold', rows
    if 'ESOL Solubility Modeling' in text[:1000] and 'const DATA = ' in text:
        content=json.JSONDecoder().raw_decode(text.split('const DATA = ',1)[1].lstrip())[0]
        return 'molecule', [[d['cid'],d['y'],d['rf'],d['ridge'],d['hyb'],d['smiles']] for d in content]
    return '', []


def verified_records(text):
    try:
        kind, rows = records(text)
        if 0 < len(rows) <= 20000 and all(isinstance(r[0],str) and
            all(isinstance(v,(int,float)) and math.isfinite(v) for v in r[1:(4 if kind=='scaffold' else 5)]) for r in rows):
            return kind, rows
    except (ValueError, AttributeError, TypeError, KeyError):
        pass
    return '', []


@lru_cache(maxsize=8)
def has_embedded_study(path):
    return path.stat().st_size <= 12*1024**2 and bool(verified_records(path.read_text(errors='replace'))[1])


def select_for_retention(catalog):
    rows=catalog.db.execute("""select a.id,a.path,a.kind,a.mtime_ns,c.task,a.size,a.sha256
       from current_artifacts c join artifacts a on a.id=c.id where c.worker='ubuntu-03'""").fetchall()
    return select(catalog,rows)


def add_study_preview(catalog, task):
    """Render a missing poster from the exact saved results, within the VM import transaction."""
    import tempfile
    from PIL import Image, ImageDraw, ImageFont
    rows = dict(catalog.db.execute('select path,id from current_artifacts where worker=? and task=?',('ubuntu-03',task)))
    if 'preview.png' in rows or 'plot_model_comparison.png' in rows or not any(p.startswith('raw/') for p in rows):
        return
    manifest=rows.get('artifact-manifest.json')
    entry=manifest_entry(catalog.asset(manifest)[0]) if manifest else 'index.html'
    if entry not in rows:
        return
    index_path=catalog.asset(rows[entry])[0]
    if index_path.stat().st_size>4*1024**2:
        return
    poster = 'constellation/report-'+index_path.name+'.png'
    if poster in rows:
        return
    if STRATIFIED not in rows or not stratified_report(index_path.read_text(errors='replace')):
        # Small standalone reports without figures still get a readable, source-derived cover.
        import textwrap
        from html.parser import HTMLParser
        class Excerpt(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags=[];self.headings=[];self.lines=[]
            def handle_starttag(self,tag,attrs):
                if tag in ('h1','h2','p','small','td','th','script','style'):
                    self.tags.append(tag)
            def handle_endtag(self,tag):
                if tag in self.tags:self.tags=self.tags[:self.tags.index(tag)]
            def handle_data(self,raw):
                if not self.tags or self.tags[-1] in ('script','style'):return
                value=' '.join(raw.split())
                if value:(self.headings if self.tags[-1]=='h1' else self.lines).append(value)
        excerpt=Excerpt();excerpt.feed(index_path.read_text(errors='replace'))
        if not excerpt.headings or not excerpt.lines:return
        fontdir='/usr/share/fonts/truetype/dejavu/'
        title=ImageFont.truetype(fontdir+'DejaVuSerif.ttf',38)
        body=ImageFont.truetype(fontdir+'DejaVuSans.ttf',21)
        image=Image.new('RGB',(1000,600),'#f5f3ed');draw=ImageDraw.Draw(image)
        draw.text((40,24),'DRUG DISCOVERY',fill='#36514e',font=body)
        draw.line((40,60,960,60),fill='#213d3c',width=2);y=82
        for line in textwrap.wrap(excerpt.headings[0],40)[:3]:
            draw.text((40,y),line,font=title,fill='#142c30');y+=49
        for paragraph in excerpt.lines[:6]:
            y+=10
            for line in textwrap.wrap(paragraph,72):
                if y>540:break
                draw.text((40,y),line,font=body,fill='#36514e');y+=30
    else:
        with catalog.asset(rows[STRATIFIED])[0].open() as f:
            points=[(float(r['y_true']),float(r['y_pred_desc'])) for r in csv.DictReader(f)]
        if not points or not all(math.isfinite(v) for xy in points for v in xy):
            return
        image=Image.new('RGB',(1000,600),'#f5f3ed')
        draw=ImageDraw.Draw(image)
        def font(name,n):
            return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/'+name+'.ttf',n)
        label=font('DejaVuSans',17)
        draw.text((40,22),'DRUG DISCOVERY',fill='#36514e',font=label)
        draw.line((40,53,960,53),fill='#213d3c',width=2)
        draw.text((40,72),'Held-out scaffold errors',fill='#142c30',font=font('DejaVuSerif',46))
        draw.text((42,140),'Predicted versus measured solubility',fill='#42615c',font=label)
        lo=math.floor(min(min(xy) for xy in points));hi=max(lo+1,math.ceil(max(max(xy) for xy in points)))
        def X(v):return 90+490*(v-lo)/(hi-lo)
        def Y(v):return 485-278*(v-lo)/(hi-lo)
        draw.rectangle((45,177,625,543),fill='#fcfbf6',outline='#c7d1c9')
        for tick in range(lo,hi+1,max(1,math.ceil((hi-lo)/6))):
            draw.line((X(tick),207,X(tick),485),fill='#dce1d8')
            draw.line((90,Y(tick),580,Y(tick)),fill='#dce1d8')
            draw.text((X(tick),505),str(tick),font=label,fill='#56695f',anchor='mm')
            draw.text((70,Y(tick)),str(tick),font=label,fill='#56695f',anchor='mm')
        draw.line((90,485,580,207),fill='#a76d46',width=2)
        for truth,pr in points:
            x,y=X(truth),Y(pr);draw.ellipse((x-3,y-3,x+3,y+3),fill='#316f70')
        draw.text((670,195),'Mean absolute error',font=label,fill='#42615c')
        draw.text((670,235),f'{sum(abs(y-x) for x,y in points)/len(points):.3f}',font=font('DejaVuSerif',54),fill='#13605d')
        draw.text((670,323),f'{len(points)} molecules',font=label,fill='#42615c')
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);p=root/poster;p.parent.mkdir();image.save(p)
        catalog.publish('ubuntu-03',task,root,p)


def repair_script(text):
    # Some Station revisions placed report tab HTML between two JS declarations.
    def move(match):
        return match['before'] + match['after'] + '</script>\n' + match['tabs']
    return re.sub(r'(?P<before><script>\s*const DATA = .*?)(?P<tabs>\n<div id="tab\d+".*?)(?P<after>\nfunction showTab\(.*?)(?:</script>)',move,text,count=1,flags=re.S)


def present(text, name):
    if PurePosixPath(name).name != 'index.html':
        return text
    kind, rows = verified_records(text)
    if not rows and stratified_report(text):
        kind = 'holdout'
    elif not rows:
        return text
    if kind=='molecule':
        text = repair_script(text)
    title='Scaffold transfer' if kind=='scaffold' else 'Held-out scaffold errors' if kind=='holdout' else 'Aqueous solubility'
    subtitle=('Molecular count features and Morgan fingerprints compared across held-out scaffold groups.'
              if kind=='scaffold' else 'Descriptor and fingerprint predictions on the saved retrospective scaffold holdout.' if kind=='holdout' else 'Measured ESOL solubility against model predictions on the saved scaffold split.')
    payload=json.dumps({'kind':kind,'rows':rows},separators=(',',':'),allow_nan=False).replace('<','\\u003c')
    additions=(Path(__file__).with_name('drug-report.html').read_text().replace('REPORT_TITLE',html.escape(title))
               .replace('REPORT_SUBTITLE',html.escape(subtitle)).replace('REPORT_PAYLOAD',payload))
    # Keep every original result and control in the report. Load its long plot archive on demand.
    text=re.sub(r'<img\b(?![^>]*\bloading=)', '<img loading="lazy" ', text,flags=re.I)
    text=re.sub(r'(<body\b[^>]*>)',lambda m:m[0]+additions,count=1,string=text,flags=re.I)
    return re.sub(r'</body>', '</details></body>', text, count=1,flags=re.I)
