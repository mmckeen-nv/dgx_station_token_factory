"""Operator-only public Horizons intake; no network permission for agents."""
import json
from fetch_catalog import fetch_one,SCENES,DATA
SCENES['ssb']={'center':'500@0','start':'2026-11-03','stop':'2026-12-03','step':'1 h'}
rows=[('titan-global','Titan','606','moon','ssb','Titan'),('enceladus-global','Enceladus','602','moon','ssb','Enceladus'),('phobos-global','Phobos','401','moon','ssb','Phobos'),('deimos-global','Deimos','402','moon','ssb','Deimos'),('new-horizons','New Horizons','-98','spacecraft','ssb','New Horizons'),('juno','Juno','-61','spacecraft','ssb','Juno'),('parker','Parker Solar Probe','-96','spacecraft','ssb','Parker'),('lucy','Lucy','-49','spacecraft','ssb','Lucy')]
rows += [('eris','Eris','136199;','dwarf planet','ssb','Eris'),('haumea','Haumea','136108;','dwarf planet','ssb','Haumea'),('makemake','Makemake','136472;','dwarf planet','ssb','Makemake'),('triton','Triton','801','moon','ssb','Triton'),('charon','Charon','901','moon','ssb','Charon')]
objects=[];unavailable=[]
for row in rows:
 try:
  if row[0].startswith(('phobos','deimos')):SCENES['ssb'].update(stop='2026-11-05',step='10 m')
  elif row[3]=='dwarf planet':SCENES['ssb'].update(stop='2037-11-03',step='5 d')
  else:SCENES['ssb'].update(stop='2026-12-03',step='1 h')
  objects.append(fetch_one(row));print(row[0],'verified',flush=True)
 except Exception as e:unavailable.append({'id':row[0],'reason':str(e)});print(row[0],str(e),flush=True)
(DATA/'extra-objects.json').write_text(json.dumps({'objects':objects,'unavailable':unavailable},separators=(',',':')))
