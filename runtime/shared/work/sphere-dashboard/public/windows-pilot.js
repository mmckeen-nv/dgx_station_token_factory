import RFB from '/vendor/novnc/core/rfb.js';
const vmId=location.pathname.match(/\/windows\/(0[1-6])\//)?.[1]||'01';let focused=window===window.top;let client;const state=document.getElementById('state'),screen=document.getElementById('screen');
const embedded=window!==window.top;if(embedded){document.querySelector('header').style.display='none';document.querySelector('footer').style.display='none';}

// Request-driven framebuffer updates: full rate only for the selected desktop.
// Do not advertise continuous push updates, which bypass request pacing.
function paceDesktop(RFB,getClient,isFocused){
 const encodings=RFB.messages.clientEncodings,request=RFB.messages.fbUpdateRequest;
 let last=0,timer,pending,requests=0,reportedAt=-Infinity;
 RFB.messages.clientEncodings=function(sock,list){return encodings.call(this,sock,list.filter(n=>n!==-313));};
 function flush(){clearTimeout(timer);timer=null;if(!pending||document.hidden)return;
  const client=getClient();if(!client||client._sock!==pending.sock){pending=null;return;}
  const wait=1000/(isFocused()?30:2)-(performance.now()-last);
  if(wait>1){timer=setTimeout(flush,wait);return;}
  const p=pending;pending=null;last=performance.now();document.documentElement.dataset.desktopRequests=String(++requests);document.documentElement.dataset.desktopTargetFps=String(isFocused()?30:2);request.call(RFB.messages,p.sock,true,...p.args);if(parent!==window&&last-reportedAt>=2000){reportedAt=last;parent.postMessage({type:'vm-render-metrics',targetFps:isFocused()?30:2,requests},location.origin);}
 }
 RFB.messages.fbUpdateRequest=function(sock,incremental,...args){
  if(!incremental)return request.call(this,sock,incremental,...args);
  pending={sock,args};flush();
 };
 document.addEventListener('visibilitychange',flush);
 return flush;
}

const wakeDesktop=paceDesktop(RFB,()=>client,()=>focused);
let reconnectTimer=null,reconnectDelay=1000,connectionGeneration=0;
function connect(){
 const generation=++connectionGeneration;clearTimeout(reconnectTimer);client?.disconnect();screen.replaceChildren();state.textContent='Connecting…';
 const current=client=new RFB(screen,`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/api/windows/${vmId}/desktop`);
 current.scaleViewport=true;current.resizeSession=false;current.viewOnly=!focused;current.qualityLevel=focused?9:3;current.compressionLevel=2;
 current.addEventListener('connect',()=>{if(generation!==connectionGeneration)return;reconnectDelay=1000;state.textContent='Connected · Keyboard and mouse active';if(focused)current.focus();});
 current.addEventListener('disconnect',()=>{if(generation!==connectionGeneration)return;state.textContent='Reconnecting to Windows…';reconnectTimer=setTimeout(connect,reconnectDelay);reconnectDelay=Math.min(10000,reconnectDelay*1.5);});
 current.addEventListener('securityfailure',()=>{if(generation===connectionGeneration)state.textContent='Console security negotiation failed';});
}
window.addEventListener('pagehide',()=>{connectionGeneration++;clearTimeout(reconnectTimer);client?.disconnect();});
document.getElementById('reconnect').onclick=connect;document.getElementById('cad').onclick=()=>client?.sendCtrlAltDel();
setTimeout(connect,0);

document.getElementById("audit").onclick=()=>{for(const [k,c]of [[0xffe3,"ControlLeft"],[0xffe1,"ShiftLeft"],[0xffc0,"F3"]])client.sendKey(k,c,true);for(const [k,c]of [[0xffc0,"F3"],[0xffe1,"ShiftLeft"],[0xffe3,"ControlLeft"]])client.sendKey(k,c,false);};

const typeDialog=document.getElementById('type-dialog'),typeInput=document.getElementById('type-input');
document.getElementById('type-text').onclick=()=>{typeDialog.showModal();typeInput.focus();};

const shifted={'~':'`','!':'1','@':'2','#':'3','$':'4','%':'5','^':'6','&':'7','*':'8','(':'9',')':'0','_':'-','+':'=','{':'[','}':']','|':'\\',':':';','"':"'",'<':',','>':'.','?':'/'};
const codes={'-':'Minus','=':'Equal','[':'BracketLeft',']':'BracketRight','\\':'Backslash',';':'Semicolon',"'":'Quote','`':'Backquote',',':'Comma','.':'Period','/':'Slash',' ':'Space'};
function typeCharacter(char){
 if(char==='\r')return;
 if(char==='\n'){client.sendKey(0xff0d,'Enter');return;}
 if(char==='\t'){client.sendKey(0xff09,'Tab');return;}
 const shift=/^[A-Z]$/.test(char)||Object.hasOwn(shifted,char),base=shifted[char]||char.toLowerCase();
 const code=/^[a-z]$/.test(base)?'Key'+base.toUpperCase():/^[0-9]$/.test(base)?'Digit'+base:codes[base];
 if(shift)client.sendKey(0xffe1,'ShiftLeft',true);
 client.sendKey(base.codePointAt(0),code);
 if(shift)client.sendKey(0xffe1,'ShiftLeft',false);
}
let typingGeneration=0;
function releaseKeys(){
 for(const [key,code] of [[0xffe1,'ShiftLeft'],[0xffe2,'ShiftRight'],[0xffe3,'ControlLeft'],[0xffe4,'ControlRight'],[0xffe9,'AltLeft'],[0xffea,'AltRight'],[0xffeb,'MetaLeft'],[0xffec,'MetaRight']])client?.sendKey(key,code,false);
 for(let n=0;n<26;n++)client?.sendKey(97+n,'Key'+String.fromCharCode(65+n),false);
}
async function sendText(replace=false){
 const generation=++typingGeneration,text=typeInput.value;typeInput.value='';typeDialog.close();releaseKeys();
 if(replace){client.sendKey(0xffe3,'ControlLeft',true);client.sendKey(0x61,'KeyA');client.sendKey(0xffe3,'ControlLeft',false);}
 state.textContent='Typing into Windows…';
 try{for(const char of text){if(generation!==typingGeneration||document.hidden)break;typeCharacter(char);await new Promise(r=>setTimeout(r,25));}}
 finally{releaseKeys();state.textContent='Connected · Keyboard and mouse active';client.focus();}
}
document.getElementById('send-text').onclick=()=>sendText(false);
const replaceField=document.createElement('button');replaceField.textContent='Replace field';replaceField.type='button';replaceField.onclick=()=>sendText(true);document.getElementById('send-text').before(replaceField);
window.addEventListener('pagehide',()=>{typingGeneration++;releaseKeys();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){typingGeneration++;releaseKeys();}});
const releaseButton=document.createElement('button');releaseButton.textContent='Release keys';releaseButton.type='button';releaseButton.onclick=()=>{typingGeneration++;releaseKeys();};document.getElementById('run-dialog').after(releaseButton);



