"""Host-owned staged case contract. Existing cases retain their original validator."""
import json,hashlib,importlib.util,sys
from pathlib import Path

def assignment(w,sequence):
 root=Path(w['root']);p=root/'inputs/LAB-BINDING.json'
 if not p.exists():return None
 b=json.loads(p.read_text())
 if b.get('enabled') is not True:return None
 if b['worker']!=w['id'] or w['id']=='ubuntu-06' or w['id'].startswith('rt-'):raise ValueError('Invalid lab binding')
 text=(root/'inputs/LAB-BRIEF.md').read_text()
 result={'schema_version':3,'kind':'project-release','lab_release':True,'sequence':sequence,'project':w['project'],'title':b['title']+' — '+w['id'],'scenarios':[],'instruction':text+'\nPublish inside the current deliverables/TASK directory, preserving source across continuations. Set lab-result.run_id to TASK exactly. Case acceptance checks publication/record integrity; domain qualification is never implied.','milestones':['Review existing source and scope','Implement a real experiment or design','Run and save results','Validate numerical/geometry invariants','Review interactive overview/detail/analysis','Publish a complete revision']}
 campaign=Path(b.get('release_root',''))/'campaigns'/f"{w['id']}.json"
 if campaign.is_file():
  projects=json.loads(campaign.read_text())['projects'];index=max(0,sequence-1);chosen=projects[index%len(projects)]
  result['campaign_project']=chosen;result['campaign_round']=index//len(projects)+1;result['title']=chosen['title']+' — '+w['id']
  result['instruction']+='\n\nAssigned sustained project (preserve across budget renewals):\n'+json.dumps(chosen,indent=2)+'\nRound '+str(result['campaign_round'])+': improve based on prior evidence, never count identical baseline replay as new work.'
 return result
def validate(w,task,case):
 root=Path(w['root'])/'workspace/deliverables'/task;binding=json.loads((Path(w['root'])/'inputs/LAB-BINDING.json').read_text());release=Path(binding['release_root']).resolve()
 # This path is operator-installed in a host input directory, never taken from agent output.
 sys.path.insert(0,str(release/'source'));from publish_worker import check,safe,sha
 record=json.loads(safe(root,'lab-result.json').read_text());check(record,w['id'])
 if record['run_id']!=task:raise ValueError('Wrong run identity')
 if not record.get('sources'):raise FileNotFoundError('Source evidence is incomplete')
 for item in record['sources']:
  if sha(safe(root,item['path']))!=item['sha256']:raise ValueError('Evidence changed')
 for name in ['report.md','tests/results.json','artifact-manifest.json'] :safe(root,name)
 tests=json.loads(safe(root,'tests/results.json').read_text())
 if not tests.get('commands') or not tests.get('observations'):raise FileNotFoundError('Saved actual test evidence is incomplete')
 if not any(x['path'].startswith('src/') for x in record['sources']):raise FileNotFoundError('Editable source required')
 engineering={}
 if case.get('campaign_project') and case['campaign_project']['family']!='retrieval':
  from engineering_gate import validate_engineering
  engineering=validate_engineering(root,case,release/'approved/calibration')
 return {**engineering,'case_verified':True,'project_release':True,'publication_contract_verified':True,'domain_accepted':False,'human_domain_release':'not implied','scenarios_verified':0,'withheld_checks':0}
