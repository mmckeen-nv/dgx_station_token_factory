"""Operator-side NASA/IPAC IRSA Gaia DR3 astrometry snapshot; never an agent network grant."""
from pathlib import Path
import urllib.request,urllib.parse,csv,io,json,hashlib,datetime
R=Path(__file__).resolve().parent.parent
query='SELECT TOP 3000 source_id,ra,dec,parallax,pmra,pmdec,radial_velocity,phot_g_mean_mag,bp_rp,ra_error,dec_error,pmra_error,pmdec_error FROM gaiadr3.gaia_source WHERE phot_g_mean_mag < 7.5 AND parallax > 0 AND parallax_over_error > 5 AND pmra IS NOT NULL AND pmdec IS NOT NULL ORDER BY phot_g_mean_mag ASC'
url='https://gea.esac.esa.int/tap-server/tap/sync?'+urllib.parse.urlencode({'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv','QUERY':query})
p=R/'data/gaia-dr3.csv';raw=urllib.request.urlopen(url,timeout=90).read();rows=list(csv.DictReader(io.StringIO(raw.decode())))
assert len(rows)>100 and 'source_id' in rows[0],raw[:300]
p.write_bytes(raw);stars=[]
for row in rows:
 d={'source_id':row['source_id']}
 for k,v in row.items():
  if k!='source_id':d[k]=float(v) if v.strip() and v.strip().lower() not in ['null','nan'] else None
 assert d['ra'] is not None and d['pmra'] is not None
 stars.append(d)
receipt={'provider':'ESA Gaia Archive / Gaia DR3','reference_epoch':'J2016.0 TCB','frame':'ICRS','query':query,'url':url,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sha256':hashlib.sha256(raw).hexdigest(),'rows':len(rows),'license_and_acknowledgement':'https://www.cosmos.esa.int/web/gaia-users/credits','stars':stars}
(R/'data/stars.json').write_text(json.dumps(receipt,separators=(',',':')));print('Verified',len(stars),'Gaia stars')
