"""Install the narrowly scoped request type alongside existing inventory requests."""
from pathlib import Path
import sys
target=Path(sys.argv[1])
text=target.read_text()
marker="seen=json.loads(raw or b'{}');errors={}"
add=marker+"""
if isinstance(seen,dict) and seen.get('kind')=='fusion-page/v1':
 from export_fusion_host import serve
 serve(seen)
 raise SystemExit
"""
if add not in text:
    if text.count(marker)!=1:raise ValueError('Unsupported export_host version')
    updated=text.replace(marker,add)
    compile(updated,str(target),'exec')
    tmp=target.with_suffix('.fusion-next')
    tmp.write_text(updated);tmp.chmod(target.stat().st_mode);tmp.replace(target)
