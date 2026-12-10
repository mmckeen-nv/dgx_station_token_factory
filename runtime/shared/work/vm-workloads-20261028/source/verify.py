import os,json,time,subprocess,base64
from pathlib import Path
from tools.computer_use.tool import handle_computer_use
from tools.computer_use.doctor import _drive_health_report
root=Path.home()/'workloads'; result={'at':time.time(),'checks':{}};out=Path('/tmp/hermes-computer-check.json')
if out.exists():out.unlink()
p=subprocess.Popen(['/usr/bin/python3','/tmp/diagnostic_app.py'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
 health=_drive_health_report(str(Path.home()/'.local/bin/cua-driver'));result['health']=health['overall'];assert health['overall']=='ok'
 time.sleep(2);w=json.loads(handle_computer_use({'action':'list_windows'}));win=next(x for x in w['windows'] if x.get('title')=='Hermes Computer Check' and x.get('pid')==p.pid)
 r=handle_computer_use({'action':'capture','mode':'vision','pid':win['pid'],'window_id':win['window_id']});image=next(x for x in r['content'] if x['type']=='image_url')['image_url']['url'];result['checks']['capture']=len(base64.b64decode(image.split(',',1)[1]))>1000
 for name,args in [('click_entry',{'action':'click','coordinate':[210,70]}),('key',{'action':'key','keys':'ctrl+a'}),('type',{'action':'type','text':'Hermes desktop verified'}),('click_button',{'action':'click','coordinate':[210,117]})]:
  args['delivery_mode']='foreground';answer=json.loads(handle_computer_use(args));result['checks'][name]=answer.get('ok') is True
  if not result['checks'][name]:raise RuntimeError(name+': '+str(answer.get('message'))[:100])
 time.sleep(.3);receipt=json.loads(out.read_text());result['checks']['independent_receipt']=receipt.get('clicked') is True and receipt.get('text')=='Hermes desktop verified' and receipt.get('pid')==p.pid
 after=handle_computer_use({'action':'capture','mode':'vision','pid':win['pid'],'window_id':win['window_id']});image=next(x for x in after['content'] if x['type']=='image_url')['image_url']['url'];(root/'computer-use-verification.png').write_bytes(base64.b64decode(image.split(',',1)[1]))
 result['ok']=all(result['checks'].values())
except Exception as e:result.update(ok=False,error=str(e)[:300])
finally:
 p.terminate();p.wait(timeout=5);(root/'computer-use-verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
