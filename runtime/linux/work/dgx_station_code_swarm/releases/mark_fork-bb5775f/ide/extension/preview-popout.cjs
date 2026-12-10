'use strict'
class PreviewPopout {
 constructor({url,openWindow=(...args)=>window.open(...args),setTimer=(...args)=>setInterval(...args),clearTimer=(...args)=>clearInterval(...args),onChange=()=>{}}){Object.assign(this,{url,openWindow,setTimer,clearTimer,onChange,popup:null,timer:null})}
 open(){
  if(this.popup&&!this.popup.closed){this.popup.focus();return true}
  const popup=this.openWindow('about:blank','_blank','popup,width=1280,height=900')
  if(!popup)return false
  try{
   // Detach the opener before loading content, retaining only the parent's
   // window handle so a real close can restore the dashboard reliably.
   popup.opener=null;popup.location.replace(this.url)
  }catch{popup.close();return false}
  this.popup=popup;this.onChange(true)
  this.timer=this.setTimer(()=>{if(popup.closed)this.finish()},250)
  return true
 }
 finish(){if(this.timer!==null)this.clearTimer(this.timer);this.timer=null;this.popup=null;this.onChange(false)}
}
module.exports={PreviewPopout}
