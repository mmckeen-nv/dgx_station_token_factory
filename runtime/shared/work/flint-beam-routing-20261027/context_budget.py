"""Per-target admission using pinned public BPE assets, with explicit framing headroom.

Counts are conservative guards, not the provider's exact template count: canonical
messages/tools tokenization + 3%, 4096 fixed, 64/message and 256/tool. NVIDIA
/v1/models advertises >=1M input for the three configured 512K targets; Kimi is
capped at 256K. No remote tokenizer code or weights are loaded. Image/audio
histories retain local admission only until their provider token costs are known.
"""
import ast,base64,functools,io,json,math,sys,threading,urllib.request
from pathlib import Path
ASSETS=Path('__DGX_LINUX_HOME__/work/cloud-upgrade-20261028/tokenizers')
SITE=Path('__DGX_LINUX_HOME__/work/cloud-upgrade-20261028/tokenizer-venv/lib/python3.12/site-packages')
if SITE.exists():sys.path.insert(0,str(SITE))
LOCAL_CONTEXT=131072;MAX_OUTPUT=32768
class ContextBudgetError(ValueError):pass

def text_only(data):
 return all(not isinstance(m.get('content'),list) or all(isinstance(x,dict) and x.get('type')=='text' for x in m['content']) for m in data.get('messages',[]))
@functools.lru_cache(maxsize=8)
def tokenizer(key):
 if key=='kimi':
  import tiktoken
  # Read only the literal regex AST, never execute the downloaded tokenizer.
  tree=ast.parse((ASSETS/key/'tokenization_kimi.py').read_text());parts=None
  for node in ast.walk(tree):
   if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='pat_str' for t in node.targets):parts=ast.literal_eval(node.value.args[0]);break
  if parts is None:raise RuntimeError('Pinned Kimi pattern unavailable')
  ranks={base64.b64decode(token):int(rank) for token,rank in (line.split() for line in (ASSETS/key/'tiktoken.model').read_bytes().splitlines())}
  return tiktoken.Encoding(name='pinned-kimi',pat_str='|'.join(parts),mergeable_ranks=ranks,special_tokens={})
 from tokenizers import Tokenizer
 return Tokenizer.from_file(str(ASSETS/key/'tokenizer.json'))
def raw_count(key,text):
 tk=tokenizer(key)
 if key=='kimi':return len(tk.encode(text,disallowed_special=()))
 return len(tk.encode(text,add_special_tokens=False).ids)
def has_images(data):
 return any(isinstance(m.get('content'),list) and any(isinstance(x,dict) and x.get('type')=='image_url' for x in m['content']) for m in data.get('messages',[]))
def vision_text(data):
 """Bound image cost without fetching user URLs or tokenizing base64 as prose.

 Only inline, single-frame PNG/JPEG/WebP up to 2048px per side and 8MiB,
 at most eight images. Reserve 64K tokens per image, independent of detail.
 Unsupported modalities and unbounded remote images fail closed.
 """
 import copy
 from PIL import Image
 clean=copy.deepcopy(data);images=0
 for m in clean.get('messages',[]):
  content=m.get('content')
  if not isinstance(content,list):continue
  out=[]
  for block in content:
   if not isinstance(block,dict):raise ContextBudgetError('Malformed content block')
   if block.get('type')=='text':out.append(block);continue
   if block.get('type')!='image_url':raise ContextBudgetError('No verified route for this input modality')
   image=block.get('image_url')
   if not isinstance(image,dict):raise ContextBudgetError('Malformed image_url; expected an object containing url')
   url=image.get('url','')
   if not isinstance(url,str) or not url.startswith(('data:image/png;base64,','data:image/jpeg;base64,','data:image/webp;base64,')) or len(url)>12*1024*1024:raise ContextBudgetError('Vision admission requires bounded inline PNG/JPEG/WebP; remote images are not fetched')
   try:
    raw=base64.b64decode(url.split(',',1)[1],validate=True)
    if len(raw)>8*1024*1024:raise ValueError('image bytes')
    with Image.open(io.BytesIO(raw)) as im:
     if im.format not in ('PNG','JPEG','WEBP') or max(im.size)>2048 or min(im.size)<1 or getattr(im,'n_frames',1)!=1:raise ValueError('image shape')
     im.verify()
   except Exception as e:raise ContextBudgetError('Image cannot be safely admitted; use a single image at most 2048px per side') from e
   images+=1
   if images>8:raise ContextBudgetError('At most eight inline images per request')
   out.append({'type':'text','text':'[Image reserved separately]'})
  m['content']=out
 return clean,images*65536

