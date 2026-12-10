// Catalog values from NASA Exoplanet Archive, Suárez Mascareño et al. (2025)
// for b/d and Damasso et al. (2020) for the c candidate.
const proximaCatalog=[
 {id:'proxima-b',name:'Proxima Centauri b',a:.04848,period:11.18465,mass:1.055,color:0xd79d79},
 {id:'proxima-d',name:'Proxima Centauri d',a:.02881,period:5.12338,mass:.260,color:0xd9bd91},
 {id:'proxima-c',name:'Proxima Centauri c',a:1.48,period:1900,mass:5.8,color:0x92aacb,candidate:true}
];
const rotationHours={sun:609.12,mercury:1407.6,venus:-5832.5,earth:23.9345,moon:655.7,mars:24.6229,jupiter:9.925,saturn:10.56,uranus:-17.24,neptune:16.11};
const panOffset=new THREE.Vector3(), cameraOffset=new THREE.Vector3();
const coverageStatus=document.createElement('p');
coverageStatus.hidden=true;
coverageStatus.textContent='Solar-system objects have no saved positions beyond 3 Nov 2041.';
coverageStatus.style.cssText='font-size:11px;color:#f5d69a;max-width:38em';
document.querySelector('.scene-heading').append(coverageStatus);
function orbitCamera(){
 controls.update();
 cameraOffset.copy(camera.position).sub(controls.target);
 distance=Math.max(.0001,Math.min(1e15,distance*cameraOffset.length()/4));
 panOffset.addScaledVector(controls.target,distance/4);
 controls.target.set(0,0,0);
 camera.position.copy(cameraOffset.setLength(4));
}
function proximaOrbitPoint(body,angle){
 return [body.a*AU*Math.cos(angle),body.a*AU*Math.sin(angle),0];
}
function proximaOffset(body,t){
 return proximaOrbitPoint(body,2*Math.PI*((t/DAY/body.period)%1)+body.phase);
}
function setupProxima(){
 const star=interstellar.star;
 star.radius_km=107280;
 interstellar.planets=proximaCatalog.map((p,i)=>({...p,phase:i*2.1,proximaPlanet:true,kind:p.candidate?'Candidate exoplanet':'Confirmed exoplanet',radius_km:0}));
}
function proximaDetail(r){
 const planet=r.proximaPlanet;
 $('cohort').textContent=planet?r.kind:'PROXIMA CENTAURI SYSTEM';
 $('sceneTitle').textContent=$('name').textContent=r.name;
 $('sceneSubtitle').textContent='Left drag to orbit · Right drag to pan · Scroll to zoom';
 $('objective').textContent=planet?'Radial velocity detection':'Red dwarf · Explore confirmed planets b and d and candidate c';
 $('status').textContent=planet?r.kind:'Illustrative planetary orbits';
 $('status').classList.remove('warn');
 for(const id of ['specs','downloads','evidence'])$(id).replaceChildren();
 if(planet){
  row('Orbital period',r.period+' days');
  row('Semi-major axis',r.a+' AU');
  row('Minimum mass',r.mass+' Earth masses');
 }else{
  row('Confirmed planets','b and d');
  row('Planet candidate','c');
 }
 link($('evidence'),'NASA Exoplanet Archive','https://exoplanetarchive.ipac.caltech.edu/overview/Proxima');
 $('plan').textContent='The inner view fits b and d. Select c or zoom out to see the candidate orbit.';
 $('accuracy').textContent='Circular, coplanar display orbits use measured periods and separations. Orientation and orbital phase are illustrative.';
 $('notes').textContent='Planet markers are enlarged. The color of each planet is illustrative.';
 $('event').disabled=true;showModel(r);
}
const burnFlash=new THREE.Group();
const flame=new THREE.Mesh(new THREE.ConeGeometry(.075,.5,24),new THREE.MeshBasicMaterial({color:new THREE.Color(0x64cfff).multiplyScalar(2.6),transparent:true,opacity:.8,depthWrite:false,depthTest:true}));
flame.position.y=-.23;flame.rotation.z=Math.PI;
const halo=new THREE.Sprite(new THREE.SpriteMaterial({map:softDot,color:new THREE.Color(0xff9b38).multiplyScalar(2),transparent:true,depthWrite:false,depthTest:true,blending:THREE.AdditiveBlending}));
halo.scale.setScalar(.6);burnFlash.add(flame,halo);burnFlash.visible=false;
const flightCraft=new THREE.Group();
const craftPose=new THREE.Group();
flightCraft.add(craftPose);
scene.add(flightCraft);
const craftFill=new THREE.HemisphereLight(0xbddcff,0x77624e,0);scene.add(craftFill);
flightCraft.visible=false;
let flightModel=null, flightModelId=null, flightSpan=1;
const thrustAxis=new THREE.Vector3(0,0,1);
function detachFlightModel(){
 if(flightModel)craftPose.remove(flightModel);
 flightModel=null;flightModelId=null;flightCraft.visible=false;
}
function setFlightModel(r,model,size){
 flightModel=model.clone(true);flightModelId=r.id;flightSpan=Math.max(size.x,size.y,size.z,.01);
 const engine=flightModel.getObjectByName('main_thruster');
 const engineBounds=new THREE.Box3().setFromObject(engine||flightModel);
 const anchor=engineBounds.getCenter(new THREE.Vector3());
 anchor.z=engineBounds.min.z;
 const plumeAnchor=new THREE.Group();plumeAnchor.position.copy(anchor);
 plumeAnchor.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),thrustAxis);
 flightModel.add(plumeAnchor);plumeAnchor.position.sub(flightModel.position);
 plumeAnchor.add(burnFlash);craftPose.add(flightModel);
 if(mode==='craft')distance=flightSpan*.0024;
}
const zoomCraftButton=document.createElement('button');
zoomCraftButton.type='button';zoomCraftButton.textContent='Zoom to spacecraft';zoomCraftButton.hidden=true;
zoomCraftButton.onclick=zoomToCraft;$('follow').after(zoomCraftButton);
function selectedFocusPosition(){
 const r=byId[selected],pos=at(r,time);
 if(pos&&pos.slice(0,3).length===3&&pos.slice(0,3).every(Number.isFinite))return pos;
 $('cameraMode').textContent='No saved position for '+r.name+' at this time';
 $('status').textContent='No saved trajectory at the selected time. Spacecraft model inspection is available; flight position is not yet available.';
 if((r.model_url||r.flight)&&!$('modelWrap').hidden&&!modelDialog.open)$('expandModel').click();
 return null;
}
function zoomToCraft(){
 const r=byId[selected],pos=selectedFocusPosition();
 if(!pos)return;
 origin=pos.slice(0,3);
 panOffset.set(0,0,0);
 mode='craft';
 distance=flightModelId===selected?flightSpan*.0024:.035;
 $('cameraMode').textContent='Spacecraft close-up · following flight';
 $('pathFit').classList.remove('active');$('follow').classList.add('active');
}
async function pickSceneObject(id){
 if(id!==selected)await choose(id);
 if(selected===id&&(byId[id]?.model_url||byId[id]?.flight))zoomToCraft();
}
function drawFlightModel(r,pos){
 flightCraft.visible=mode==='craft'&&flightModelId===r.id&&!!pos;
 craftFill.intensity=flightCraft.visible?4:0;
 if(!flightCraft.visible)return;
 // The selected craft IS the floating origin. Avoid subtracting two absolute
 // interstellar positions after pan, which would quantize a metre-scale view.
 flightCraft.position.set(-panOffset.x/unit,-panOffset.y/unit,-panOffset.z/unit);
 flightCraft.scale.setScalar(.001/unit);
 const direction=new THREE.Vector3(...(burnFlash.visible&&burnVector||pos.slice(3)));
 if(direction.lengthSq()>0)craftPose.quaternion.setFromUnitVectors(thrustAxis,direction.normalize());
}
let burnStarted=-Infinity,burnVector=null,activeBurn=null,resumeAfterBurn=false;
function clearBurn(){
 burnStarted=-Infinity;activeBurn=null;resumeAfterBurn=false;burnFlash.visible=false;burnStatus.hidden=true;
}
function advanceAcrossBurn(r,before,after,ms){
 const b=burnsOf(r).find(b=>b.time_s>before&&b.time_s<=after);
 if(!b)return after;
 ignite(b,ms);resumeAfterBurn=b.time_s<range[1];return b.time_s;
}
const burnStatus=document.createElement('span');burnStatus.setAttribute('role','status');
burnStatus.style.cssText='position:absolute;top:5rem;right:1rem;color:#ffd39a;background:#172130;padding:.45rem .7rem;border-radius:.4rem;pointer-events:none;z-index:2';
burnStatus.hidden=true;$('scene').append(burnStatus);
const replayBurn=document.createElement('button');replayBurn.type='button';replayBurn.textContent='Replay burn';replayBurn.hidden=true;$('event').after(replayBurn);
function burnsOf(r){
 return (r.burns||[]).filter(b=>Number.isFinite(b.time_s)&&Number.isFinite(b.delta_v_km_s)&&b.delta_v_km_s>0).sort((a,b)=>a.time_s-b.time_s);
}
function ignite(b,ms){
 burnStarted=ms;activeBurn=b;
 burnVector=Array.isArray(b.vector_km_s)&&b.vector_km_s.length===3&&b.vector_km_s.every(Number.isFinite)?b.vector_km_s:null;
 // Burns must not silently replace the user's follow camera with an isolated
 // spacecraft close-up. Explicit Replay burn still selects that close-up.
 burnStatus.textContent='Engine burn · Δv '+b.delta_v_km_s.toFixed(2)+' km/s';
}
replayBurn.onclick=()=>{
 const r=byId[selected],b=burnsOf(r)[0];if(!b)return;
 clearBurn();time=b.time_s;playing=false;$('play').textContent='Play';zoomToCraft();
 ignite(b,performance.now());
};
function animateBurn(r,ms){
 const pos=activeBurn&&at(r,activeBurn.time_s);
 const age=(ms-burnStarted)/1600;
 burnFlash.visible=!!pos&&age>=0&&age<1;
 burnStatus.hidden=!burnFlash.visible;
 if(!burnFlash.visible){
  if(age>=1&&resumeAfterBurn){resumeAfterBurn=false;playing=true;$('play').textContent='Pause';}
  return;
 }
 flame.visible=!!burnVector;
 burnFlash.scale.setScalar(Math.max(.12,flightSpan*.55)*(.7+.3*Math.sin(Math.PI*age)));
 flame.material.opacity=(1-age)*.92;halo.material.opacity=(1-age)*.8;
}

