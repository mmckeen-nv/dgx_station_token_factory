"""Derive the read-only native display from the production renderer."""
from pathlib import Path
import sys
src=Path(sys.argv[1]).read_text()
assert '<style>' in src
src=src.replace('</head>', '<style>html body :is(#conditions,#customerOrder,#po):is(form,[id]){display:none!important}</style></head>', 1)
banner='<div id="desktopFreshness" role="status" hidden style="position:sticky;top:0;z-index:20;background:#4c3821;color:#fff0c6;padding:8px 16px;font:600 13px system-ui"></div>'
assert '<main>' in src
src=src.replace('<main>','<main>'+banner,1)
a='if(!busy)render(s)'
assert src.count(a)==1
src=src.replace(a,"""if(!busy){
 const age=Math.max(0,Date.now()/1000-s.desktop_snapshot_at),stale=age>12;
 const banner=$('desktopFreshness');banner.hidden=!stale;
 if(stale)banner.textContent='Last known factory floor · recorded '+new Date(s.desktop_snapshot_at*1000).toLocaleString();
 render(stale?{...s,paused:true}:s);
 if(stale)$('liveHealth').textContent='Last known factory floor · '+new Date(s.desktop_snapshot_at*1000).toLocaleTimeString();
}""")
missing="writeText($('liveHealth'),'Connection interrupted · retrying');"
replacement=missing+"const banner=$('desktopFreshness');banner.hidden=false;banner.textContent='Waiting for the factory feed · retrying';"
assert src.count(missing)==1
src=src.replace(missing,replacement)
Path(sys.argv[2]).write_text(src)
