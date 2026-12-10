"""Update the Station constellation's existing AEC worker badge."""
from pathlib import Path
import shutil

page = Path('__DGX_SERVICE_ROOT__/dev_host.py')
source = page.read_text()
previous = """   status='working' if guest.get('active') and live else 'thinking' if live and guest.get('cad') else 'unavailable'
   summary='Hermes in Windows · '+('editing the Cliff House in FreeCAD' if status=='working' else 'FreeCAD open · between turns' if status=='thinking' else 'guest status unavailable')"""
updated = """   status='unavailable' if not live or not guest.get('desktop') else 'working' if guest.get('active') else 'idle'
   summary='Hermes Desktop · '+('guest status unavailable' if not live else 'app closed' if not guest.get('desktop') else 'agent working' if guest.get('active') else 'ready for a message')
   if live and guest.get('desktop') and guest.get('cad'):summary+=' · FreeCAD open'"""
if updated not in source:
    if source.count(previous) != 1:
        raise RuntimeError('The AEC fleet status implementation has changed.')
    result = source.replace(previous, updated)
    compile(result, str(page), 'exec')
    scratch = page.with_suffix('.native-desktop-status-tmp')
    shutil.copy2(page, scratch)
    scratch.write_text(result)
    scratch.replace(page)
