"""Apply the live fleet renderer enhancements at explicit integration points."""
from pathlib import Path

def enhance(text):
    def replace(old, new):
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('Unsupported fleet renderer integration: ' + old[:90])
        text = text.replace(old,new,1)

    replace('controls.enablePan=false;', 'controls.enablePan=true;controls.screenSpacePanning=true;controls.mouseButtons.RIGHT=THREE.MOUSE.PAN;')
    replace('function at(r,t){if(!r)return null;', '''function at(r,t){if(!r)return null;
if(r.proximaPlanet){const p=at(interstellar.star,t);if(!p)return null;const offset=proximaOffset(r,t);const w=2*Math.PI/(r.period*DAY);return [...p.slice(0,3).map((v,i)=>v+offset[i]),p[3]-offset[1]*w,p[4]+offset[0]*w,p[5]];}''')
    replace("if(r.radius_km&&r.id!=='pluto'){","if(r.radius_km&&!r.interstellarStar&&r.id!=='pluto'){")
    replace("tex.colorSpace=THREE.SRGBColorSpace;mat=", "tex.colorSpace=THREE.SRGBColorSpace;tex.anisotropy=Math.min(8,renderer.capabilities.getMaxAnisotropy());mat=")
    replace("const mesh=new THREE.Mesh(sphere,mat);","""if(r.proximaPlanet||r.interstellarStar){mat.dispose();mat=new THREE.MeshStandardMaterial({color:r.color||0xf45e36,roughness:.8,emissive:r.interstellarStar?0xff512b:(r.color||0),emissiveIntensity:r.interstellarStar?3:.32});}
const mesh=new THREE.Mesh(sphere,mat);""")
    replace('function detail(r){if(r.flight||r.interstellarStar)', '''function detail(r){zoomCraftButton.hidden=!(r.model_url||r.flight);replayBurn.hidden=!burnsOf(r).length;
if(r.proximaPlanet||r.interstellarStar){proximaDetail(r);return;}
if(r.flight)''')
    replace("const request=++selectionSerial,prev=byId[selected];","const request=++selectionSerial,prev=byId[selected];panOffset.set(0,0,0);clearBurn();")
    replace("if(r.specifications||r.flight)fullPath();else if(r.interstellarStar){mode='follow';distance=4*AU;$('cameraMode').textContent='Proxima Centauri · stellar frame'}else follow();", """if(r.proximaPlanet||r.interstellarStar){mode='proxima';distance=(r.a>1?4:.16)*AU;$('cameraMode').textContent='Proxima Centauri · stellar frame';$('speed').value='1';}
else if(r.specifications||r.flight)fullPath();else follow();""")
    replace("range=r.interstellarStar?[0,r.vectors.at(-1)[0]]","range=r.proximaPlanet?[0,interstellar.star.vectors.at(-1)[0]]:r.interstellarStar?[0,r.vectors.at(-1)[0]]")
    replace("const r=byId[selected];for(const p of D.objects)","""const r=byId[selected];if(r.proximaPlanet||r.interstellarStar){
 for(const p of interstellar.planets){
  const points=Array.from({length:257},(_,i)=>[0,...proximaOrbitPoint(p,i*Math.PI/128)]);
  line(points,p.color,p.candidate?.35:.65);trails.at(-1).userData.frameBody=interstellar.star;
 }
 lastTrailTransform='';return;
}if(r.localOrbit&&range[0]===r.localOrbit.time){
 const body=byId[r.target],samples=r.segments.at(-1);
 const relative=samples.map(([t,...v])=>{const center=at(body,t);return [t,...v.slice(0,3).map((x,i)=>x-center[i])];});
 line(relative,0xb7e87b,.98);trails.at(-1).userData.frameBody=body;lastTrailTransform='';return;
}for(const p of D.objects)""")
    replace("if(playing){time=Math.min(range[1],time+dt*Number($('speed').value)*DAY);if(time===range[1])",
            "if(playing){const next=Math.min(range[1],time+dt*Number($('speed').value)*DAY);time=advanceAcrossBurn(byId[selected],time,next,ms);if(ms===burnStarted||time===range[1])")
    replace("$('time').oninput=()=>time=range[0]+Number($('time').value)/10000*(range[1]-range[0]);",
            "$('time').oninput=()=>{clearBurn();playing=false;$('play').textContent='Play';time=range[0]+Number($('time').value)/10000*(range[1]-range[0]);};")
    replace("$('play').onclick=()=>{playing=!playing;", "$('play').onclick=()=>{clearBurn();playing=!playing;")
    start=text.index('controls.update();distance*=')
    end=text.index("const rect=$('scene')",start)
    text=text[:start]+"""orbitCamera();unit=distance/4;const r=byId[selected],pos=at(r,time);
if(mode==='path')origin=[...fixed];else{
 const anchor=mode==='proxima'?at(interstellar.star,time):mode==='encounter'?at(byId[r.target],time):pos;
 if(anchor)origin=anchor.slice(0,3);
}
origin=origin.map((x,i)=>x+panOffset.getComponent(i));animateBurn(r,ms);drawFlightModel(r,pos);
"""+text[end:]
    replace("o.mesh.scale.setScalar((o.r.radius_km||0)/unit);","""const hours=rotationHours[o.r.id];if(hours)o.mesh.rotation.y=(time/(hours*3600)%1)*2*Math.PI;
o.mesh.scale.setScalar(o.r.proximaPlanet?Math.max(.012,.0018*AU/unit):(o.r.radius_km||0)/unit);""")
    replace("if(o.r.id==='sun')sunlight.position.copy(o.mesh.position)","if(o.r.id==='sun'||o.r.interstellarStar&&(mode==='proxima'||r.flight&&mode==='encounter'))sunlight.position.copy(o.mesh.position)")
    replace("const sunVisual=visuals.get('sun');","const sunVisual=visuals.get(mode==='proxima'||r.flight&&mode==='encounter'?'proxima-centauri':'sun');")
    replace("for(const l of trails){const attr=l.geometry.attributes.position;",
            "for(const l of trails){const anchor=l.userData.frameBody?at(l.userData.frameBody,time):null;const attr=l.geometry.attributes.position;")
    replace("attr.setXYZ(i,(p[1]-origin[0])/unit,(p[2]-origin[1])/unit,(p[3]-origin[2])/unit)",
            "attr.setXYZ(i,(p[1]+(anchor?.[0]??0)-origin[0])/unit,(p[2]+(anchor?.[1]??0)-origin[1])/unit,(p[3]+(anchor?.[2]??0)-origin[2])/unit)")
    replace("['Stellar destinations',[interstellar.star]]","['Proxima system',[interstellar.star,...interstellar.planets]]")
    replace("$('proxima').hidden=false;","setupProxima();$('proxima').hidden=false;$('proxima').textContent='Proxima expedition';const system=document.createElement('button');system.type='button';system.textContent='Explore Proxima system';system.onclick=()=>choose(interstellar.star.id);$('proxima').after(system);")
    replace("interstellar.star,...interstellar.craft]:[])","interstellar.star,...interstellar.planets,...interstellar.craft]:[])")
    replace("try{[D,starData]=await",Path(__file__).with_name('path-precision.js').read_text()+"\n"+Path(__file__).with_name('flight-visuals.js').read_text()+"\ntry{[D,starData]=await")
    replace("Click an object to select · Drag to orbit · Scroll to zoom","Click to select · Left drag to orbit · Right drag to pan · Scroll to zoom")
    replace("Drag to orbit · Scroll to zoom · Use Encounter","Left drag to orbit · Right drag to pan · Scroll to zoom · Use Encounter")
    replace("function fullPath(){fitRows", "function fullPath(){panOffset.set(0,0,0);if(byId[selected].proximaPlanet||byId[selected].interstellarStar){mode='proxima';distance=(byId[selected].a>1?4:.16)*AU;return;}fitRows")
    replace("function follow(){mode=", "function follow(preserveScale=false){const pos=selectedFocusPosition();if(!pos)return;origin=pos.slice(0,3);panOffset.set(0,0,0);mode=")
    replace("distance=byId[selected].radius_km?", "distance=preserveScale?distance:byId[selected].radius_km?")
    replace("$('follow').onclick=follow;", "$('follow').onclick=()=>follow(true);")
    replace("$('fit').onclick=async()=>{","$('fit').onclick=async()=>{panOffset.set(0,0,0);")
    replace("$('event').onclick=()=>{","$('event').onclick=()=>{panOffset.set(0,0,0);")
    replace("const c=r.specifications;if(c){","bodyDetails(r);const c=r.specifications;if(c){")
    replace("if(byId[selected].flight||byId[selected].interstellarStar){","if(byId[selected].flight||byId[selected].interstellarStar||byId[selected].proximaPlanet){")
    replace("down={x:e.clientX,y:e.clientY}","down=e.button===0?{x:e.clientX,y:e.clientY}:null")
    replace("const transform=origin.join(',')+','+unit;", "const transform=origin.join(',')+','+unit+(trails.some(l=>l.userData.frameBody)?','+time:'');")
    replace("if(inspected){inspectScene.remove(inspected);", "if(inspected){detachFlightModel();inspectScene.remove(inspected);")
    replace("inspectScene.add(inspected);const radius=", "setFlightModel(r,inspected,size);inspectScene.add(inspected);const radius=")
    replace("label.onclick=()=>choose(r.id);", "label.onclick=()=>pickSceneObject(r.id);")
    replace("if(picked)choose(picked)", "if(picked)pickSceneObject(picked)")
    replace("o.mesh.visible=o.dot.visible=!!p;", "o.mesh.visible=!!p;o.dot.visible=!!p&&!(flightCraft.visible&&o.r.id===selected);")
    replace("o.label.hidden=false;o.label.style.left=x+'px';", "o.label.hidden=flightCraft.visible&&o.r.id===selected;o.label.style.left=x+'px';")
    replace("Click to select · Left drag to orbit · Right drag to pan · Scroll to zoom", "Click a spacecraft for a close-up · Left drag to orbit · Right drag to pan")
    replace("size:r.specifications?12:7", "size:r.specifications||r.category==='spacecraft'?14:8")
    replace("size:r.specifications||r.category==='spacecraft'?14:8,sizeAttenuation:false,transparent:true,depthWrite:false,depthTest:true", "size:r.specifications||r.category==='spacecraft'?14:8,sizeAttenuation:false,transparent:true,depthWrite:false,depthTest:!(r.specifications||r.category==='spacecraft')")
    replace("o.dot.position.copy(o.mesh.position);", "o.dot.position.copy(o.mesh.position);o.dot.material.size=o.r.id===selected?20:(o.r.specifications||o.r.category==='spacecraft'?14:8);")
    replace("o.mesh.position.set(...p.slice(0,3).map((v,i)=>(v-origin[i])/unit));", "if(o.r.id===selected&&(mode==='follow'||mode==='craft'))o.mesh.position.set(-panOffset.x/unit,-panOffset.y/unit,-panOffset.z/unit);else o.mesh.position.set(...p.slice(0,3).map((v,i)=>(v-origin[i])/unit));")
    replace("line(p.vectors,0x40546b,.27);", "line(p.vectors,0x648cb8,.6);for(const c of D.missions)if(c.id!==selected&&c.segments)for(const rows of c.segments)line(rows,0x7aa87d,.4);for(const c of D.known||[])if(c.id!==selected&&c.category==='spacecraft')line(c.vectors,0x63b9dc,.5);")
    replace("(b.r.id===selected)-(a.r.id===selected)||b.mesh.position.lengthSq()-a.mesh.position.lengthSq()", "(b.r.id===selected)-(a.r.id===selected)||Number(!!(b.r.specifications||b.r.category==='spacecraft'))-Number(!!(a.r.specifications||a.r.category==='spacecraft'))||a.mesh.position.lengthSq()-b.mesh.position.lengthSq()")
    replace("if(p.z< -1||p.z>1||Math.abs(p.x)>1||Math.abs(p.y)>1||active.some", "if(p.z< -1||p.z>1||Math.abs(p.x)>1||Math.abs(p.y)>1||o.r.id!==selected&&active.some")
    replace("o.textContent=r.name;if(r.vectors", "o.textContent=r.name+(r.specifications&&!r.segments&&!r.result_url?' · path pending':'');if(r.vectors")
    # Close-ups use the same world as follow mode. Do not silently hide other
    # spacecraft, labels or trajectories when the camera scale changes.
    replace("const l=new THREE.Line(geometry,", "const precisePath=!!byId[selected]?.flight&&!!byId[selected].segments?.includes(rows);const LineType=precisePath?THREE.LineSegments:THREE.Line;const l=new LineType(geometry,")
    replace("l.userData.rows=rows;", "l.userData.rows=rows;l.userData.precisePath=precisePath;")
    trail_start=text.index("const transform=origin.join(',')")
    trail_end=text.index("if(ms-lastSky>100)",trail_start)
    text=text[:trail_start]+"""const transform=origin.join(',')+','+unit+(trails.some(l=>l.userData.frameBody)?','+time:'');
if(transform!==lastTrailTransform){lastTrailTransform=transform;for(const l of trails){
 const rows=l.userData.rows,anchor=l.userData.frameBody?at(l.userData.frameBody,time):null;
 const localOrigin=anchor?origin.map((x,i)=>x-anchor[i]):origin;
 const selectedPath=!anchor&&(r.segments?.includes(rows)||r.vectors===rows);
 if(!l.userData.precisePath){
  const attr=l.geometry.attributes.position;
  rows.forEach((p,i)=>attr.setXYZ(i,(p[1]-localOrigin[0])/unit,(p[2]-localOrigin[1])/unit,(p[3]-localOrigin[2])/unit));
  attr.needsUpdate=true;l.geometry.computeBoundingSphere();continue;
 }
 const follows=mode==='follow'||mode==='craft';
 const vertices=precisionPathVertices(rows,localOrigin,unit,{
  halfExtent:camera.far+8,
  anchorTime:selectedPath&&pos?time:undefined,
  anchorOffsetKm:selectedPath&&pos?(follows?[-panOffset.x,-panOffset.y,-panOffset.z]:pos.slice(0,3).map((x,i)=>x-origin[i])):undefined
 });
 let attr=l.geometry.attributes.position;
 if(attr.array.length<vertices.length){const capacity=6*Math.max(1,2**Math.ceil(Math.log2(vertices.length/6)));attr=new THREE.BufferAttribute(new Float32Array(capacity),3);attr.setUsage(THREE.DynamicDrawUsage);l.geometry.setAttribute('position',attr);}
 attr.array.set(vertices);attr.array.fill(0,vertices.length);attr.needsUpdate=true;
 l.geometry.setDrawRange(0,vertices.length/3);l.geometry.computeBoundingSphere();
}}
"""+text[trail_end:]
    replace("(distance/AU).toFixed(4)+' AU'", "distance<1?(distance*1000).toFixed(1)+' m':distance<.001*AU?distance.toFixed(1)+' km':(distance/AU).toFixed(4)+' AU'")
    replace("$('runState').textContent='LIVE SAVED WORK · '+new Date().toLocaleTimeString()", "$('runState').textContent='SAVED DATA · '+D.missions.filter(m=>m.segments||m.result_url).length+' / 30 spacecraft paths'")
    replace("requestAnimationFrame(draw);\n(async()=>", "requestAnimationFrame(draw);loadFleetOverviewPaths();\n(async()=>")
    replace("if(ms-lastUi>150){lastUi=ms;", "if(ms-lastUi>150){lastUi=ms;coverageStatus.hidden=time<=END;")
    return text
