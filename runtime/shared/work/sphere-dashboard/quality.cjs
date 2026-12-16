'use strict';
function counts(c){
 if(!c)return {errors:null,quality:null,escalations:null,passed:null,graded:null};
 const value=k=>Number.isFinite(c[k])&&c[k]>=0?c[k]:null;
 const passed=value('validation_pass_count'),errors=value('validation_fail_count');
 const graded=passed!==null&&errors!==null?passed+errors:null;
 return {errors,passed,graded,quality:graded>0?100*passed/graded:null,escalations:value('escalation_count')};
}
function qualityView(s){
 if(s.schema_version!==1||!s.by_model||!s.by_agent||!s.updated_at)throw Error('Invalid quality metrics');
 const beamKey='reflection/Beam-1.0-501B-A23B-NVFP4';
 const hosted={glm:'nvidia/zai-org/glm-5.3',kimi:'nvidia/moonshotai/kimi-k2.6',deepseek:'nvidia/deepseek-ai/deepseek-v4-pro',nemotron:'nvidia/nvidia/nemotron-3-ultra',glm_flash:'nvidia/zai-org/glm-5.3-flash',gpt_oss:'nvidia/openai/gpt-oss-120b'};
 const labels={atlas:'Knowledge & retrieval',fieldbox:'Mechanical & CAD',scheduler:'Scheduling & experiments',workshop:'Applications & data'};
 const taskTypes=Object.keys(labels).map(project=>{
  const agents=Object.values(s.by_agent).filter(a=>a.project===project);
  const aggregate=model=>{
   const rows=agents.map(a=>a.by_model?.[model]).filter(Boolean);
   const sum={};for(const key of ['validation_pass_count','validation_fail_count','escalation_count'])sum[key]=rows.length?rows.reduce((n,c)=>n+(Number.isFinite(c[key])?c[key]:0),0):null;
   return counts(sum);
  };
  return {id:project,label:labels[project],beam:aggregate(beamKey),flint:aggregate('flint-nvfp4'),...Object.fromEntries(Object.entries(hosted).map(([k,id])=>[k,aggregate(id)])),unknown:aggregate('unknown')};
 });
 return {updatedAt:s.updated_at,observationStart:s.observation_start,
  overflow:s.switchyard_overflow||{percentage:null,numerator:0,denominator:0,window_seconds:300},beam:counts(s.by_model['reflection/Beam-1.0-501B-A23B-NVFP4']),flint:counts(s.by_model['flint-nvfp4']),
  ...Object.fromEntries(Object.entries(hosted).map(([k,id])=>[k,counts(s.by_model[id])])),escalations:counts(s.totals).escalations,unknown:counts(s.by_model.unknown),taskTypes};
}
module.exports={qualityView};
