"""Allow productive long streams; bound silent stalls and total run time."""
import subprocess as _subprocess

def stream_command(args):
 if not isinstance(args,(list,tuple)):return args
 cmd=list(args)
 if cmd and cmd[0]=='/usr/bin/curl' and cmd[-1].endswith('/v1/chat/completions') and '--max-time' in cmd:
  i=cmd.index('--max-time')+1
  if cmd[i]=='600':cmd[i]='1800'
  if '--speed-time' not in cmd:cmd[i-1:i-1]=['--speed-limit','1','--speed-time','120']
 return cmd
class Transport:
 def __getattr__(self,name):return getattr(_subprocess,name)
 def Popen(self,args,*a,**kw):return _subprocess.Popen(stream_command(args),*a,**kw)
transport=Transport()
