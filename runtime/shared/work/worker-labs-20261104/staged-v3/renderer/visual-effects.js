// Presentation only. No ephemeris, geometry scale, trajectory or validation changes.
import * as THREE from './vendor/three.module.js';
import {EffectComposer} from './vendor/EffectComposer.js';
import {RenderPass} from './vendor/RenderPass.js';
import {UnrealBloomPass} from './vendor/UnrealBloomPass.js';
import {OutputPass} from './vendor/OutputPass.js';
import {RoomEnvironment} from './vendor/RoomEnvironment.js';
export function postProcessing(renderer,scene,camera){
 const target=new THREE.WebGLRenderTarget(1,1,{type:THREE.HalfFloatType,samples:Math.min(4,renderer.capabilities.maxSamples)});
 const composer=new EffectComposer(renderer,target);const renderPass=new RenderPass(scene,camera);composer.addPass(renderPass);
 const bloom=new UnrealBloomPass(new THREE.Vector2(1,1),.42,.65,1.05);composer.addPass(bloom);composer.addPass(new OutputPass());
 return {resize:(w,h)=>composer.setSize(w,h),render:()=>composer.render(),setCamera:c=>{renderPass.camera=c},bloom};
}
export function glowMap(){
 const canvas=document.createElement('canvas');canvas.width=canvas.height=128;const ctx=canvas.getContext('2d'),g=ctx.createRadialGradient(64,64,0,64,64,64);
 g.addColorStop(0,'rgba(255,255,255,1)');g.addColorStop(.15,'rgba(255,255,255,1)');g.addColorStop(.32,'rgba(255,255,255,.35)');g.addColorStop(1,'rgba(255,255,255,0)');ctx.fillStyle=g;ctx.fillRect(0,0,128,128);const tex=new THREE.CanvasTexture(canvas);tex.colorSpace=THREE.SRGBColorSpace;return tex;
}
export function atmosphere(body,id){
 const presets={earth:[0x488dff,1.017,.8],venus:[0xf2bf79,1.018,.4],mars:[0xdf8254,1.022,.23],titan:[0xe0a451,1.065,.5],jupiter:[0xc5ab8c,1.009,.18],saturn:[0xdcc995,1.01,.2],uranus:[0x74d3dc,1.018,.35],neptune:[0x408cff,1.016,.45]};
 if(!presets[id])return null;const [color,scale,strength]=presets[id];
 const material=new THREE.ShaderMaterial({uniforms:{tint:{value:new THREE.Color(color)},sun:{value:new THREE.Vector3()},strength:{value:strength}},vertexShader:`varying vec3 worldPosition;varying vec3 worldNormal;
 #include <common>
 #include <logdepthbuf_pars_vertex>
 void main(){vec4 w=modelMatrix*vec4(position,1.);worldPosition=w.xyz;worldNormal=normalize(mat3(modelMatrix)*normal);gl_Position=projectionMatrix*viewMatrix*w;
 #include <logdepthbuf_vertex>
 }`,fragmentShader:`uniform vec3 tint;uniform vec3 sun;uniform float strength;varying vec3 worldPosition;varying vec3 worldNormal;
 #include <common>
 #include <logdepthbuf_pars_fragment>
 void main(){
 #include <logdepthbuf_fragment>
 vec3 N=normalize(worldNormal),V=normalize(cameraPosition-worldPosition),L=normalize(sun-worldPosition);float rim=pow(1.-abs(dot(N,V)),3.2);float lit=smoothstep(-.22,.6,dot(N,L));gl_FragColor=vec4(tint*(1.1+lit*.6),rim*strength*(.025+lit));}`,transparent:true,depthWrite:false,side:THREE.BackSide,blending:THREE.AdditiveBlending});
 const shell=new THREE.Mesh(new THREE.SphereGeometry(1,64,40),material);shell.scale.setScalar(scale);body.add(shell);return shell;
}
export function studio(renderer,scene){
 const pmrem=new THREE.PMREMGenerator(renderer),room=new RoomEnvironment(),target=pmrem.fromScene(room,.025);scene.environment=target.texture;scene.environmentIntensity=.6;room.dispose();pmrem.dispose();
 renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;renderer.shadowMap.autoUpdate=false;
 const key=new THREE.DirectionalLight(0xffebd1,2.5);key.castShadow=true;key.shadow.mapSize.set(2048,2048);key.shadow.bias=-.00005;key.shadow.normalBias=.015;scene.add(key);
 const fill=new THREE.DirectionalLight(0x9dc7ff,.4);scene.add(fill);const rim=new THREE.DirectionalLight(0xc4ebff,1.3);scene.add(rim);scene.add(new THREE.AmbientLight(0xb6cde2,.12));
 return {frame(radius){key.position.set(-2,-3,4).multiplyScalar(radius);fill.position.set(3,2,1).multiplyScalar(radius);rim.position.set(1,3,3).multiplyScalar(radius);const c=key.shadow.camera;c.left=c.bottom=-radius*1.2;c.right=c.top=radius*1.2;c.near=radius*.01;c.far=radius*12;c.updateProjectionMatrix();key.shadow.normalBias=radius*.001;renderer.shadowMap.needsUpdate=true;}};
}
export function spacecraftMaterials(root){
 // The procedural design palette is authored in sRGB bytes. Convert it once for linear PBR lighting.
 const converted=new WeakSet();
 root.traverse(mesh=>{if(!mesh.isMesh)return;const name=mesh.name.toLowerCase(),old=mesh.material,colors=mesh.geometry.attributes.color;
 if(colors&&!converted.has(colors)){const c=new THREE.Color();for(let i=0;i<colors.count;i++){c.setRGB(colors.getX(i),colors.getY(i),colors.getZ(i)).convertSRGBToLinear();colors.setXYZ(i,c.r,c.g,c.b)}colors.needsUpdate=true;converted.add(colors)}
 const m=new THREE.MeshPhysicalMaterial({vertexColors:!!mesh.geometry.attributes.color,flatShading:!mesh.geometry.attributes.normal,metalness:.68,roughness:.36,envMapIntensity:.6,color:old?.color?.clone()||new THREE.Color(0xffffff)});
 if(name.includes('paraboloid'))m.side=THREE.DoubleSide;
 if(name.includes('insulated')){m.metalness=.88;m.roughness=.26;}
 else if(name.includes('solar_panel')){m.metalness=.32;m.roughness=.13;m.clearcoat=1;m.clearcoatRoughness=.12;}
 else if(name.includes('sail_quadrant')){m.metalness=.9;m.roughness=.24;m.side=THREE.DoubleSide;}
 else if(name.includes('paraboloid')||name.includes('radiator')){m.metalness=.87;m.roughness=.3;}
 else if(name.includes('sensor')||name.includes('instrument')){m.metalness=.3;m.roughness=.25;m.clearcoat=.8;}
 else if(name.includes('thruster')){m.metalness=.8;m.roughness=.4;}
 mesh.material=m;mesh.castShadow=true;mesh.receiveShadow=true;for(const item of Array.isArray(old)?old:[old])item?.dispose();
 });
}
