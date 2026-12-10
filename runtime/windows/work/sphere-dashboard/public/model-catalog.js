/* Provider model cards and Hugging Face publisher tensor metadata, verified 2026-10-29.
   Counts describe model weights, not API context or VRAM. */
window.ModelCatalog={
 flint:{name:'Primary model',total:'',source:'Awaiting live configuration'},
 beam:{name:'Escalation model',total:'',source:'Awaiting live configuration'},
 glm:{name:'GLM 5.3',total:'753B',source:'https://huggingface.co/api/models/zai-org/GLM-5.3'},
 glm_flash:{name:'GLM 5.3 Flash',total:'320B',active:'18B',source:'https://huggingface.co/zai-org/GLM-5.3-Flash'},
 kimi:{name:'Kimi K2.6',total:'1T',active:'32B',source:'https://huggingface.co/moonshotai/Kimi-K2.6'},
 deepseek:{name:'DeepSeek V4 Pro',total:'1.6T',active:'49B',source:'https://huggingface.co/deepseek-ai/DeepSeek-V4-Pro'},
 nemotron:{name:'Nemotron 3 Ultra',total:'550B',active:'55B',source:'https://research.nvidia.com/labs/nemotron/Nemotron-3-Ultra/'}
};

window.applyModelRegistry=function(data){
 window.ActiveModelRegistry=data;
 for(const key of ['flint','beam']){
  const m=data[key];if(!m)continue;Object.assign(window.ModelCatalog[key],m,{active:m.active||''});
  const card=document.querySelector('.'+key+'-body');if(card){card.hidden=!m.configured;card.style.display=m.configured?'':'none';card.querySelector('strong').textContent=m.name;card.querySelector('.model-parameters').textContent=m.total?m.total+' parameters':'';}
  const count=document.getElementById('routing-'+key+'-count');if(count){count.parentElement.hidden=!m.configured;count.parentElement.querySelector('.routing-counter-label > span').textContent=m.name+' · 5m';}
  const tps=document.getElementById(key+'-tps');if(tps){tps.parentElement.hidden=!m.configured;tps.parentElement.firstChild.textContent=m.name+' ';}
  const kv=document.getElementById(key+'-kv-pressure');if(kv){kv.parentElement.hidden=!m.configured;kv.parentElement.querySelector('.eyebrow').textContent=m.name+' KV CACHE';kv.parentElement.title=m.name+' allocated KV cache utilization, not total GPU memory.';}
 }
 const a=document.querySelector('.metric-assumptions a[href="/"]');if(a)a.textContent='Live '+data.models.map(m=>m.name).join(' + ')+' cluster ↗';
 const recovery=document.querySelector('.muse-recovery-controls');if(recovery){recovery.querySelector('strong').textContent=data.flint.name+' recovery';document.getElementById('restart-muse').textContent='Restart '+data.flint.name;}
 dispatchEvent(new CustomEvent('model-registry-change',{detail:data}));
};
