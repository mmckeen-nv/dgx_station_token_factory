// Observe only the native dashboard's existing event stream. Never send commands.
(()=>{
 const Native=window.WebSocket;
 window.WebSocket=class extends Native {
  constructor(...args){
   super(...args);
   let path;try{path=new URL(String(args[0]),location.href).pathname;}catch{return;}
   if(!path.endsWith('/api/events'))return;
   const recent=new Map();
   this.addEventListener('message',event=>{
    let packet;try{packet=JSON.parse(event.data);}catch{return;}
    if(packet.method!=='event')return;
    const type=packet.params?.type;
    if(!['message.start','tool.start','tool.complete','reasoning.delta','reasoning.available','thinking.delta','message.delta'].includes(type))return;
    const now=Date.now();if(now-(recent.get(type)||0)<250)return;recent.set(type,now);
    // Forward the event category only, never tool arguments, output or reasoning text.
    parent.postMessage({type:'sphere-native-activity',eventType:type,at:now},location.origin);
   });
  }
 };
})();
