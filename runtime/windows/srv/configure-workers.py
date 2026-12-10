from pathlib import Path
import json,os,shutil
R=Path('__DGX_STATE_ROOT__');T=Path('__DGX_OPT_ROOT__');W=Path('__DGX_SERVICE_ROOT__')
model=os.environ['DGX_MODEL_ID']
for w in json.loads((R/'roster.json').read_text()):
 b=R/'workers'/w['id'];home=b/'home';h=home/'.hermes';h.mkdir(exist_ok=True)
 c={'model':{'default':model,'provider':'custom','base_url':'http://__DGX_LOOPBACK__:18111/v1','context_length':131072},'fallback_providers':[],'toolsets':['terminal','file'],'terminal':{'backend':'local','cwd':'/workspace','timeout':120},'agent':{'max_turns':16,'run_budget_seconds':3600,'api_max_retries':1},'compression':{'enabled':True},'telemetry':{'enabled':False},'curator':{'enabled':False},'mcp_servers':{}}
 (h/'config.yaml').write_text(json.dumps(c));(h/'.env').write_text('OPENAI_API_KEY=__DGX_LOCAL_CLIENT_TAG__\n')
 (home/'opencode.json').write_text(json.dumps({'model':'fleet/'+model,'small_model':'fleet/'+model,'enabled_providers':['fleet'],'autoupdate':False,'share':'disabled','permission':{'*':'allow','webfetch':'deny','websearch':'deny','task':'deny'},'lsp':False,'formatter':False,'agent':{'build':{'steps':16}},'provider':{'fleet':{'npm':'@ai-sdk/openai-compatible','options':{'baseURL':'http://__DGX_LOOPBACK__:18111/v1','apiKey':'__DGX_LOCAL_CLIENT_TAG__'},'models':{model:{'name':model,'limit':{'context':131072,'output':1024}}}}}}))
 (home/'openclaw.json').write_text(json.dumps({'models':{'providers':{'fleet':{'baseUrl':'http://__DGX_LOOPBACK__:18111/v1','apiKey':'__DGX_LOCAL_CLIENT_TAG__','api':'openai-completions','timeoutSeconds':1800,'models':[{'id':model,'name':model,'reasoning':False,'input':['text'],'contextWindow':131072,'maxTokens':1024}]}}},'agents':{'defaults':{'workspace':'/workspace','skipBootstrap':True,'model':{'primary':'fleet/'+model},'timeoutSeconds':3600}},'tools':{'profile':'coding','deny':['sessions_spawn','sessions_send','sessions_list','sessions_history','agents_list','subagents','message','cron','gateway','web_search','web_fetch'],'exec':{'security':'full','ask':'off'}},'plugins':{'enabled':False}}))
 for parent,ds,fs in os.walk(home):
  os.chown(parent,1000,1000)
  for f in fs:os.chown(Path(parent)/f,1000,1000)
print('configured',len(json.loads((R/'roster.json').read_text())))
