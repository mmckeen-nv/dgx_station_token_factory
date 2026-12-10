"""Install the Windows-01 read-only factory feed at its existing authenticated gateway."""
from pathlib import Path
import sys
p = Path(sys.argv[1]); original = p.read_text()
marker = "  if self.path=='/api/lab-input':"
block = '''  if self.path=='/api/factory-view':
   if id!='windows-01':self.send_error(403);return
   try:
    with (ROOT.parent/'automotive-factory/latest-view.json').open('rb') as f:
     data=json.load(f);data['desktop_snapshot_at']=os.fstat(f.fileno()).st_mtime
   except (OSError,ValueError):
    self.reply(503,{'error':'Factory snapshot temporarily unavailable'});return
   self.reply(200,data);return
'''
if block not in original:
 assert original.count(marker)==1
 updated = original.replace(marker,block+marker);compile(updated,str(p),'exec')
 backup = p.with_suffix('.before-factory-view'); backup.write_text(original)
 tmp = p.with_suffix('.factory-new');tmp.write_text(updated);tmp.replace(p)
