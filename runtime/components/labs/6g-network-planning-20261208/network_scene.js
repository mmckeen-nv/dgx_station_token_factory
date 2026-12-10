import * as THREE from '../6g-city-propagation-20261119/viewer/vendor/three.module.js';
import {OrbitControls} from '../6g-city-propagation-20261119/viewer/vendor/OrbitControls.js';
import {mergeGeometries} from '../6g-city-propagation-20261119/viewer/vendor/BufferGeometryUtils.js';

window.createNetworkScene = function (node,plan,geometry,inspect) {
  const scene=new THREE.Scene();
  scene.background=new THREE.Color('#182a31');
  const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});
  renderer.setPixelRatio(Math.min(devicePixelRatio||1,2));
  const canvas=renderer.domElement;canvas.setAttribute('aria-label','Orbitable 3D city, towers and sampled street coverage');
  node.replaceChildren(canvas);
  const camera=new THREE.PerspectiveCamera(40,1,1,5500);
  const orbit=new OrbitControls(camera,canvas);
  orbit.minDistance=120;orbit.maxDistance=2900;orbit.maxPolarAngle=Math.PI*.475;
  orbit.addEventListener('change',draw);
  scene.add(new THREE.HemisphereLight(0xffffff,0x59747a,1.8));
  const sun=new THREE.DirectionalLight(0xffedd3,2.1);sun.position.set(-450,900,400);scene.add(sun);
  const xyz=([e,n,z])=>[e,z,-n];
  function buffer(points) {
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(points,3));return g;
  }
  const terrain=geometry.terrain, [x0,y0,x1,y1]=terrain.bounds;
  const verts=[],tri=[];
  for(let j=0;j<terrain.ny;j++)for(let i=0;i<terrain.nx;i++){
    verts.push(...xyz([x0+(x1-x0)*i/(terrain.nx-1),y0+(y1-y0)*j/(terrain.ny-1),terrain.heights_m[j][i]]));
    if(i+1<terrain.nx&&j+1<terrain.ny){const k=j*terrain.nx+i;tri.push(k,k+1,k+terrain.nx+1,k,k+terrain.nx+1,k+terrain.nx);}
  }
  const ground=buffer(verts);ground.setIndex(tri);ground.computeVertexNormals();
  scene.add(new THREE.Mesh(ground,new THREE.MeshLambertMaterial({color:0x304849})));
  const parts=[];
  for(let j=0;j<plan.buildings.length;j++){
    const [outer,...holes]=plan.buildings[j], [base,height]=geometry.envelopes[j];
    const path=ring=>ring.map(([x,y])=>new THREE.Vector2(x,y));
    const shape=new THREE.Shape(path(outer));shape.holes=holes.map(r=>new THREE.Path(path(r)));
    if(height<=0||outer.length<3)continue;
    const wall=new THREE.ExtrudeGeometry(shape,{depth:height,bevelEnabled:false});wall.rotateX(-Math.PI/2);wall.translate(0,base,0);parts.push(wall);
  }
  if(parts.length){
    const blocks=mergeGeometries(parts);scene.add(new THREE.Mesh(blocks,new THREE.MeshLambertMaterial({color:0x829493})));
    for(const part of parts)part.dispose();
  }
  const road=[];
  for(let j=0;j<plan.roads.length;j++){const path=plan.roads[j],z=geometry.road_z[j];for(let i=1;i<path.length;i++){
    for(const k of [i-1,i])road.push(...xyz([path[k][0],path[k][1],z[k]+.35]));
  }}
  scene.add(new THREE.LineSegments(buffer(road),new THREE.LineBasicMaterial({color:0xa7b4a7,opacity:.6,transparent:true})));
  const rx=buffer(plan.receivers.flatMap(xyz));
  rx.setAttribute('color',new THREE.Float32BufferAttribute(new Float32Array(plan.receivers.length*3),3));
  const points=new THREE.Points(rx,new THREE.PointsMaterial({vertexColors:true,size:4,sizeAttenuation:false}));
  scene.add(points);
  const colors=[new THREE.Color('#db907e'), new THREE.Color('#53d0b0')];
  const count=Math.max(...plan.history.map(row=>row.sites.length)), stems=new THREE.InstancedMesh(new THREE.CylinderGeometry(1.4,2.1,1,6),new THREE.MeshLambertMaterial({color:0xffdc76}),count);
  const heads=new THREE.InstancedMesh(new THREE.OctahedronGeometry(1),new THREE.MeshBasicMaterial({color:0xffdc76}),count);
  const halo=new THREE.Mesh(new THREE.TorusGeometry(12,1.4,6,28),new THREE.MeshBasicMaterial({color:0xffffff,depthTest:false}));
  halo.rotation.x=-Math.PI/2;halo.renderOrder=1;halo.visible=false;
  scene.add(stems,heads,halo);stems.frustumCulled=false;heads.frustumCulled=false;
  const routes=new THREE.Group();
  const legShape=new THREE.CylinderGeometry(1,1,1,8);
  const markerShape=new THREE.SphereGeometry(1,12,8);
  const materials={};
  for(const [name,color] of Object.entries({direct:'#52e9ff',reflected:'#ff9774',receiver:'#ffffff',serving:'#ffdc76'})){
    materials[name]=new THREE.MeshBasicMaterial({color,depthTest:false,depthWrite:false});
  }
  const up=new THREE.Vector3(0,1,0);
  function dot(position,radius,material){
    const bead=new THREE.Mesh(markerShape,material);
    bead.position.copy(position);bead.scale.setScalar(radius);bead.renderOrder=5;routes.add(bead);
  }
  let linkBounds=null;
  function traceLink(link){
    routes.clear();linkBounds=null;
    if(!link)return;
    const end=new THREE.Vector3(...xyz(plan.receivers[link.receiver]));
    linkBounds=new THREE.Box3().expandByPoint(end);
    dot(end,4,materials.receiver);
    if(link.tower<0)return;
    const start=new THREE.Vector3(...xyz(plan.sites[link.site]));
    linkBounds.expandByPoint(start);dot(start,5,materials.serving);
    for(const path of link.paths){
      const material=path.bounces.length?materials.reflected:materials.direct;
      const corners=path.bounces.map(p=>new THREE.Vector3(...xyz(p)));
      const dbm=10*Math.log10(link.mw*path.gain);
      const radius=THREE.MathUtils.clamp(1.1+(dbm+105)*.036,.7,3.3);
      let a=start;
      for(const b of [...corners,end]){
        linkBounds.expandByPoint(b);
        const dir=new THREE.Vector3().subVectors(b,a),length=dir.length();
        if(length>0){
          const leg=new THREE.Mesh(legShape,material);
          leg.position.addVectors(a,b).multiplyScalar(.5);
          leg.quaternion.setFromUnitVectors(up,dir.multiplyScalar(1/length));
          leg.scale.set(radius,length,radius);leg.renderOrder=3;routes.add(leg);
        }
        a=b;
      }
      for(const corner of corners)dot(corner,radius*2.1,material);
    }
  }
  function frameLink(){
    if(!linkBounds)return;
    const sphere=linkBounds.getBoundingSphere(new THREE.Sphere());
    const direction=camera.position.clone().sub(orbit.target).normalize();
    const vFov=THREE.MathUtils.degToRad(camera.fov)/2;
    const halfAngle=Math.min(vFov,Math.atan(Math.tan(vFov)*camera.aspect));
    const distance=THREE.MathUtils.clamp((sphere.radius+35)/Math.sin(halfAngle),200,orbit.maxDistance);
    orbit.target.copy(sphere.center);camera.position.copy(sphere.center).addScaledVector(direction,distance);
    orbit.update();draw();
  }
  scene.add(routes);
  let current;
  const dummy=new THREE.Object3D();
  function draw(){if(node.clientWidth)renderer.render(scene,camera);}
  function resize(){
    if(!node.clientWidth||!node.clientHeight)return;
    renderer.setSize(node.clientWidth,node.clientHeight,false);camera.aspect=node.clientWidth/node.clientHeight;camera.updateProjectionMatrix();draw();
  }
  function reset(){
    const mid=plan.receivers.reduce((s,p)=>s+p[2],0)/plan.receivers.length;
    orbit.target.set(0,mid,0);
    const dist=1040*Math.max(1,.9/camera.aspect);
    camera.position.set(dist*.59,mid+dist*.84,dist*.76);orbit.update();draw();
  }
  const relocationGeometry=new THREE.BufferGeometry();
  relocationGeometry.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(count*6),3));
  const relocation=new THREE.LineSegments(relocationGeometry,new THREE.LineDashedMaterial({color:0xe6ca75,dashSize:5,gapSize:4,transparent:true,opacity:.78,depthTest:false}));
  const originsGeometry=new THREE.BufferGeometry();
  originsGeometry.setAttribute('position',new THREE.Float32BufferAttribute(new Float32Array(count*3),3));
  const origins=new THREE.Points(originsGeometry,new THREE.PointsMaterial({color:0xffe697,size:5,sizeAttenuation:false,depthTest:false}));
  for(const mesh of [relocation,origins]){mesh.renderOrder=2;mesh.frustumCulled=false;scene.add(mesh);}
  function update(row,selected,link,baseline,showMoves){
    stems.count=heads.count=row.sites.length;
    const positions=relocationGeometry.getAttribute('position'),starts=originsGeometry.getAttribute('position');
    let lines=0;
    if(showMoves)for(let i=0;i<row.sites.length;i++){
      if(selected?.kind==='tower' && selected.id!==i)continue;
      const from=baseline.sites[i],to=row.sites[i];
      if(from===to)continue;
      const source=xyz(plan.sites[from]);
      positions.setXYZ(lines*2,...source);positions.setXYZ(lines*2+1,...xyz(plan.sites[to]));
      starts.setXYZ(lines,...source);lines++;
    }
    positions.needsUpdate=true;starts.needsUpdate=true;
    relocationGeometry.setDrawRange(0,lines*2);originsGeometry.setDrawRange(0,lines);
    relocation.computeLineDistances();
    current=row;
    const attr=rx.getAttribute('color');
    row.served.forEach((served,i)=>colors[Number(served)].toArray(attr.array,3*i));attr.needsUpdate=true;
    row.sites.forEach((sid,i)=>{
      const [e,n,z]=plan.sites[sid];dummy.position.set(e,z-6,-n);dummy.scale.set(1,12,1);dummy.updateMatrix();stems.setMatrixAt(i,dummy.matrix);
      dummy.position.y=z;dummy.scale.setScalar(3.6+3*Math.sqrt(row.mw[i]/800));dummy.updateMatrix();heads.setMatrixAt(i,dummy.matrix);
    });
    stems.instanceMatrix.needsUpdate=true;heads.instanceMatrix.needsUpdate=true;heads.computeBoundingSphere();stems.computeBoundingSphere();
    traceLink(link);
    halo.visible=!!selected;
    if(selected){const p=selected.kind==='tower'?plan.sites[row.sites[selected.id]]:plan.receivers[selected.id];halo.position.fromArray(xyz(p));}
    draw();
  }
  const ray=new THREE.Raycaster();let down;
  canvas.addEventListener('pointerdown',e=>{down=[e.clientX,e.clientY]});
  canvas.addEventListener('pointerup',e=>{
    if(!current||!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>4)return;
    const r=canvas.getBoundingClientRect();ray.setFromCamera(new THREE.Vector2(2*(e.clientX-r.left)/r.width-1,1-2*(e.clientY-r.top)/r.height),camera);
    const hit=ray.intersectObjects([heads,stems])[0];if(hit){inspect({kind:'tower',id:hit.instanceId});return}
    ray.params.Points.threshold=4;const pt=ray.intersectObject(points)[0];if(pt)inspect({kind:'street',id:pt.index});
  });
  new ResizeObserver(resize).observe(node);resize();reset();
  return {update,reset,resize,frameLink};
};
