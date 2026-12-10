
// This adapter is loaded only by the custom-mission entry in the immutable lab bundle.
{
 const manualId='manual-flyby';
 const names={mercury:'Mercury',venus:'Venus',earth:'Earth',mars:'Mars',jupiter:'Jupiter',saturn:'Saturn',uranus:'Uranus',neptune:'Neptune'};
 const parentOrigin=location.origin;
 const valid=(m)=>{
  if(!m||!Object.hasOwn(names,m.origin)||!Object.hasOwn(names,m.target)||m.origin===m.target||
   !Number.isFinite(m.start)||!Number.isFinite(m.end)||m.start<0||m.end>END||m.end-m.start<30*DAY||
   ![m.residual,m.departureSpeed,m.arrivalSpeed].every(n=>Number.isFinite(n)&&n>=0))return false;
  if(!m.segments)return Array.isArray(m.points)&&m.points.length===241&&m.points.every(p=>Array.isArray(p)&&p.length===3&&p.every(x=>Number.isFinite(x)&&Math.abs(x)<1e11));
  return ['orbit','assist'].includes(m.mode)&&Object.hasOwn(names,m.focus)&&m.event>=m.start&&m.event<=m.end&&
   typeof m.note==='string'&&m.note.length<700&&Array.isArray(m.segments)&&m.segments.length===2&&
   m.segments[0]?.[0]?.[0]===m.start&&m.segments[1]?.at(-1)?.[0]===m.end&&
   m.segments.every((seg,i)=>Array.isArray(seg)&&seg.length===241&&seg.every((row,j)=>Array.isArray(row)&&row.length===7&&
    row.every(x=>Number.isFinite(x)&&Math.abs(x)<1e11)&&row[0]>=m.start&&row[0]<=m.end&&(!j||row[0]>seg[j-1][0]))&&
    (!i||Math.abs(seg[0][0]-m.segments[i-1].at(-1)[0])<.001));
 };
 const ack=(type)=>parent.postMessage({type},parentOrigin);
 if(byId&&D){
  addEventListener('message',async e=>{
   if(e.source!==parent||e.origin!==parentOrigin||e.data?.type!=='spaceflight-manual-flight')return;
   if(byId[manualId]){ack('spaceflight-manual-loaded');return;}
   const m=e.data.mission;if(!valid(m)){ack('spaceflight-manual-rejected');return;}
   const sun=byId.sun,step=(m.end-m.start)/240;
   const vectors=m.segments?null:m.points.map((p,i)=>{
    const t=m.start+i*step,s=at(sun,t),prev=m.points[Math.max(0,i-1)],next=m.points[Math.min(240,i+1)];
    return [t,...p.map((x,k)=>x+s[k]),...p.map((_,k)=>(next[k]-prev[k])/(step*(i===0||i===240?1:2))+s[k+3])];
   });
   const advanced=Boolean(m.segments);
   const segments=advanced?m.segments.map(seg=>seg.map(([t,...v])=>{
    const solar=at(sun,t);return [t,...v.map((x,i)=>x+solar[i])];
   })):[vectors];
   const label=m.mode==='orbit'?'Orbit insertion':m.mode==='assist'?'Gravity assist':'Custom flyby';
   const r={id:manualId,name:names[m.origin]+' → '+names[m.target]+' · '+label,kind:'CUSTOM MISSION',radius_km:0,
    target:m.focus||m.target,segments,localOrbit:m.mode==='orbit'?{time:m.event}:null,burns:m.mode==='orbit'&&m.insertionBurn&&
    m.insertionBurn.time_s===m.event&&Number.isFinite(m.insertionBurn.delta_v_km_s)&&m.insertionBurn.delta_v_km_s>0&&
    Array.isArray(m.insertionBurn.vector_km_s)&&m.insertionBurn.vector_km_s.length===3&&m.insertionBurn.vector_km_s.every(Number.isFinite)?[m.insertionBurn]:[],model_url:'models/voyager-pathfinder.glb',status:'Preliminary transfer',
    plan:{method:advanced?'Hermes mission plan · patched-conic simulation':'Solar two-body transfer · saved JPL ephemerides',injection_C3_km2_s2:m.departureSpeed**2,targeting_residual_km:m.residual,target_time_s:m.event??m.end},
    notes:advanced?[m.note,'Illustrative spacecraft model.']:['Illustrative spacecraft model. The transfer targets the planet center in a solar two-body model; it does not predict flyby altitude, capture, or a safe approach.',
           'Arrival excess speed: '+m.arrivalSpeed.toFixed(2)+' km/s.']};
   byId[manualId]=r;records.push(r);addVisual(r);
   const group=document.createElement('optgroup');group.label='Manual missions';const option=document.createElement('option');option.value=r.id;option.textContent=r.name;group.append(option);$('focus').prepend(group);
   time=m.start;await choose(r.id);fullPath();$('objective').textContent=label+' from '+names[m.origin]+' to '+names[m.target]+'.';if(m.mode==='orbit'){
    const orbitSpeed=new Option('1 minute / sec',String(60/DAY));$('speed').prepend(orbitSpeed);
    const replayOrbit=document.createElement('button');replayOrbit.type='button';replayOrbit.textContent='Play inserted orbit';
    replayOrbit.onclick=()=>{
     if(selected!==manualId)return;
     range=[m.event,m.end];time=m.event;mode='encounter';$('speed').value=orbitSpeed.value;
     const planet=at(byId[m.target],m.event),point=at(r,m.event);
     distance=Math.hypot(...point.slice(0,3).map((x,i)=>x-planet[i]))*3.8;
     rebuildTrails();
     $('cameraMode').textContent='Circular orbit · planet centered';
     playing=true;$('play').textContent='Pause';if(r.burns.length)ignite(r.burns[0],performance.now());
    };
    $('event').after(replayOrbit);
    $('pathFit').addEventListener('click',()=>{if(selected===manualId&&range[0]===m.event){range=[m.start,m.end];time=m.start;$('speed').value='180';rebuildTrails();}});
   }
   $('play').click();ack('spaceflight-manual-loaded');
  });
  ack('spaceflight-manual-ready');
 }
}