def external_counts(data):
 vision=not text_only(data)
 clean,image_reserve=vision_text(data) if vision else (data,0)
 text=json.dumps({k:clean[k] for k in ('messages','tools','tool_choice','response_format') if k in clean},ensure_ascii=False,separators=(',',':'))
 margin=4096+64*len(data.get('messages',[]))+256*len(data.get('tools',[]))+image_reserve
 out={}
 from private_routes import MODELS
 for k,m in MODELS.items():
  if vision and not m.get('supports_vision'):continue
  try:out[k]=math.ceil(raw_count(k,text)*1.03)+margin
  except (OSError,ImportError,RuntimeError,ValueError):pass
 return out

def effective_context():
 from routed_transport import config
 from private_routes import load,model_status
 cfg=load()
 if not config().get('enabled') or not cfg.get('enabled'):return LOCAL_CONTEXT
 return max([LOCAL_CONTEXT]+[m['context_window'] for m in model_status(cfg) if m['enabled'] and m['available']])
def model_metadata(model):
 cap=effective_context()
 return {'id':model,'object':'model','context_window':cap,'context_length':cap,'max_model_len':cap,'max_tokens':MAX_OUTPUT,'max_output_tokens':MAX_OUTPUT,'max_input_tokens':cap-MAX_OUTPUT,'context_counting':'Pinned target BPE with conservative framing guard; output shares context'}
class LocalTokenCount(int):
 """Int-compatible count retaining the tokenizer identity until dispatch."""
 def __new__(cls,value,local_tokenizer):
  obj=super().__new__(cls,value);obj.local_tokenizer=local_tokenizer;return obj

def local_count(data):
 from routed_transport import config
 targets=[('beam','reflection/Beam-1.0-501B-A23B-NVFP4',8005)]
 if config().get('enabled'):targets.append(('flint','flint-nvfp4',8007))
 last=None
 for key,model,port in targets:
  body={'model':model,'messages':data['messages'],'tools':data.get('tools',[]),'add_generation_prompt':True}
  if data.get('chat_template_kwargs'):body['chat_template_kwargs']=data['chat_template_kwargs']
  req=urllib.request.Request('http://__DGX_LOOPBACK__:'+str(port)+'/tokenize',json.dumps(body).encode(),headers={'Content-Type':'application/json'})
  try:
   with urllib.request.urlopen(req,timeout=90) as h:count=json.load(h)['count']
   if type(count) is not int or count<0:raise ContextBudgetError('Tokenizer returned an invalid count')
   return LocalTokenCount(count,key)
  except Exception as e:last=e
 raise last or ContextBudgetError('No local tokenizer available')

def admit(data):
 output=max(1,min(int(data.get('max_tokens') or MAX_OUTPUT),MAX_OUTPUT));data['max_tokens']=output
 # The local /tokenize endpoint performs CPU tokenization (no inference/KV
 # allocation). Count the complete history before deciding it cannot fit locally.
 count=None
 if not text_only(data):
  from private_routes import load,model_status
  cfg=load();counts=external_counts(data)
  allowed=[m for m in model_status(cfg) if cfg['enabled'] and m['enabled'] and m['available'] and m.get('supports_vision') and counts.get(m['key'],10**9)+min(output,m['max_output_tokens'])<=m['context_window']]
  from routed_transport import config
  if config().get('enabled') and allowed:return LOCAL_CONTEXT+1
  raise ContextBudgetError('No enabled, verified vision endpoint can admit this request; local engines are text-only')
 try:count=local_count(data)
 except Exception:
  if effective_context()==LOCAL_CONTEXT:raise
 if count is not None and count+output<=LOCAL_CONTEXT:return count
 from private_routes import load,model_status
 cfg=load();counts=external_counts(data)
 allowed=[m for m in model_status(cfg) if cfg['enabled'] and m['enabled'] and m['available'] and counts.get(m['key'],10**9)+min(output,m['max_output_tokens'])<=m['context_window']]
 if effective_context()>LOCAL_CONTEXT and allowed:
  # Sentinel prevents local128K dispatch; not used for hosted tokenizer admission.
  return max(LOCAL_CONTEXT+1,max(counts[m['key']] for m in allowed))
 raise ContextBudgetError('Input plus reserved output exceeds enabled target context. Compact history or enable a compatible hosted model. Effective context: '+str(effective_context())+'; output reserve: '+str(output))
