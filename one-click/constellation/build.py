"""Generate both live dashboard entrypoints. No recordings or deployment secrets."""
from pathlib import Path
import base64
import json
root = Path(__file__).resolve().parent
def read(name):
    return (root/name).read_text(encoding='utf-8')
def render(platform):
    roster = json.loads(read('roster.json'))
    script = '\n'.join(map(read,['icons.js','ui.js','workspace.js','yard.js','space.js']))
    image = base64.b64encode((root/'dough_man.png').read_bytes()).decode('ascii')
    script = script.replace('@dough_man@', 'data:image/png;base64,' + image)
    style = '\n'.join(map(read,['layout.css','yard.css','workspace.css']))
    linux = platform == 'linux'
    return (read('app.html').replace('/*STYLE*/',style)
        .replace('/*DATA*/','const roster='+json.dumps(roster,separators=(',',':'))+';')
        .replace('/*APP*/',script)
        .replace('@platform@',platform)
        .replace('@host@','Dual Linux' if linux else 'Windows ARM')
        .replace('@model@','Muse-Glimmer' if linux else 'GLM 5.3 Flash'))
if __name__ == '__main__':
    for platform in ['linux','windows']:
        path = root.parents[1]/'runtime'/platform/'work/sphere-dashboard/public/index.html'
        path.write_text(render(platform), encoding='utf-8')