function lease(){if(focused)fetch(`/api/windows/${vmId}/control`,{method:'POST'}).catch(()=>{});}
window.addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==parent)return; if(e.data?.type==='vm-display-quality'){focused=!!e.data.focused;if(client){client.viewOnly=!focused;client.qualityLevel=focused?9:3;}wakeDesktop();}if(e.data?.type==='vm-focus'||e.data?.type==='vm-activate'){focused=true;if(client)client.viewOnly=false;client?.focus();wakeDesktop();}if(e.data?.type==='vm-release-control'||e.data?.type==='vm-release'||e.data?.type==='vm-blur')focused=false;});
for(const event of ['pointerdown','keydown','wheel'])window.addEventListener(event,()=>{focused=true;lease();},{passive:true});

document.getElementById('run-dialog').onclick=()=>{client.sendKey(0xffeb,'MetaLeft',true);client.sendKey(0x72,'KeyR');client.sendKey(0xffeb,'MetaLeft',false);};

document.getElementById('task-manager').onclick=()=>{client.sendKey(0xffe3,'ControlLeft',true);client.sendKey(0xffe1,'ShiftLeft',true);client.sendKey(0xff1b,'Escape');client.sendKey(0xffe1,'ShiftLeft',false);client.sendKey(0xffe3,'ControlLeft',false);};