const bodyFeatures={
 sun:'Photosphere · visible surface of the Sun', mercury:'Heavily cratered rocky surface',
 venus:'Global cloud cover hides the rocky surface', earth:'Oceans, continents and atmosphere',
 moon:'Cratered highlands and dark basalt plains', mars:'Iron-rich dust, canyons and polar caps',
 jupiter:'Cloud bands and the Great Red Spot', saturn:'Hydrogen atmosphere and icy rings',
 uranus:'Methane absorbs red light', neptune:'Methane clouds and fast winds',
 io:'Volcanically active moon', europa:'Fractured ice shell', ganymede:'Largest moon in the solar system',
 callisto:'Ancient, heavily cratered terrain', titan:'Thick nitrogen atmosphere',
 enceladus:'Bright water ice and south polar plumes'
};
function bodyDetails(r){
 if(!r.radius_km)return;
 row('Radius',r.radius_km.toLocaleString()+' km');
 if(rotationHours[r.id])row('Rotation',Math.abs(rotationHours[r.id]).toLocaleString()+' h'+(rotationHours[r.id]<0?' · retrograde':''));
 if(bodyFeatures[r.id])row('Surface or atmosphere',bodyFeatures[r.id]);
}

const allObjectsButton=document.createElement('button');
allObjectsButton.type='button';allObjectsButton.textContent='All objects';
allObjectsButton.title='Fit all solar-system spacecraft and objects with a saved position at the current time, including distant probes';
allObjectsButton.onclick=()=>{
 const rows=records.filter(r=>!r.flight&&!r.interstellarStar&&!r.proximaPlanet).map(r=>at(r,time)).filter(p=>p&&p.slice(0,3).every(Number.isFinite)).map(p=>[time,...p]);
 if(!rows.length)return;
 panOffset.set(0,0,0);fitRows(rows);
 $('cameraMode').textContent='All saved objects · current time · physical scale';
};
$('fit').after(allObjectsButton);

$('zoom').min='-4';

async function loadFleetOverviewPaths(){
 const queue=D.missions.filter(r=>r.result_url&&!r.segments);
 async function loadNext(){
  while(queue.length){
   const r=queue.shift();
   try{const saved=await json(r.result_url+'?v='+version);if(saved.segments){Object.assign(r,saved);rebuildTrails();}}
   catch(e){console.warn('Saved spacecraft path unavailable',r.name,e.message);}
  }
 }
 await Promise.all([loadNext(),loadNext()]);
}
