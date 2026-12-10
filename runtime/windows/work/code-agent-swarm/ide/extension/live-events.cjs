'use strict'
// One shared producer, bounded to 12 Hz regardless of connected viewers.
class LiveEvents {
 constructor({read,interval=1000/12,setTimer=setInterval,clearTimer=clearInterval}){this.read=read;this.clients=new Set();this.dirty=true;this.busy=false;this.last=null;this.clearTimer=clearTimer;this.timer=setTimer(()=>this.flush().catch(()=>{this.dirty=true}),interval);this.timer?.unref?.()}
 markDirty(){this.dirty=true}
 async flush(){if(!this.clients.size||!this.dirty||this.busy)return;this.dirty=false;this.busy=true;try{const data=JSON.stringify(await this.read());if(data!==this.last){this.last=data;for(const r of this.clients){if(!r.write('event: live\ndata: '+data+'\n\n')){this.clients.delete(r);r.end()}}}}finally{this.busy=false}}
 connect(req,res){res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-cache','Connection':'keep-alive','X-Accel-Buffering':'no'});res.write('retry: 1000\n\n');this.clients.add(res);if(this.last)res.write('event: live\ndata: '+this.last+'\n\n');this.dirty=true;req.on('close',()=>this.clients.delete(res))}
 close(){this.clearTimer(this.timer);for(const r of this.clients)r.end();this.clients.clear()}
}
module.exports={LiveEvents}
