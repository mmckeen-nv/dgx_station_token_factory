// Local dashboard policy: native agent windows never produce audio.
(()=>{
 const media=HTMLMediaElement.prototype,play=media.play;
 media.play=function(...args){this.muted=true;this.volume=0;return play.apply(this,args);};
 for(const [key,value] of [['muted',true],['volume',0]]){
  const descriptor=Object.getOwnPropertyDescriptor(media,key);
  if(descriptor?.configurable)Object.defineProperty(media,key,{...descriptor,set(){descriptor.set.call(this,value);}});
 }
 for(const name of ['AudioContext','webkitAudioContext']){
  const Native=window[name];if(!Native)continue;
  Native.prototype.resume=function(){return Promise.resolve();};
  window[name]=class extends Native{constructor(...args){super(...args);this.suspend().catch(()=>{});}};
 }
 window.speechSynthesis?.cancel();
 if(window.speechSynthesis)window.speechSynthesis.speak=()=>{};
})();
