import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js';
import {RenderPass} from 'three/addons/postprocessing/RenderPass.js';
import {SSAOPass} from 'three/addons/postprocessing/SSAOPass.js';
import {OutputPass} from 'three/addons/postprocessing/OutputPass.js';
import {Line2} from 'three/addons/lines/Line2.js';
import {LineMaterial} from 'three/addons/lines/LineMaterial.js';
import {LineGeometry} from 'three/addons/lines/LineGeometry.js';
import {buildResearchLayers} from './research.js';
import {makeFurniture,material,fabric} from './furniture.js';
import {handlePoints,resizeObject,HANDLES,TOP,toWorld} from './resize.js';
// A GLB without a material gets glTF's default metalness 1; with no environment map such a surface takes no ambient and renders black.
// Library models may also be wound inconsistently. Textured models keep their shading.
// Parsed GLB models, once per resource for every scene of the page (the editor's and the render beside the video): asset id ->
// {data, scene}; a resource whose data changed (replaced) is parsed again; ids absent from the current project are dropped on rebuild.
// Copies share geometry and materials (nothing here changes a model's material per object: the selection is a separate box).
export const GLB={cache:new Map(),parses:0};
// A model comes inside the project (a.data, base64) or by its address (a.url, the building-scale server): fetched at most GLB.limit at a
// time (a floor has ~1100 models); a failed fetch is a failed model (placeholder and message) and is tried again on the next rebuild.
GLB.limit=8;GLB.active=0;GLB.queue=[];GLB.fetches=0;
function limited(job){return new Promise((resolve,reject)=>{const run=()=>{GLB.active++;job().then(resolve,reject).finally(()=>{GLB.active--;GLB.queue.shift()?.()})};GLB.active<GLB.limit?run():GLB.queue.push(run)})}
// A model by address only from this server's own /api/ (a project from somebody's file must not send the browser elsewhere), within
// GLB.maxBytes (the server's blob limit) and GLB.timeoutMs, same-origin credentials; anything else is a failed model with no request.
GLB.maxBytes=100*1024*1024;GLB.timeoutMs=60000;GLB.bytes=a=>assetBytes(a);  // (for checks)
function ownAssetUrl(url){try{const here=new URL(globalThis.location?.href||'http://localhost/'),u=new URL(String(url),here);return u.origin===here.origin&&/^https?:$/.test(u.protocol)&&u.pathname.startsWith('/api/')?u.href:null}catch{return null}}
async function assetBytes(a){
 if(a.data)return Uint8Array.from(atob(a.data),c=>c.charCodeAt(0)).buffer;
 const url=ownAssetUrl(a.url);if(!url)throw new Error('недопустимый адрес ресурса');
 return limited(async()=>{
  GLB.fetches++;const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),GLB.timeoutMs);
  try{
   const r=await fetch(url,{credentials:'same-origin',signal:ac.signal});if(!r.ok)throw new Error(`модель не загрузилась (HTTP ${r.status})`);
   const declared=Number(r.headers?.get?.('Content-Length'));if(declared>GLB.maxBytes){ac.abort();throw new Error('модель больше допустимого размера')}
   if(!r.body?.getReader)return r.arrayBuffer();
   const reader=r.body.getReader(),parts=[];let size=0;
   for(;;){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>GLB.maxBytes){ac.abort();reader.cancel?.();throw new Error('модель больше допустимого размера')}parts.push(value)}
   const out=new Uint8Array(size);let at=0;for(const p of parts){out.set(p,at);at+=p.byteLength}return out.buffer;
  }catch(e){if(ac.signal.aborted&&e.name==='AbortError')throw new Error('модель не загрузилась за отведённое время');throw e}
  finally{clearTimeout(timer)}
 });
}
function parsedAsset(a){const src=a.data||a.url;let e=GLB.cache.get(a.id);if(e&&e.src===src)return e.scene;
 e={src,scene:(async()=>{const buffer=await assetBytes(a),g=await new GLTFLoader().parseAsync(buffer,'');GLB.parses++;
  g.scene.traverse(m=>{if(m.isMesh){m.castShadow=true;m.receiveShadow=true;tuneAssetMaterial(m)}});return g.scene})()};
 e.scene.then(()=>{e.ready=true},()=>{if(GLB.cache.get(a.id)===e)GLB.cache.delete(a.id)});GLB.cache.set(a.id,e);return e.scene}
// The object's group as makeFurniture makes it (id, catalogue scale, position, turn) without the procedural placeholder — for an object
// whose model is parsed already: the copy of the model goes into it at once, the placeholder would only be thrown away (~4 ms each).
function furnitureFrame(o,catalog=[]){const g=new THREE.Group(),def=catalog.find(c=>c.id===o.catalogId)||{};g.userData.objectId=o.id;
 if(def.size)g.scale.set(o.size[0]/def.size[0],o.size[1]/def.size[1],o.size[2]/def.size[2]);g.position.fromArray(o.position);g.rotation.y=o.rotation||0;return g}
function tuneAssetMaterial(m){const mat=m.material;if(!mat.metalnessMap)mat.metalness=0;mat.side=THREE.DoubleSide;if(!mat.map)mat.flatShading=true;mat.needsUpdate=true}
// replay: width of the camera path in screen px, depth of the camera frustum in m; points: size in m (1.6 × the cloud's .035),
// a point appears flashGrow times larger and shrinks to its size in flashSec seconds (Bulat 17.11: «не только цвет»)
// A floor zone drawn in the editor (Bulat 17.11 «дорисовать пол»): a patch, not a room — no label, not counted; its floor a little
// below the rooms' floors and its ceiling a little above theirs, so where it overlaps a room the room's surfaces stay in front.
// Ceiling items (17.11): lamps, grilles, frames of the faculty's ceilings — a floor object kept at its height (keepHeight) whose bottom
// is CEILING_MIN or more above its level's floor. On the plan they are hidden by default and never win a click over what is under them.
export const CEILING_MIN=2.0;
export const isCeilingItem=o=>!!o&&(o.mount||'floor')==='floor'&&o.keepHeight===true&&o.position?.[1]>=CEILING_MIN;
export const isPatch=r=>!!r&&(r.patch===true||/^f\d+$/.test(r.id||''));
export const REPLAY_VIEW={pathWidth:3,frustumDepth:1,pointSize:.056,flashGrow:3.5,flashSec:.5};
const flashOf=age=>{const a=Math.min(1,Math.max(0,age));return 1-a*a*(3-2*a)};  // 1 at the appearance -> 0 when grown old (the shader's twin)
export class RoomScene{
 constructor(container,callbacks={}){this.pendingAssets=new Set();this.assetErrors=new Map();this.el=container;this.cb=callbacks;this.scene=new THREE.Scene();this.scene.background=new THREE.Color('#f2eee9');this.renderer=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});this.renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));this.renderer.shadowMap.enabled=true;this.renderer.shadowMap.type=THREE.PCFShadowMap;this.renderer.shadowMap.autoUpdate=false;this.renderer.outputColorSpace=THREE.SRGBColorSpace;this.renderer.toneMapping=THREE.ACESFilmicToneMapping;this.renderer.toneMappingExposure=1.12;container.append(this.renderer.domElement);this.camera=new THREE.PerspectiveCamera(36,1,.1,180);this.ortho=new THREE.OrthographicCamera(-9,9,9,-9,.1,180);this.activeCamera=this.camera;this.controls=new OrbitControls(this.camera,this.renderer.domElement);this.controls.addEventListener('change',()=>{this.dirty=true;if(this.sunFollow)this.placeSun()});this.controls.addEventListener('start',()=>{this.autoFit=false});/* a user's gesture: resize no longer refits *//* OrbitControls' wheel and pinch handler calls update() itself: the change was spent there and animate() drew nothing (Bulat 17.11) */this.controls.enableDamping=true;this.controls.dampingFactor=.09;this.controls.maxPolarAngle=Math.PI*.48;this.controls.minDistance=2;this.controls.maxDistance=55;this.controls.target.set(4,0,3);this.camera.position.set(14,15,18);this.scene.add(new THREE.HemisphereLight('#edf2ff','#babbb6',1.15));this.sun=new THREE.DirectionalLight('#fff5e8',2.15);this.sun.position.set(-8,7,1);this.sun.castShadow=true;this.sun.shadow.mapSize.set(2048,2048);Object.assign(this.sun.shadow.camera,{left:-16,right:16,top:16,bottom:-16,near:.5,far:40});this.sun.shadow.bias=-.0003;this.sun.shadow.normalBias=.012;this.sun.shadow.radius=3;this.scene.add(this.sun);const daylightFill=new THREE.DirectionalLight('#eaf2ff',.8);daylightFill.position.set(-4,3,5);this.scene.add(daylightFill);this.scene.add(new THREE.AmbientLight('#edf0ef',.15));this.ground=new THREE.Mesh(new THREE.PlaneGeometry(150,150),material('#f2eee9'));this.ground.rotation.x=-Math.PI/2;this.ground.position.y=-.12;this.ground.receiveShadow=true;this.scene.add(this.ground);this.content=new THREE.Group();this.scene.add(this.content);this.ray=new THREE.Raycaster();this.pointer=new THREE.Vector2();this.cutaway=true;this.showDimensions=true;this.showLabels=true;this.mode='3d';this.drag=null;this.selected=null;this.path=[];
 this.composer=new EffectComposer(this.renderer);this.composer.setPixelRatio(1);this.renderPass=new RenderPass(this.scene,this.camera);this.composer.addPass(this.renderPass);this.ao=new SSAOPass(this.scene,this.camera,512,512,16);this.ao.kernelRadius=.14;this.ao.minDistance=.00004;this.ao.maxDistance=.0015;this.ao.ssaoMaterial.fragmentShader=this.ao.ssaoMaterial.fragmentShader.replace('1.0 - occlusion','1.0 - 0.65 * occlusion');this.composer.addPass(this.ao);this.composer.addPass(new OutputPass());this.animate();new ResizeObserver(()=>this.resize()).observe(container);this.initEvents();this.resize()}
 resize(){this.dirty=true;const w=this.el.clientWidth,h=this.el.clientHeight;if(!w||!h)return;this.renderer.setSize(w,h);this.camera.aspect=w/h;if(this.large)this.setReach();this.camera.updateProjectionMatrix();const size=this.orthoSize||7;this.ortho.left=-size*w/h;this.ortho.right=size*w/h;this.ortho.top=size;this.ortho.bottom=-size;this.ortho.updateProjectionMatrix();this.composer?.setSize(w,h);if(this.autoFit&&!this._replay&&!this.recording&&(w!==this.fitW||h!==this.fitH))this.fit()/* the view as fitted, at the scene's final size (the video column opens after the project) */}
 renderFrame(){if(this.mode==='3d'&&!this.recording){this.renderPass.camera=this.camera;this.ao.camera=this.camera;const u=this.ao.ssaoMaterial.uniforms;u.cameraProjectionMatrix.value.copy(this.camera.projectionMatrix);u.cameraInverseProjectionMatrix.value.copy(this.camera.projectionMatrixInverse);u.cameraNear.value=this.camera.near;u.cameraFar.value=this.camera.far;/* a large project's far grows (setReach); the pass read near/far once */this.composer.render()}else this.renderer.render(this.scene,this.activeCamera)}
 animate(){requestAnimationFrame(()=>this.animate());const moved=!this.recording&&this.controls.update();if(!this.recording&&(moved||this.dirty)){if(this.rotHandle)this.fitRotateHandle();this.renderFrame();this.dirty=false}}
 setProject(project,catalog,{fit=false}={}){this.project=project;this.catalog=catalog;this.rebuild();if(fit)this.fit()}
 clearGroup(g){g.traverse(x=>{if(x.geometry)x.geometry.dispose()});g.clear()}
 rebuild(){if(this._replay)this.replayEnd();this.cb.onRebuild?.();this._assetGeneration=(this._assetGeneration||0)+1;this.dirty=true;this.renderer.shadowMap.needsUpdate=true;this.clearGroup(this.content);this.architecture=new THREE.Group();this.furniture=new THREE.Group();this.labels=new THREE.Group();this.dimensionGroup=new THREE.Group();this.boxGroup=new THREE.Group();this.cloud=new THREE.Group();this.research=new THREE.Group();this.cameras=new THREE.Group();this.content.add(this.architecture,this.furniture,this.labels,this.dimensionGroup,this.boxGroup,this.cloud,this.research,this.cameras);const p=this.project;this.pendingAssets=new Set();this.assetErrors=new Map();this.placeSun(true);if(!p)return;{const ids=new Set((p.assets||[]).map(a=>a.id));for(const id of GLB.cache.keys())if(!ids.has(id))GLB.cache.delete(id)}this.buildArchitecture(p);
 const assetById=new Map((p.assets||[]).map(a=>[a.id,a])),parsed=o=>{const a=o.assetId&&assetById.get(o.assetId),e=a&&GLB.cache.get(a.id);return !!(e&&e.ready&&e.src===(a.data||a.url))};
 for(const o of p.objects){const g=parsed(o)?furnitureFrame(o,this.catalog):makeFurniture(o,this.catalog);if(this.levelsOn()){g.position.y+=this.levelOff(o.level);g.userData.level=o.level}if(isCeilingItem(o))g.userData.ceiling=true;this.furniture.add(g);if(o.assetId){const set=this.pendingAssets,promise=this.loadAsset(o,g);set.add(promise);promise.finally(()=>set.delete(promise));}const helper=new THREE.BoxHelper(g,'#2fbead');helper.userData.objectId=o.id;this.boxGroup.add(helper)}
 if(p.pointCloud?.length){const parts=this.levelsOn()?this.cloudByLevel(p.pointCloud):[[undefined,p.pointCloud]];for(const [lvl,pts] of parts){if(!pts.length)continue;const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.Float32BufferAttribute(pts.flat(),3));const points=new THREE.Points(geo,new THREE.PointsMaterial({color:'#2fbead',size:.035,transparent:true,opacity:.6}));if(lvl!==undefined)points.userData.level=lvl;this.cloud.add(points)}}for(const p of this.project.settings?.walkPath||this.defaultPath()){const camera=new THREE.PerspectiveCamera(45,1,.15,.65);camera.position.fromArray(p.position);camera.lookAt(new THREE.Vector3(...p.target));camera.updateMatrixWorld();this.cameras.add(new THREE.CameraHelper(camera))}this.research.add(buildResearchLayers(this.project));this.applyLayers();if(this.levelsOn())this.applyLevel();this.highlight(this.selected)}
 buildArchitecture(p){const LV=this.levelsOn(),tagged=(lvl,f)=>{if(!LV)return f();const n=[this.architecture,this.labels,this.dimensionGroup].map(g=>g.children.length);f();const off=this.levelOff(lvl);[this.architecture,this.labels,this.dimensionGroup].forEach((g,k)=>{for(const c of g.children.slice(n[k])){c.position.y+=off;c.userData.level=lvl}})};for(const r of p.rooms)tagged(r.level,()=>{const shape=new THREE.Shape();r.polygon.forEach(([x,z],i)=>i?shape.lineTo(x,-z):shape.moveTo(x,-z));shape.closePath();const floor=new THREE.Mesh(new THREE.ShapeGeometry(shape),this.floorMaterial(r));const patch=isPatch(r);floor.rotation.x=-Math.PI/2;floor.position.y=patch?.004:.007;floor.receiveShadow=true;this.architecture.add(floor);if(!this.cutaway&&this.mode!=='2d'){const ceiling=new THREE.Mesh(new THREE.ShapeGeometry(shape),new THREE.MeshStandardMaterial({color:'#fafafa',roughness:1,side:THREE.BackSide}));ceiling.rotation.x=-Math.PI/2;ceiling.position.y=(LV&&this.levelOf(r.level)?.height||p.ceilingHeight)+(patch?.004:0);ceiling.receiveShadow=true;ceiling.castShadow=true;this.architecture.add(ceiling)}const cx=r.polygon.reduce((s,v)=>s+v[0],0)/r.polygon.length,cz=r.polygon.reduce((s,v)=>s+v[1],0)/r.polygon.length;if(!patch){const label=this.textSprite(r.name,'#161c27',.45);label.position.set(cx,.06,cz);label.rotation.x=-Math.PI/2;this.labels.add(label)}});for(const wall of p.walls)tagged(wall.level,()=>this.makeWall(wall));for(const opening of p.openings||[])tagged(opening.level,()=>this.makeOpening(opening));if(p.provenance?.mode==='demo'||p.provenance?.method==='authored-demo')this.decorateDemo();}
 // Walls only (2D editing drags): furniture and its GLB models stay as they are.
 rebuildArchitecture(){if(!this.project)return;this.cb.onRebuild?.();this.dirty=true;this.renderer.shadowMap.needsUpdate=true;for(const g of [this.architecture,this.labels,this.dimensionGroup])this.clearGroup(g);this.buildArchitecture(this.project);this.applyLayers();if(this.levelsOn())this.applyLevel();/* the shown level after any rebuild of the architecture */this.highlight(this.selected)}
 floorMaterial(r){const bath=/ванн|bath|сануз/i.test(r.name);const canvas=document.createElement('canvas');canvas.width=canvas.height=512;const ctx=canvas.getContext('2d');ctx.fillStyle=bath?'#dddcd0':'#d7bc91';ctx.fillRect(0,0,512,512);let seed=14;const rand=()=>((seed=(seed*16807)%2147483647)-1)/2147483646;if(bath){for(let x=0;x<512;x+=128)for(let y=0;y<512;y+=128){ctx.fillStyle=`rgba(155,157,142,${.02+rand()*.08})`;ctx.fillRect(x+2,y+2,124,124)}ctx.strokeStyle='#c9cabc';ctx.lineWidth=2;for(let v=0;v<512;v+=128){ctx.beginPath();ctx.moveTo(v,0);ctx.lineTo(v,512);ctx.moveTo(0,v);ctx.lineTo(512,v);ctx.stroke()}}else{for(let y=0;y<512;y+=64){ctx.fillStyle=`rgba(133,91,43,${rand()*.13})`;ctx.fillRect(0,y,512,63);ctx.strokeStyle='#bfa680';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(512,y);ctx.moveTo(y%128?125:370,y);ctx.lineTo(y%128?125:370,y+64);ctx.stroke();for(let i=0;i<38;i++){ctx.strokeStyle=`rgba(147,105,54,${rand()*.12})`;ctx.beginPath();let yy=y+rand()*64;ctx.moveTo(0,yy);ctx.bezierCurveTo(150,yy+3,300,yy-2,512,yy+1);ctx.stroke()}}}const tex=new THREE.CanvasTexture(canvas);tex.wrapS=tex.wrapT=THREE.RepeatWrapping;tex.repeat.set(.7,.7);tex.colorSpace=THREE.SRGBColorSpace;tex.anisotropy=8;return new THREE.MeshStandardMaterial({map:tex,roughness:.75})}
 makeWall(wall){const dx=wall.b[0]-wall.a[0],dz=wall.b[1]-wall.a[1],len=Math.hypot(dx,dz),angle=-Math.atan2(dz,dx),h=this.mode==='2d'?.12:(this.cutaway?Math.min(wall.height,1.18):wall.height);const openings=(this.project.openings||[]).filter(o=>o.wallId===wall.id).map(o=>({...o,start:((o.a[0]-wall.a[0])*dx+(o.a[1]-wall.a[1])*dz)/len,end:((o.b[0]-wall.a[0])*dx+(o.b[1]-wall.a[1])*dz)/len})).map(o=>({...o,start:Math.min(o.start,o.end),end:Math.max(o.start,o.end)})).sort((a,b)=>a.start-b.start);const add=(from,to,bottom,top)=>{if(to-from<.001||top-bottom<.001)return;const mesh=new THREE.Mesh(new THREE.BoxGeometry(to-from,top-bottom,wall.thickness||.14),this.mode==='2d'?new THREE.MeshBasicMaterial({color:'#161c27',toneMapped:false}):material('#f6f2e6'));mesh.position.set(wall.a[0]+dx/len*(from+to)/2,(bottom+top)/2,wall.a[1]+dz/len*(from+to)/2);mesh.rotation.y=angle;mesh.castShadow=true;mesh.receiveShadow=true;mesh.userData.wallId=wall.id;this.architecture.add(mesh);if(bottom===0&&this.mode!=='2d'){const skirt=new THREE.Mesh(new THREE.BoxGeometry(to-from,.085,(wall.thickness||.14)+.025),material('#e9e5da'));skirt.position.copy(mesh.position);skirt.position.y=.045;skirt.rotation.y=angle;skirt.receiveShadow=true;this.architecture.add(skirt)}if(top===h){const cap=new THREE.Mesh(new THREE.BoxGeometry(to-from+.005,.018,(wall.thickness||.14)+.006),this.mode==='2d'?new THREE.MeshBasicMaterial({color:'#161c27',toneMapped:false}):material('#fdfaf0'));cap.position.copy(mesh.position);cap.position.y=h+.009;cap.rotation.y=angle;cap.userData.wallId=wall.id;this.architecture.add(cap)}};let cursor=0;for(const o of openings){add(cursor,o.start,0,h);if(this.mode!=='2d')add(o.start,o.end,0,Math.min(o.sillHeight,h));add(o.start,o.end,o.sillHeight+o.height,h);cursor=o.end}add(cursor,len,0,h);if(len>1.35){const t=this.textSprite(len.toFixed(2)+' м','#161c27',.28);t.position.set((wall.a[0]+wall.b[0])/2,.045,(wall.a[1]+wall.b[1])/2+.22);t.rotation.x=-Math.PI/2;this.dimensionGroup.add(t)}}
 makeOpening(o){const dx=o.b[0]-o.a[0],dz=o.b[1]-o.a[1],len=Math.hypot(dx,dz),g=new THREE.Group();g.position.set((o.a[0]+o.b[0])/2,0,(o.a[1]+o.b[1])/2);g.rotation.y=-Math.atan2(dz,dx);const beam=(w,h,d,x,y,mat)=>{const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,0);m.castShadow=true;m.receiveShadow=true;g.add(m)};const height=this.mode==='2d'?.12:(this.cutaway?1.18:this.project.ceilingHeight);if(o.kind==='window'){const sill=this.mode==='2d'?.02:o.sillHeight,top=Math.min(sill+o.height,height);if(top>sill){const frame=material('#e4e3d5');beam(len,.055,.24,0,sill,frame);for(const x of [-len/2,len/2,0])beam(.045,top-sill,.12,x,(sill+top)/2,frame);if(top>=sill+o.height)beam(len,.055,.12,0,top,frame);const glass=new THREE.Mesh(new THREE.BoxGeometry(len-.06,top-sill-.06,.012),new THREE.MeshPhysicalMaterial({color:'#b6d7d5',transparent:true,opacity:.22,roughness:.08,metalness:.05,side:THREE.DoubleSide}));glass.position.y=(sill+top)/2;g.add(glass);if(this.mode!=='2d'){const center=this.center||new THREE.Vector3(5,0,3.25),normal=new THREE.Vector3(-dz/len,0,dx/len),inside=Math.sign(normal.dot(center.clone().sub(g.position)))||1;const maxY=height-.12;
 if(maxY>.5){const cloth=fabric('#ddd9cd').clone();cloth.side=THREE.DoubleSide;for(const side of [-1,1]){const geo=new THREE.PlaneGeometry(.48,maxY-.06,64,24),pos=geo.attributes.position;for(let j=0;j<pos.count;j++){const xx=pos.getX(j);pos.setZ(j,inside*(.17+.04*Math.sin((xx+.24)*Math.PI*20+Math.sin(pos.getY(j)*2)*.35)))}geo.computeVertexNormals();const curtain=new THREE.Mesh(geo,cloth);curtain.position.set(side*(len/2+.02),(maxY+.06)/2,0);curtain.castShadow=true;curtain.receiveShadow=true;g.add(curtain)}const rail=new THREE.Mesh(new THREE.CylinderGeometry(.012,.012,len+.58,12),material('#49463e',.45,.5));rail.rotation.z=Math.PI/2;rail.position.set(0,maxY+.04,inside*.17);g.add(rail)}
 if(top-sill>1){beam(len,.028,.085,0,sill+(top-sill)*.57,frame);}
 }}}else{const hs=o.hinge==='right'?-1:1,fs=o.flip?-1:1;if(height>o.height)beam(len,height-o.height,.16,0,(height+o.height)/2,material('#f6f2e6'));if(this.mode!=='2d'&&len>.2){const wall=(this.project.walls||[]).find(w=>w.id===o.wallId),depth=(wall?.thickness||.12)+.03,top=Math.min(o.height,height),casing=material('#ece6d8');for(const x of [-len/2+.03,len/2-.03])beam(.06,top,depth,x,top/2,casing);if(top>=o.height)beam(len,.06,depth,0,top-.03,casing);if(o.leaf!==false){const leafW=len-.12,leafH=Math.max(.1,top-(top>=o.height?.07:.01)),hinge=new THREE.Group();hinge.position.set(hs*(-len/2+.06),0,0);hinge.rotation.y=-.5*hs*fs;const leaf=new THREE.Mesh(new THREE.BoxGeometry(leafW,leafH,.04),material('#b8946a',.6));leaf.position.set(hs*leafW/2,leafH/2+.01,0);leaf.castShadow=true;leaf.receiveShadow=true;leaf.userData.doorLeaf=o.id;hinge.add(leaf);g.add(hinge)}g.userData.doorCasing=o.id;for(const c of g.children)if(c.material===casing)c.userData.doorCasingPart=o.id}if(this.mode==='2d'&&o.leaf!==false){const leaf=new THREE.Mesh(new THREE.BoxGeometry(len,.025,.035),material('#bfa98a'));leaf.position.set(hs*-len/2,.025,fs*len/2);leaf.rotation.y=Math.PI/2;g.add(leaf);const curve=new THREE.EllipseCurve(-len/2,0,len,len,0,Math.PI/2,false,0);const pts=curve.getPoints(30).map(v=>new THREE.Vector3(hs*v.x,.03,fs*v.y));g.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),new THREE.LineBasicMaterial({color:'#909393'})))}}g.userData.openingId=o.id;if(this.mode==='2d'){const strip=new THREE.Mesh(new THREE.BoxGeometry(len,.02,((this.project.walls||[]).find(w=>w.id===o.wallId)?.thickness||.12)+.06),new THREE.MeshBasicMaterial({visible:false}));strip.position.y=.14;g.add(strip)}this.architecture.add(g)}
 interiorView(){this.setMode('3d');this.autoFit=false;this.cutaway=false;this.showLabels=false;this.rebuild();const room=this.project.rooms.find(r=>/гост|living/i.test(r.name))||this.project.rooms[0];const xs=room.polygon.map(p=>p[0]),zs=room.polygon.map(p=>p[1]);const a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...zs),d=Math.max(...zs);this.camera.fov=58;this.camera.updateProjectionMatrix();this.camera.position.set(b-.9,1.55,c+(d-c)*.45);this.controls.target.set(a+(b-a)*.25,1.05,c+(d-c)*.71);this.controls.update();this.dirty=true}
 decorateDemo(){
 if(this.mode==='2d')return;
 const living=this.project.rooms.find(r=>/гост|living/i.test(r.name));if(!living)return;const minX=Math.min(...living.polygon.map(p=>p[0])),maxX=Math.max(...living.polygon.map(p=>p[0])),maxZ=Math.max(...living.polygon.map(p=>p[1]));
 const mesh=(geo,mat,x,y,z)=>{const m=new THREE.Mesh(geo,mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;this.architecture.add(m);return m};
 // Original abstract color studies, generated in code, printed within physical frames.
 if(!this.cutaway){for(let i=0;i<2;i++){const cv=document.createElement('canvas');cv.width=384;cv.height=512;const c=cv.getContext('2d');c.fillStyle='#e7e0d2';c.fillRect(0,0,384,512);c.fillStyle=i?'#46594f':'#a26b4b';c.beginPath();c.ellipse(170,230,123,174,i?-.5:.3,0,Math.PI*2);c.fill();c.fillStyle='#b9ac8e';c.fillRect(i?170:25,290,170,170);c.strokeStyle='#2f3a35';c.lineWidth=8;c.beginPath();c.moveTo(45,100);c.bezierCurveTo(300,20,60,460,340,405);c.stroke();const tx=new THREE.CanvasTexture(cv);tx.colorSpace=THREE.SRGBColorSpace;const x=minX+(maxX-minX)*(.37+i*.18);mesh(new THREE.BoxGeometry(.87,1.13,.045),material('#403c32'),x,1.85,maxZ-.105);mesh(new THREE.BoxGeometry(.82,1.08,.012),material('#eee8db'),x,1.85,maxZ-.134);const art=mesh(new THREE.PlaneGeometry(.71,.97),new THREE.MeshStandardMaterial({map:tx,roughness:1,side:THREE.DoubleSide}),x,1.85,maxZ-.145);art.rotation.y=Math.PI;}
 }
 // Slim floor lamp remains on the floor in every view; no floating decorative group.
 mesh(new THREE.CylinderGeometry(.18,.19,.025,32),material('#44483f',.55,.4),1.25,.025,5.83);const pole=mesh(new THREE.CylinderGeometry(.012,.012,1.55,12),material('#76684d',.4,.6),1.25,.8,5.83);
 if(this.cutaway){pole.scale.y=.65;pole.position.y=.51}else{const shade=mesh(new THREE.CylinderGeometry(.13,.28,.32,40,1,true),new THREE.MeshStandardMaterial({color:'#ece3cd',side:THREE.DoubleSide,roughness:.93}),1.25,1.6,5.83);const bulb=mesh(new THREE.SphereGeometry(.055,12,8),new THREE.MeshStandardMaterial({color:'#ffe7aa',emissive:'#ffd996',emissiveIntensity:.8}),1.25,1.53,5.83);}
 }
 textSprite(text,color,height){const canvas=document.createElement('canvas');canvas.width=768;canvas.height=96;const c=canvas.getContext('2d');c.font='500 40px Inter,"Segoe UI",Arial,sans-serif';c.textAlign='center';c.textBaseline='middle';const width=c.measureText(text).width;c.fillStyle='#fcfcf8';c.fillRect(384-width/2-16,17,width+32,62);c.fillStyle=color;c.fillText(text,384,48);const tex=new THREE.CanvasTexture(canvas);const m=new THREE.Mesh(new THREE.PlaneGeometry(height*8,height),new THREE.MeshBasicMaterial({map:tex,transparent:true,toneMapped:false,depthWrite:false,depthTest:false,side:THREE.DoubleSide}));m.renderOrder=5;return m}
 async loadAsset(o,group){
 const a=this.project.assets?.find(a=>a.id===o.assetId);
 group.userData.assetState='loading';group.traverse(m=>{if(m.isMesh){m.material=m.material.clone();m.material.transparent=true;m.material.opacity=.24}});
 try{if(!a?.data&&!a?.url)throw new Error('Данные 3D-ресурса отсутствуют');if(!(/gltf|glb/.test(a.mime)||/\.glb$/i.test(a.name)))throw new Error('Ресурс не является поддерживаемой 3D-моделью GLB/glTF');const gltf={scene:(await parsedAsset(a)).clone(true)};if(group.parent!==this.furniture)return;const b=new THREE.Box3().setFromObject(gltf.scene),size=b.getSize(new THREE.Vector3()),center=b.getCenter(new THREE.Vector3());const dims=[size.x,size.y,size.z];if(dims.some(v=>!Number.isFinite(v))||dims.every(v=>v<1e-7))throw new Error('Пустая геометрия 3D-ресурса');const scale=dims.map((v,i)=>v>1e-7?o.size[i]/v:1);if(scale.some(v=>!Number.isFinite(v)||v<=0))throw new Error('Недопустимый масштаб 3D-ресурса');gltf.scene.position.sub(center);const wrapper=new THREE.Group();wrapper.add(gltf.scene);wrapper.scale.fromArray(scale);wrapper.position.y=size.y*scale[1]/2;group.clear();group.add(wrapper);group.userData.assetState='ready';this.dirty=true;this.renderer.shadowMap.needsUpdate=true;this.boxGroup.children.find(h=>h.userData.objectId===o.id)?.setFromObject(group);if(this.selected?.id===o.id)this.highlight(this.selected);
 }catch(e){if(group.parent!==this.furniture)return;group.userData.assetState='error';const message=`Не удалось загрузить 3D-модель «${o.name}»: ${e.message}. Полупрозрачная форма — только временный габарит.`;this.assetErrors.set(o.id,message);this.cb.onAssetError?.(message);this.el.dispatchEvent(new CustomEvent('asseterror',{detail:{objectId:o.id,message},bubbles:true}));this.dirty=true;}
 }
 async awaitAssets(){for(;;){const generation=this._assetGeneration,pending=this.pendingAssets;await Promise.all([...pending]);if(generation!==this._assetGeneration||pending.size)continue;if(this.assetErrors.size)throw new Error([...this.assetErrors.values()].join(' '));return;}}
 async screenshotAsync(options){await this.awaitAssets();return this.screenshot(options)}

 // Layer visibility changes must invalidate the manually cached shadow map too.
 applyLayers(){this.dirty=true;this.renderer.shadowMap.needsUpdate=true;const l=this.project.layers||{};this.architecture.visible=l.architecture!==false;this.furniture.visible=l.furniture!==false;this.cloud.visible=l.pointCloud===true;this.boxGroup.visible=l.boxes===true;this.research.visible=l.research===true;this.cameras.visible=l.cameras===true;this.research.traverse(g=>{if(g.userData.researchLayerId){const layer=this.project.researchLayers?.find(l=>l.id===g.userData.researchLayerId);if(layer)g.visible=layer.visible!==false}});this.labels.visible=this.showLabels;this.dimensionGroup.visible=this.showDimensions&&this.mode==='2d';if(this.selectionBox)this.selectionBox.visible=!!this.selected;this.applyCeiling()}
 fit(){if(!this.project)return;const pts=this.project.walls.flatMap(w=>[w.a,w.b]);const minX=Math.min(...pts.map(p=>p[0])),maxX=Math.max(...pts.map(p=>p[0])),minZ=Math.min(...pts.map(p=>p[1])),maxZ=Math.max(...pts.map(p=>p[1]));this.center=new THREE.Vector3((minX+maxX)/2,0,(minZ+maxZ)/2);const extent=Math.max(maxX-minX,maxZ-minZ);const aspect=this.el.clientWidth/this.el.clientHeight;const distance=extent*1.7/Math.min(aspect,1.25);this.camera.position.copy(this.center).add(new THREE.Vector3(distance*.65,distance*.85,distance*.85));this.orthoSize=Math.max((maxZ-minZ)/2+1.1,(maxX-minX)/2/aspect+1.1);this.ortho.position.copy(this.center).add(new THREE.Vector3(0,25,.001));this.controls.target.copy(this.center);this.autoFit=true;this.fitW=this.el.clientWidth;this.fitH=this.el.clientHeight;/* a project larger than the apartment: the whole shown volume in view, the orbit's reach to match */this.fitLarge();this.controls.update();this.resize();if(this.sunFollow)this.placeSun()}
 // The world box of the walls (one level, or all): from each level's floor to the top of its walls, the thickness included; null without walls.
 wallVolume(level=null){const p=this.project,b=new THREE.Box3();for(const w of p?.walls||[]){if(level!==null&&this.levelsOn()&&w.level!==level)continue;const y=this.levelOff(w.level),h=w.height??p.ceilingHeight??2.7,t=(w.thickness||0)/2;for(const q of [w.a,w.b]){b.expandByPoint(new THREE.Vector3(q[0]-t,y,q[1]-t));b.expandByPoint(new THREE.Vector3(q[0]+t,y+h,q[1]+t))}}return b.isEmpty()?null:b}
 // The distance from the target along dir at which every corner of box projects within ±fill of the 3D view (NDC).
 fitDistance(box,target,dir,fill=.9){const w=this.el.clientWidth,h=this.el.clientHeight,c=new THREE.PerspectiveCamera();c.position.copy(target).add(dir);c.lookAt(target);const inv=c.quaternion.clone().invert(),tanY=Math.tan(THREE.MathUtils.degToRad(this.camera.fov)/2),tanX=tanY*w/h;let d=0;for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z]){const q=new THREE.Vector3(x,y,z).sub(target).applyQuaternion(inv);d=Math.max(d,q.z+Math.abs(q.x)/(fill*tanX),q.z+Math.abs(q.y)/(fill*tanY),q.z+this.camera.near*2)}return d}
 // How far the orbit may pull back: the apartment's 55 m and far 180 while 55 m is enough both to see the project whole and to keep it within ~70 % of the
 // window's smaller side at the farthest; a larger project (the whole building) gets the distance at which its bounding sphere spans 70 % of that side.
 reach(){const b=this.wallVolume(),w=this.el.clientWidth,h=this.el.clientHeight;if(!b||!w||!h)return {reach:55,radius:0};const R=b.getSize(new THREE.Vector3()).length()/2,k=.7*Math.min(w,h)/h*Math.tan(THREE.MathUtils.degToRad(this.camera.fov)/2);return {reach:R*Math.sqrt(1+1/(k*k)),radius:R}}
 setReach(){const {reach,radius}=this.reach(),big=this.large&&Math.max(reach,this.fitReach||0)>55;this.controls.maxDistance=big?Math.max(reach,this.fitReach):55;this.camera.far=big?Math.ceil((this.controls.maxDistance+2*radius)*1.1):180}
 fitLarge(){const w=this.el.clientWidth,h=this.el.clientHeight,b=this.wallVolume(this.levelsOn()?this.shownLevel??null:null),all=this.wallVolume();this.large=false;this.fitReach=0;if(!b||!all||!w||!h){this.setReach();return}
  const target=this.center.clone()/* the plan's ortho camera stands over the same centre */,dir=new THREE.Vector3(.65,.85,.85).normalize(),d=this.fitDistance(b,target,dir);
  this.large=d>55||this.reach().reach>55;if(!this.large){this.setReach();return}  // the apartment: its old pose and limits, to the number
  this.fitReach=Math.max(d,this.fitDistance(all,target,dir));this.camera.position.copy(target).addScaledVector(dir,d);this.setReach();this.camera.updateProjectionMatrix()}
 // The sun's shadow frame (±16 m, 2048 texels) stands on the origin while the whole project lies inside it (the apartment, as before); a larger one's frame
 // follows the orbit target, its centre snapped to whole shadow texels in the light's plane so that the shadows do not shimmer as the view moves.
 placeSun(check=false){const s=this.sun,sc=s.shadow.camera,off=new THREE.Vector3(...(this.mode==='2d'?[3,25,3]:this.cutaway?[-3,14,5]:[-8,7,1]));
  if(check){s.position.copy(off);s.target.position.set(0,0,0);s.updateMatrixWorld();s.target.updateMatrixWorld();sc.updateProjectionMatrix();s.shadow.updateMatrices(s);const b=this.wallVolume();let inside=true;if(b)for(const x of [b.min.x,b.max.x])for(const y of [b.min.y,b.max.y])for(const z of [b.min.z,b.max.z]){const q=new THREE.Vector3(x,y,z).project(sc);if(Math.abs(q.x)>1||Math.abs(q.y)>1||Math.abs(q.z)>1)inside=false}this.sunFollow=!inside;this.sunAt=null;if(inside)return}
  if(!this.sunFollow)return;const m=new THREE.Matrix4().lookAt(off,new THREE.Vector3(),sc.up),u=new THREE.Vector3().setFromMatrixColumn(m,0),v=new THREE.Vector3().setFromMatrixColumn(m,1),texel=(sc.right-sc.left)/s.shadow.mapSize.x,t=this.controls.target,a=t.dot(u),b=t.dot(v);
  const c=t.clone().addScaledVector(u,Math.round(a/texel)*texel-a).addScaledVector(v,Math.round(b/texel)*texel-b);if(this.sunAt?.equals(c))return;this.sunAt=c;s.position.copy(c).add(off);s.target.position.copy(c);s.updateMatrixWorld();s.target.updateMatrixWorld();this.renderer.shadowMap.needsUpdate=true;this.dirty=true}
 setMode(mode){this.mode=mode;this.sun.position.set(mode==='2d'?3:-8,mode==='2d'?25:7,mode==='2d'?3:1);this.activeCamera=mode==='2d'?this.ortho:this.camera;this.controls.object=this.activeCamera;this.updateNavigation();this.controls.maxPolarAngle=Math.PI*.48;this.fit();this.rebuild()}
 get isPanning(){return this.mode==='2d'}  // the plan: the left button pans; 3D: left rotates, right pans (OrbitControls)
 updateNavigation(){this.controls.enableRotate=this.mode!=='2d';this.controls.mouseButtons.LEFT=this.isPanning?THREE.MOUSE.PAN:THREE.MOUSE.ROTATE;this.renderer.domElement.classList.toggle('pan-mode',this.isPanning)}
 setCutaway(value){this.cutaway=value;this.rebuild()}
 zoom(factor){this.dirty=true;this.autoFit=false;if(this.mode==='2d'){this.ortho.zoom*=factor;this.ortho.updateProjectionMatrix()}else{this.camera.position.sub(this.controls.target).multiplyScalar(1/factor).add(this.controls.target)}}
 pick(event){const r=this.renderer.domElement.getBoundingClientRect();this.pointer.set((event.clientX-r.left)/r.width*2-1,-(event.clientY-r.top)/r.height*2+1);this.ray.setFromCamera(this.pointer,this.activeCamera);const hits=this.ray.intersectObjects([this.furniture,this.architecture],true).filter(hit=>{for(let q=hit.object;q;q=q.parent)if(!q.visible)return false;/* a hidden level is not picked */let o=hit.object;while(o){if(o.userData.objectId||o.userData.wallId||o.userData.openingId)return true;o=o.parent}return false});const ceil=h=>{for(let q=h.object;q;q=q.parent)if(q.userData.ceiling)return true;return false};return (this.mode==='2d'&&hits.find(h=>!ceil(h)))||hits[0]/* the plan: what is under a ceiling item wins */}
 selectionFromHit(hit){let o=hit?.object;while(o){if(o.userData.openingId)return {type:'opening',id:o.userData.openingId};if(o.userData.objectId)return {type:'object',id:o.userData.objectId};if(o.userData.wallId)return {type:'wall',id:o.userData.wallId};o=o.parent}return null}
 initEvents(){const canvas=this.renderer.domElement;canvas.addEventListener('pointerdown',e=>{if(e.button!==0||this.recording)return;if(this.tool==='floor'&&this.mode==='2d'&&!this.readOnly){this.floorDown(e);return}if(!this.readOnly&&this.rotateDown(e))return;/* the rotation handle of the selected object *//* the floor tool on the plan takes the press: no handle, no selection, no wall */if(!this.readOnly&&this.resizeDown(e))return;if(this.mode==='2d'&&!this.readOnly&&this.wallTool(e))return;const hit=this.pick(e),sel=this.selectionFromHit(hit);this.down={x:e.clientX,y:e.clientY,sel};if(sel?.type==='object'&&!this.readOnly){const o=this.project.objects.find(o=>o.id===sel.id);const plane=new THREE.Plane(new THREE.Vector3(0,1,0),-(o.position[1]+this.levelOff(o.level))),g0=new THREE.Vector3(),onPlane=this.ray.ray.intersectPlane(plane,g0);this.drag={o,start:o.position.slice(),plane,offset:onPlane?new THREE.Vector3(o.position[0]-g0.x,0,o.position[2]-g0.z):new THREE.Vector3(o.position[0]-hit.point.x,0,o.position[2]-hit.point.z),x:e.clientX,y:e.clientY,moved:false};this.controls.enabled=false;canvas.setPointerCapture(e.pointerId)}this.select(sel)});canvas.addEventListener('pointermove',e=>{if(this.tool==='floor'&&this.mode==='2d')this.floorMove(e);if(this.rotDrag)return this.rotateMove(e);if(this.resizeDrag)return this.resizeMove(e);if(this.wallDrag)return this.moveWallDrag(e);if(!this.drag)return;if(!this.drag.moved){if(Math.hypot(e.clientX-this.drag.x,e.clientY-this.drag.y)<4)return;this.drag.moved=true;this.cb.onBeforeChange?.()}this.aim(e);/* the state before: only once a drag really starts; the ray only, no pick of every mesh */const v=new THREE.Vector3();if(!this.ray.ray.intersectPlane(this.drag.plane,v))return;v.add(this.drag.offset);const o=this.drag.o;let x=v.x,z=v.z,y=o.mount==='floor'&&o.keepHeight===true?o.position[1]:0;/* keepHeight: moves on its own height */if(o.mount==='wall'){let best=null;for(const w of this.project.walls){if((w.level??null)!==(o.level??null))continue;const ax=w.a[0],az=w.a[1],dx=w.b[0]-ax,dz=w.b[1]-az;const t=Math.max(0,Math.min(1,((x-ax)*dx+(z-az)*dz)/(dx*dx+dz*dz)));const px=ax+t*dx,pz=az+t*dz,dist=Math.hypot(x-px,z-pz);if(!best||dist<best.dist)best={px,pz,dist,w,dx,dz}}if(best){const len=Math.hypot(best.dx,best.dz);x=best.px-best.dz/len*(o.size[2]/2+.12);z=best.pz+best.dx/len*(o.size[2]/2+.12);o.rotation=-Math.atan2(best.dz,best.dx);y=Math.max(.5,this.drag.start[1])}}else if(o.mount==='surface'){for(const support of this.project.objects){if(support.id===o.id||support.mount!=='floor'||(support.level??null)!==(o.level??null))continue;const dx=x-support.position[0],dz=z-support.position[2],r=(support.rotation||0),lx=dx*Math.cos(r)-dz*Math.sin(r),lz=dx*Math.sin(r)+dz*Math.cos(r);if(Math.abs(lx)+o.size[0]/2<=support.size[0]/2+.03&&Math.abs(lz)+o.size[2]/2<=support.size[2]/2+.03){y=Math.max(y,support.position[1]+support.size[1]);o.supportId=support.id}}if(y===0)return}const prior=o.position.slice(),s0=this.drag.start;o.position=[s0[0]+Math.round((x-s0[0])*20)/20,y,s0[2]+Math.round((z-s0[2])*20)/20];for(const child of this.project.objects.filter(c=>c.supportId===o.id)){child.position=child.position.map((v,i)=>v+o.position[i]-prior[i]);const childMesh=this.furniture.children.find(g=>g.userData.objectId===child.id);if(childMesh)childMesh.position.fromArray(child.position),childMesh.position.y+=this.levelOff(child.level)}const mesh=this.furniture.children.find(g=>g.userData.objectId===o.id);mesh.position.fromArray(o.position);mesh.position.y+=this.levelOff(o.level);mesh.rotation.y=o.rotation||0;this.renderer.shadowMap.needsUpdate=true;this.highlight({type:'object',id:o.id});this.cb.onDrag?.(o)});canvas.addEventListener('pointerup',e=>{if(this.floorPress){this.floorUp(e);return}if(this.rotDrag)return this.rotateUp(e);/* only a press the floor tool took; resize, wall and object drags end their own way */if(this.resizeDrag)return this.resizeUp(e);if(this.wallDrag)return this.endWallDrag(e);if(this.drag){const moved=this.drag.moved;this.drag=null;this.controls.enabled=true;if(moved){this.cb.onChange?.();this.syncFurniture();this.cb.onRebuild?.()}}})}  // a press without a move (< 4 px) only selects: no change, no history
 // Placing a new object dragged from the library (app.js): the point of the floor (or of the height y) under the pointer, and the
 // start of a drag of the object already in the project — the pointer moves then go through the usual drag (floor / wall / support).
 // The pointer's ray only (a drag needs no intersection with the furniture and the walls).
 aim(event){const r=this.renderer.domElement.getBoundingClientRect();this.pointer.set((event.clientX-r.left)/r.width*2-1,-(event.clientY-r.top)/r.height*2+1);this.ray.setFromCamera(this.pointer,this.activeCamera)}
 // After a drag of furniture: the meshes to the project's positions and turns (what normalizeEdits may have adjusted), their boxes,
 // the selection, the shadows — instead of a whole rebuild that parses every GLB again.
 // Risk: only position and turn follow; should normalizeEdits ever change an object's size, mount or colour in a drag, rebuild instead.
 syncFurniture(){const byId=new Map(this.project.objects.map(o=>[o.id,o]));for(const g of this.furniture.children){const o=byId.get(g.userData.objectId);if(!o)continue;g.position.fromArray(o.position);g.position.y+=this.levelOff(o.level);g.rotation.y=o.rotation||0;
   this.boxGroup.children.find(h=>h.userData.objectId===o.id)?.setFromObject(g)}
  this.highlight(this.selected);this.renderer.shadowMap.needsUpdate=true;this.dirty=true}
 // Turning a floor object round its vertical axis (Bulat 17.11 «крутить объекты вокруг OZ»): a round handle 0.25 m beyond its front
 // face with a thin line to it; dragged, the object turns by the pointer's angle round its centre on the floor — 15° steps with
 // «Привязка» on (cb.isSnapOn), free with Alt; the light drag path (onBeforeChange once, onDrag → normalizeEdits + syncFurniture,
 // onChange → one history entry). Wall-mounted objects have none: their wall sets their turn.
 rotateTarget(sel){const o=sel?.type==='object'&&!this.readOnly&&!this._replay&&this.project?.objects.find(o=>o.id===sel.id);return o&&o.mount!=='wall'?o:null}
  rotateY(o){return (o.mount==='floor'&&o.keepHeight===true?o.position[1]:0)+this.levelOff(o.level)}  // the plane of the turn: the floor, or the object's own height
 rotateSpot(o){const r=o.rotation||0,d=o.size[2]/2+.25;return [o.position[0]+Math.sin(r)*d,o.position[2]+Math.cos(r)*d]}
 drawRotateHandle(sel){
  if(this.rotHandle){this.scene.remove(this.rotHandle);this.clearGroup(this.rotHandle);this.rotHandle=null}const o=this.rotateTarget(sel);if(!o)return;
  const g=this.rotHandle=new THREE.Group(),[hx,hz]=this.rotateSpot(o),y=this.mode==='2d'?.3:this.rotateY(o)+.03,mat=new THREE.MeshBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false});
  const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(o.position[0],y,o.position[2]),new THREE.Vector3(hx,y,hz)]),new THREE.LineBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false}));
  const dot=new THREE.Mesh(new THREE.RingGeometry(.55,1,28),mat),fill=new THREE.Mesh(new THREE.CircleGeometry(.55,28),new THREE.MeshBasicMaterial({color:'#ffffff',depthTest:false,toneMapped:false}));
  for(const m of [dot,fill]){m.rotation.x=-Math.PI/2;m.position.set(hx,y+.001,hz)}dot.userData.rotateHandle=true;g.add(line,fill,dot);
  g.traverse(m=>{m.renderOrder=13;m.raycast=()=>{}});this.scene.add(g);this.fitRotateHandle();this.dirty=true}
 fitRotateHandle(){const s=this.metresPerPx()*9;for(const m of this.rotHandle.children)if(m.isMesh)m.scale.setScalar(s)}  // about 18 px wide on the screen
 rotateDown(e){
  const o=this.rotateTarget(this.selected);if(!o||!this.rotHandle)return false;const [sx,sy]=this.toScreen(this.rotateSpot(o),this.mode==='2d'?0:this.rotateY(o));if(Math.hypot(sx-e.clientX,sy-e.clientY)>12)return false;
  const at=this.floorAt(e,this.rotateY(o));if(!at)return false;
  this.rotDrag={o,start:o.rotation||0,a0:Math.atan2(at[1]-o.position[2],at[0]-o.position[0]),x:e.clientX,y:e.clientY,moved:false,kids:this.project.objects.filter(c=>c.supportId===o.id).map(c=>({c,p:c.position.slice(),r:c.rotation||0}))};
  this.controls.enabled=false;this.renderer.domElement.setPointerCapture(e.pointerId);return true}
 rotateMove(e){
  const R=this.rotDrag;if(!R.moved){if(Math.hypot(e.clientX-R.x,e.clientY-R.y)<4)return;R.moved=true;this.cb.onBeforeChange?.()}
  const o0=R.o,at=this.floorAt(e,this.rotateY(o0));if(!at)return;const o=R.o,a=Math.atan2(at[1]-o.position[2],at[0]-o.position[0]);
  let rot=R.start-(a-R.a0);const step=Math.PI/12;if(!e.altKey&&(this.cb.isSnapOn?.()??true))rot=Math.round(rot/step)*step;
  const wrap=v=>{v=Math.atan2(Math.sin(v),Math.cos(v));return Math.round((v<=-Math.PI+1e-9?Math.PI:v)*1e6)/1e6};  // one turn, (−180°, 180°] as in the projects' data
  rot=wrap(rot);const d=rot-(o.rotation||0);o.rotation=rot;
  for(const k of R.kids){const t=rot-R.start,dx=k.p[0]-o.position[0],dz=k.p[2]-o.position[2];k.c.position=[o.position[0]+dx*Math.cos(t)+dz*Math.sin(t),k.p[1],o.position[2]-dx*Math.sin(t)+dz*Math.cos(t)];k.c.rotation=wrap(k.r+t)}
  if(d)this.cb.onDrag?.(o);this.drawRotateHandle(this.selected);this.showAngle(o)}
 rotateUp(e){const R=this.rotDrag;this.rotDrag=null;this.controls.enabled=true;this.showAngle(null);if(R.moved){this.cb.onChange?.();this.syncFurniture()}}
 // the angle beside the handle while turning
 showAngle(o){if(!this.angleTag){this.angleTag=document.createElement('div');this.angleTag.className='rotate-angle';this.el.append(this.angleTag)}const t=this.angleTag;if(!o){t.hidden=true;return}
  const deg=((Math.round((o.rotation||0)*180/Math.PI)%360)+360)%360,[sx,sy]=this.toScreen(this.rotateSpot(o),this.mode==='2d'?0:this.rotateY(o)),r=this.el.getBoundingClientRect();t.hidden=false;t.textContent=`${deg}°`;t.style.left=(sx-r.left+14)+'px';t.style.top=(sy-r.top-28)+'px'}
 // The editing aids drawn over the scene, hidden in every picture of it (PNG export, the project's thumbnail): labels, dimensions,
 // boxes, research layers, walk cameras, the selection, resize / wall-corner / rotation handles, snapping guides, the wall preview,
 // the open floor outline, the video camera marker.
 editAids(){return [this.labels,this.dimensionGroup,this.boxGroup,this.research,this.cameras,this.selectionBox,this.resizeHandles,this.handles,this.snapGuides,this.preview,
  this.rotHandle,this.floorPreview,...(this.scene?.children||[]).filter(o=>o.userData?.cameraMarker)].filter(Boolean)}
 // Levels (17.11, ступень Э1): a project with levels:[{id,name,elevation,height}] and level on its walls, rooms, openings, objects; heights
 // inside a level are from its own floor, the camera track and the cloud are in the building's coordinates. A project without levels or
 // with one level is the old single-level project: levelOff is 0 and nothing below changes.
 // the cloud (building coordinates) cut by height into the levels: a point belongs to the highest level whose floor is below it (+5 cm)
 cloudByLevel(pts){const base=this.baseElevation(),L=[...this.project.levels].sort((a,b)=>a.elevation-b.elevation),out=L.map(l=>[l.id,[]]);for(const q of pts){let k=0;for(let i=0;i<L.length;i++)if(q[1]>=L[i].elevation-base-.05)k=i;out[k][1].push(q)}return out}
 // the «Потолочные предметы» layer of the current view: 3D on unless switched off, the plan off unless switched on (layers.ceilingItems3d / 2d)
 ceilingOn(){const l=this.project?.layers||{};return this.mode==='2d'?l.ceilingItems2d===true:l.ceilingItems3d!==false}
 applyCeiling(){if(!this.furniture)return;const on=this.ceilingOn(),show=this.shownLevel??null;for(const g of this.furniture.children)if(g.userData.ceiling)g.visible=on&&(show===null||g.userData.level===undefined||g.userData.level===show)}
 levelsOn(){return (this.project?.levels?.length||0)>1}
 levelOf(id){return this.project?.levels?.find(l=>l.id===id)}
 baseElevation(){const p=this.project;return p?.baseElevation??this.levelOf(p?.baseLevel)?.elevation??0}
 levelOff(id){if(!this.levelsOn())return 0;const l=this.levelOf(id);return l?l.elevation-this.baseElevation():0}
 // the level shown: null — all; a level id — only it (its architecture, furniture, labels and its points)
 setLevel(id){this.shownLevel=this.levelsOn()?id??null:null;this.applyLevel()}
 applyLevel(){const show=this.shownLevel??null;for(const g of [this.architecture,this.furniture,this.labels,this.dimensionGroup,this.boxGroup,this.cloud])for(const c of g?.children||[])if(c.userData.level!==undefined)c.visible=show===null||c.userData.level===show;this.applyCeiling();this.dirty=true;this.renderer.shadowMap.needsUpdate=true}
 floorAt(e,y=0){this.pick(e);const v=new THREE.Vector3();return this.ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-y),v)?[v.x,v.z]:null}
 placeDrag(o){this.drag={o,start:o.position.slice(),plane:new THREE.Plane(new THREE.Vector3(0,1,0),-(o.position[1]+this.levelOff(o.level))),offset:new THREE.Vector3(),x:0,y:0,moved:true};this.controls.enabled=false}
 cancelDrag(){this.drag=null;this.controls.enabled=true}
 select(sel){this.selected=sel;this.highlight(sel);this.cb.onSelect?.(sel)}
 // 2D plan editing of walls: a corner handle of the selected wall, the wall itself (moved along its normal), or a new wall drawn with the wall tool.
 floorPoint(e){this.pick(e);const v=new THREE.Vector3();return this.ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),0),v)?[v.x,v.z]:null}
 toScreen([x,z],y=0){const r=this.renderer.domElement.getBoundingClientRect(),v=new THREE.Vector3(x,y,z).project(this.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}
 wallTool(e){const at=this.floorPoint(e);if(!at)return false;const canvas=this.renderer.domElement,grab=state=>{this.wallDrag={...state,from:at,x:e.clientX,y:e.clientY,moved:false};this.controls.enabled=false;canvas.setPointerCapture(e.pointerId);return true};if(this.tool==='wall')return grab({draw:true,a:this.cb.snapPoint?.(at,null,{alt:e.altKey})||at});if(this.tool==='door'||this.tool==='window'){this.cb.onOpeningPlace?.(this.tool,at);return true}const w=this.selected?.type==='wall'&&this.project.walls.find(w=>w.id===this.selected.id);if(w)for(const key of ['a','b']){const [sx,sy]=this.toScreen(w[key]);if(Math.hypot(sx-e.clientX,sy-e.clientY)<=12){this.cb.onBeforeChange?.();return grab({id:w.id,key})}}const sel=this.selectionFromHit(this.pick(e));if(sel?.type==='opening'){this.select(sel);this.cb.onBeforeChange?.();return grab({opening:sel.id})}if(sel?.type!=='wall')return false;this.select(sel);this.cb.onBeforeChange?.();return grab({id:sel.id,key:null})}
 moveWallDrag(e){const d=this.wallDrag,to=this.floorPoint(e);if(!to||(!d.moved&&Math.hypot(e.clientX-d.x,e.clientY-d.y)<4))return;d.moved=true;if(d.draw)this.drawPreview(d.a,this.cb.snapPoint?.(to,d.a,{alt:e.altKey})||to);else if(d.opening)this.cb.onOpeningDrag?.({id:d.opening,from:d.from,to});else this.cb.onWallDrag?.({id:d.id,key:d.key,from:d.from,to,alt:e.altKey})}
 endWallDrag(e){const d=this.wallDrag;this.wallDrag=null;this.controls.enabled=true;this.drawPreview(null);if(!d.draw){this.setSnapGuides(null);return this.cb.onChange?.()}const to=this.floorPoint(e),b=d.moved&&to?this.cb.snapPoint?.(to,d.a,{alt:e.altKey})||to:null;this.setSnapGuides(null);if(b)this.cb.onWallDraw?.(d.a,b)}
 // Plan metres per screen pixel of the active camera (snapping thresholds are in pixels).
 metresPerPx(){const a=this.toScreen([0,0]),b=this.toScreen([1,0]),c=this.toScreen([0,1]),px=Math.max(Math.hypot(b[0]-a[0],b[1]-a[1]),Math.hypot(c[0]-a[0],c[1]-a[1]));return px>0?1/px:.01}
 // Dashed snapping guides [{from,to}] on the plan while a wall is dragged or drawn; null clears them.
 setSnapGuides(guides){if(!this.snapGuides){this.snapGuides=new THREE.Group();this.snapGuides.renderOrder=10;this.scene.add(this.snapGuides)}for(const c of this.snapGuides.children){c.geometry.dispose();c.material.dispose()}this.snapGuides.clear();for(const g of guides||[]){const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(g.from[0],.2,g.from[1]),new THREE.Vector3(g.to[0],.2,g.to[1])]),new THREE.LineDashedMaterial({color:'#e0521f',dashSize:.12,gapSize:.08,depthTest:false,toneMapped:false}));line.computeLineDistances();line.userData.snapGuide=true;this.snapGuides.add(line)}this.dirty=true}
 // «Дорисовать пол» on the plan: a click (a press without a move — a drag still pans the view) adds a corner, snapped as the wall tool
 // snaps (Alt off); a click on the first corner, a double click or Enter closes the zone (onFloorDraw), Backspace drops the last corner.
 floorDown(e){this.floorPress={x:e.clientX,y:e.clientY}}
 floorUp(e){const p=this.floorPress;this.floorPress=null;if(!p||Math.hypot(e.clientX-p.x,e.clientY-p.y)>=4)return;const at=this.floorPoint(e);if(!at)return;
  const pts=this.floorPts||=[],near=q=>{const [sx,sy]=this.toScreen(q);return Math.hypot(sx-e.clientX,sy-e.clientY)};
  if(pts.length>=3&&(near(pts[0])<=10||near(pts[pts.length-1])<=6))return this.floorFinish();
  pts.push(this.cb.snapPoint?.(at,pts[pts.length-1]||null,{alt:e.altKey})||at);this.setSnapGuides(null);this.floorDraw(null)}
 floorMove(e){if(!this.floorPts?.length)return;const at=this.floorPoint(e);if(at)this.floorDraw(this.cb.snapPoint?.(at,this.floorPts[this.floorPts.length-1],{alt:e.altKey})||at)}
 floorDraw(cursor){
  if(this.floorPreview){this.scene.remove(this.floorPreview);this.clearGroup(this.floorPreview);this.floorPreview=null}this.dirty=true;
  const pts=[...(this.floorPts||[]),...(cursor?[cursor]:[])];if(!pts.length)return;const g=this.floorPreview=new THREE.Group();
  const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(p=>new THREE.Vector3(p[0],.22,p[1]))),new THREE.LineBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false}));
  g.add(line);for(const p of this.floorPts||[]){const d=new THREE.Mesh(new THREE.CircleGeometry(.07,16),new THREE.MeshBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false}));d.rotation.x=-Math.PI/2;d.position.set(p[0],.23,p[1]);g.add(d)}
  if(pts.length>=3){const sh=new THREE.Shape();pts.forEach(([x,z],i)=>i?sh.lineTo(x,-z):sh.moveTo(x,-z));sh.closePath();const f=new THREE.Mesh(new THREE.ShapeGeometry(sh),new THREE.MeshBasicMaterial({color:'#2fbead',transparent:true,opacity:.25,depthTest:false,depthWrite:false,side:THREE.DoubleSide,toneMapped:false}));f.rotation.x=-Math.PI/2;f.position.y=.21;g.add(f)}
  g.traverse(m=>{m.renderOrder=11;m.raycast=()=>{}});this.scene.add(g)}
 floorFinish(){const pts=(this.floorPts||[]).slice();this.floorCancel();this.cb.onFloorDraw?.(pts)}
 floorUndo(){this.floorPts?.pop();this.floorDraw(null)}
 floorCancel(){this.floorPts=[];this.floorPress=null;this.floorDraw(null);if(this.snapGuides)this.setSnapGuides(null)}
 drawPreview(a,b){if(this.preview){this.scene.remove(this.preview);this.preview.geometry.dispose();this.preview=null}this.dirty=true;if(!a)return;this.preview=new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(a[0],.2,a[1]),new THREE.Vector3(b[0],.2,b[1])]),new THREE.LineBasicMaterial({color:'#005a60',depthTest:false}));this.preview.renderOrder=11;this.scene.add(this.preview)}
 setTool(tool){this.tool=tool;this.renderer.domElement.style.cursor=tool?'crosshair':'';if(tool!=='floor')this.floorCancel()}
 drawHandles(sel){if(this.handles){this.scene.remove(this.handles);this.clearGroup(this.handles);this.handles=null}const w=sel?.type==='wall'&&this.mode==='2d'&&!this.readOnly&&this.project?.walls.find(w=>w.id===sel.id);if(!w)return;this.handles=new THREE.Group();for(const p of [w.a,w.b]){const m=new THREE.Mesh(new THREE.CircleGeometry(.11,20),new THREE.MeshBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false}));m.rotation.x=-Math.PI/2;m.position.set(p[0],.25,p[1]);m.renderOrder=12;this.handles.add(m)}this.scene.add(this.handles)}
 // Resize handles of the selected furniture (web/resize.js): 8 on the footprint in the object's axes (2D and 3D, at the top of its frame)
 // and in 3D one more on the top for the height. Picked in screen space before the body (the body keeps moving the object).
 drawResizeHandles(sel){if(this.resizeHandles){this.scene.remove(this.resizeHandles);this.clearGroup(this.resizeHandles);this.resizeHandles=null}const o=sel?.type==='object'&&!this.readOnly&&this.project?.objects.find(o=>o.id===sel.id);if(!o)return;const flat=this.mode==='2d',mats=this.resizeMats||(this.resizeMats={side:new THREE.MeshBasicMaterial({color:'#005a60',depthTest:false,toneMapped:false,side:THREE.DoubleSide}),top:new THREE.MeshBasicMaterial({color:'#1394c1',depthTest:false,toneMapped:false})});this.resizeHandles=new THREE.Group();for(const h of handlePoints(o,{top:!flat})){const m=new THREE.Mesh(flat?new THREE.PlaneGeometry(.13,.13):h.top?new THREE.ConeGeometry(.06,.14,14):new THREE.BoxGeometry(.08,.08,.08),h.top?mats.top:mats.side);if(flat)m.rotation.set(-Math.PI/2,o.rotation||0,0,'YXZ');else if(!h.top)m.rotation.y=o.rotation||0;m.position.fromArray(h.p);if(h.top)m.position.y+=.07;m.renderOrder=13;m.userData.resizeHandle=h.key;this.resizeHandles.add(m)}this.resizeHandles.position.y=this.levelOff(o.level);this.scene.add(this.resizeHandles)}
 rayPlane(e,plane){const r=this.renderer.domElement.getBoundingClientRect();this.pointer.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);this.ray.setFromCamera(this.pointer,this.activeCamera);const v=new THREE.Vector3();return this.ray.ray.intersectPlane(plane,v)}
 // Grab radius of a handle: 11 px, but at most 0.35 of the body's thickness on screen, so a press inside a thin object away from its
 // handles moves it instead of resizing. 2D (top view): the shorter screen side of the footprint; 3D: the shorter side of the screen
 // frame of the whole box (the top face alone flattens to a line at the horizon). The height handle sits above the body: at least 8 px.
 resizeRadius(m){const o=this.project?.objects.find(o=>o.id===this.selected?.id);if(!o)return 11;const r=this.renderer.domElement.getBoundingClientRect(),
  S=(x,y,z)=>{const v=new THREE.Vector3(x,y,z).project(this.activeCamera);return [(v.x+1)/2*r.width,(1-v.y)/2*r.height]},side=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);let body;
  if(this.mode==='2d'){const y=o.position[1]+o.size[1],P=(lx,lz)=>{const [x,z]=toWorld(o,lx,lz);return S(x,y,z)};body=Math.min(side(P(-o.size[0]/2,0),P(o.size[0]/2,0)),side(P(0,-o.size[2]/2),P(0,o.size[2]/2)))}
  else{const pts=[];for(const sx of [-1,1])for(const sz of [-1,1]){const [x,z]=toWorld(o,sx*o.size[0]/2,sz*o.size[2]/2);for(const y of [o.position[1],o.position[1]+o.size[1]])pts.push(S(x,y,z))}
   const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);body=Math.min(Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys))}
  const radius=Math.min(11,.35*body);return m?.userData?.resizeHandle==='top'?Math.max(8,radius):radius}
 resizeHit(e){const g=this.resizeHandles;if(!g||!this.project)return null;const r=this.renderer.domElement.getBoundingClientRect(),radius=this.resizeRadius(),top=Math.max(8,radius);let best=null;for(const m of g.children){const v=m.getWorldPosition(new THREE.Vector3()).project(this.activeCamera);/* world: the handles of an upper level are lifted with their group */if(Math.abs(v.z)>1)continue;const d=Math.hypot(r.left+(v.x+1)/2*r.width-e.clientX,r.top+(1-v.y)/2*r.height-e.clientY);if(d<=(m.userData.resizeHandle==='top'?top:radius)&&(!best||d<best.d))best={d,m}}return best?.m}
 resizeDown(e){const m=this.resizeHit(e),o=m&&this.project.objects.find(o=>o.id===this.selected?.id);if(!o)return false;const key=m.userData.resizeHandle,h=key==='top'?TOP:HANDLES.find(h=>h.key===key),at=m.getWorldPosition(new THREE.Vector3());let plane;
  // footprint handles slide on the horizontal plane through the handle; the top one on the vertical plane through it facing the camera
  if(h.top){const n=this.activeCamera.getWorldDirection(new THREE.Vector3()).setY(0);if(n.lengthSq()<1e-6)return false;plane=new THREE.Plane().setFromNormalAndCoplanarPoint(n.normalize(),at)}else plane=new THREE.Plane(new THREE.Vector3(0,1,0),-at.y);
  const from=this.rayPlane(e,plane);if(!from)return false;this.cb.onBeforeChange?.();this.resizeDrag={id:o.id,h,plane,from,start:structuredClone(o)};this.controls.enabled=false;this.renderer.domElement.setPointerCapture(e.pointerId);return true}
 resizeMove(e){const d=this.resizeDrag,v=this.rayPlane(e,d.plane),o=this.project.objects.find(o=>o.id===d.id);if(!v||!o)return;const res=resizeObject(d.start,d.h,[v.x-d.from.x,v.y-d.from.y,v.z-d.from.z],{proportional:e.shiftKey});o.size=res.size;o.position=res.position;this.renderer.shadowMap.needsUpdate=true;if(this.cb.onDrag)this.cb.onDrag(o);else this.rebuild();this.cb.onSelect?.(this.selected)}
 resizeUp(){this.resizeDrag=null;this.controls.enabled=true;this.cb.onChange?.();this.rebuild()}
 highlight(sel){this.dirty=true;this.drawHandles(sel);this.drawResizeHandles(sel);this.drawRotateHandle(sel);if(this.selectionBox){this.scene.remove(this.selectionBox);this.selectionBox.geometry.dispose();this.selectionBox=null}if(!sel)return;const mesh=sel.type==='object'?this.furniture.children.find(g=>g.userData.objectId===sel.id):sel.type==='opening'?this.architecture.children.find(g=>g.userData.openingId===sel.id):this.architecture.children.find(g=>g.userData.wallId===sel.id);if(mesh){this.selectionBox=new THREE.BoxHelper(mesh,'#2fbead');this.selectionBox.material.depthTest=false;this.selectionBox.material.transparent=true;this.selectionBox.material.opacity=.8;this.selectionBox.renderOrder=10;this.scene.add(this.selectionBox)}}
 screenshot({width=1600,height=1000,fitOverview=true}={}){
 if(this.recording)throw new Error('Дождитесь окончания прогулки перед экспортом PNG.');
 if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||width>4096||height>4096)throw new Error('Размер PNG должен быть от 1 до 4096 пикселей.');
 const renderer=this.renderer,composer=this.composer,groups=this.editAids(),visibility=groups.map(g=>g.visible);
 const old={camera:this.camera,activeCamera:this.activeCamera,size:renderer.getSize(new THREE.Vector2()),pixelRatio:renderer.getPixelRatio(),viewport:renderer.getViewport(new THREE.Vector4()),scissor:renderer.getScissor(new THREE.Vector4()),scissorTest:renderer.getScissorTest(),target:renderer.getRenderTarget(),composerWidth:composer._width,composerHeight:composer._height,composerRatio:composer._pixelRatio,renderCamera:this.renderPass.camera,aoCamera:this.ao.camera,dirty:this.dirty};
 // A separate camera keeps the editor pose, orbit target and damping state untouched.
 const camera=this.activeCamera.clone(),aspect=width/height;
 if(camera.isPerspectiveCamera)camera.aspect=aspect;
 else{const halfHeight=(camera.top-camera.bottom)/2,center=(camera.left+camera.right)/2;camera.left=center-halfHeight*aspect;camera.right=center+halfHeight*aspect;}
 if(fitOverview&&(this.cutaway||this.mode==='2d')){
 const bounds=new THREE.Box3();for(const group of [this.architecture,this.furniture,this.cloud])if(group?.visible)bounds.union(new THREE.Box3().setFromObject(group));
 if(!bounds.isEmpty()){
 const center=bounds.getCenter(new THREE.Vector3()),inverse=camera.quaternion.clone().invert(),corners=[];
 for(const x of [bounds.min.x,bounds.max.x])for(const y of [bounds.min.y,bounds.max.y])for(const z of [bounds.min.z,bounds.max.z])corners.push(new THREE.Vector3(x,y,z).sub(center).applyQuaternion(inverse));
 if(camera.isPerspectiveCamera){const tanY=Math.tan(THREE.MathUtils.degToRad(camera.getEffectiveFOV())/2),tanX=tanY*aspect;const distance=Math.max(...corners.flatMap(p=>[p.z+Math.abs(p.x)*1.12/tanX,p.z+Math.abs(p.y)*1.12/tanY,p.z+camera.near*2]));camera.position.copy(center).add(new THREE.Vector3(0,0,distance).applyQuaternion(camera.quaternion));}
 else{const halfHeight=Math.max(...corners.flatMap(p=>[Math.abs(p.y),Math.abs(p.x)/aspect]))*1.12;camera.zoom=1;camera.left=-halfHeight*aspect;camera.right=halfHeight*aspect;camera.top=halfHeight;camera.bottom=-halfHeight;camera.position.copy(center).add(new THREE.Vector3(0,0,Math.max(25,camera.position.distanceTo(center))).applyQuaternion(camera.quaternion));}
 }
 }
 camera.updateProjectionMatrix();camera.updateMatrixWorld();
 try{
 groups.forEach(g=>g.visible=false);this.activeCamera=camera;if(camera.isPerspectiveCamera)this.camera=camera;
 renderer.setPixelRatio(1);renderer.setSize(width,height,false);renderer.setRenderTarget(null);renderer.setViewport(0,0,width,height);renderer.setScissorTest(false);composer.setPixelRatio(1);composer.setSize(width,height);renderer.shadowMap.needsUpdate=true;
 this.renderFrame();return renderer.domElement.toDataURL('image/png');
 }finally{
 this.camera=old.camera;this.activeCamera=old.activeCamera;groups.forEach((g,i)=>g.visible=visibility[i]);
 renderer.setPixelRatio(old.pixelRatio);renderer.setSize(old.size.x,old.size.y,false);composer.setPixelRatio(old.composerRatio);composer.setSize(old.composerWidth,old.composerHeight);renderer.setRenderTarget(old.target);renderer.setViewport(old.viewport);renderer.setScissor(old.scissor);renderer.setScissorTest(old.scissorTest);this.renderPass.camera=old.renderCamera;this.ao.camera=old.aoCamera;renderer.shadowMap.needsUpdate=true;
 // Redraw now: a static editor must not retain the helper-free export frame.
 this.renderFrame();this.dirty=old.dirty;
 }
 }
 capturePoint(){return {position:this.camera.position.toArray(),target:this.controls.target.toArray()}}
 interiorPath(){
 const r=this.project.rooms.find(r=>/гост|living/i.test(r.name))||this.project.rooms[0];if(!r)throw new Error('Сначала добавьте комнату для интерьерного маршрута.');const poly=r.polygon,xs=poly.map(v=>v[0]),zs=poly.map(v=>v[1]),minX=Math.min(...xs),maxX=Math.max(...xs),minZ=Math.min(...zs),maxZ=Math.max(...zs);
 const inside=(x,z)=>{let odd=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])odd=!odd;}return odd};
 const free=(x,z)=>{if(!inside(x,z))return false;for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],dx=b[0]-a[0],dz=b[1]-a[1],t=Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/(dx*dx+dz*dz)));if(Math.hypot(x-a[0]-t*dx,z-a[1]-t*dz)<.3)return false}if(!this.walkPointClear(new THREE.Vector3(x,Math.min(1.58,this.project.ceilingHeight-.4),z),.2))return false;for(const o of this.project.objects){const kind=o.kind||this.catalog.find(c=>c.id===o.catalogId)?.kind;if(kind==='rug'||o.mount==='wall')continue;const dx=x-o.position[0],dz=z-o.position[2],a=o.rotation||0,lx=dx*Math.cos(a)-dz*Math.sin(a),lz=dx*Math.sin(a)+dz*Math.cos(a);if(Math.abs(lx)<o.size[0]/2+.22&&Math.abs(lz)<o.size[2]/2+.22)return false}return true};
 const sofa=this.project.objects.find(o=>(o.kind==='sofa'||/^sofa/.test(o.catalogId))&&inside(o.position[0],o.position[2]));const target=sofa?[sofa.position[0],1.05,sofa.position[2]]:[(minX+maxX)/2,1.05,(minZ+maxZ)/2];const height=Math.min(1.58,this.project.ceilingHeight-.4);const route=(a,b)=>[a,b].map(p=>({position:[p[0],height,p[1]],target:[...target]}));const clear=(a,b)=>{const n=Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/.08);for(let i=0;i<=n;i++)if(!free(a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n))return false;try{this.validateWalkPath(route(a,b));return true}catch{return false}};
 const authored=[[4.65,2.8],[4.5,4.5]];if(this.project.provenance?.mode==='demo'&&clear(...authored))return route(...authored);
 const candidates=[];for(let ix=1;ix<10;ix++)for(let iz=1;iz<10;iz++){const p=[minX+(maxX-minX)*ix/10,minZ+(maxZ-minZ)*iz/10];if(free(...p))candidates.push(p)}const pairs=[];for(let i=0;i<candidates.length;i++)for(let j=i+1;j<candidates.length;j++){const length=Math.hypot(candidates[i][0]-candidates[j][0],candidates[i][1]-candidates[j][1]);if(length>.7)pairs.push({a:candidates[i],b:candidates[j],length})}pairs.sort((a,b)=>b.length-a.length);for(const p of pairs)if(clear(p.a,p.b))return route(p.a,p.b);throw new Error('Не найден свободный интерьерный маршрут. Освободите проход шириной около 60 см или задайте точки вручную.');
 }
 walkPointClear(p,margin=.15){
 for(const w of this.project.walls){if(p.y<0||p.y>w.height+.03)continue;const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],length=Math.hypot(dx,dz);if(length<.001)continue;const along=((p.x-w.a[0])*dx+(p.z-w.a[1])*dz)/length,across=((p.x-w.a[0])*dz-(p.z-w.a[1])*dx)/length;
 const doors=(this.project.openings||[]).filter(o=>o.kind==='door'&&o.wallId===w.id&&p.y>o.sillHeight+.05&&p.y<o.sillHeight+o.height-.1).map(o=>{const a=((o.a[0]-w.a[0])*dx+(o.a[1]-w.a[1])*dz)/length,b=((o.b[0]-w.a[0])*dx+(o.b[1]-w.a[1])*dz)/length;return [Math.max(0,Math.min(a,b)),Math.min(length,Math.max(a,b))]}).sort((a,b)=>a[0]-b[0]);let cursor=0;const solids=[];for(const d of doors){if(d[0]>cursor)solids.push([cursor,d[0]]);cursor=Math.max(cursor,d[1])}if(cursor<length)solids.push([cursor,length]);for(const [a,b] of solids){const nearest=Math.max(a,Math.min(b,along));if(Math.hypot(along-nearest,across)<(w.thickness||.14)/2+margin)return false;}
 }return true;
 }
 validateWalkPath(points){
 if(points.length<2)return;const path=new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(...p.position)));const samples=Math.max(40,Math.ceil(path.getLength()/.04));for(let i=0;i<=samples;i++)if(!this.walkPointClear(path.getPoint(i/samples)))throw new Error('Маршрут проходит слишком близко к стене. Добавьте промежуточные точки в центре дверного проёма или поднимите камеру над стенами.');
 }

 async walkthrough(points,{duration=10,record=false,onProgress=()=>{}}={}){
 if(points.length<2)throw new Error('Добавьте минимум две точки маршрута');this.validateWalkPath(points);
 const old=this.capturePoint(),oldMode=this.mode,oldPixelRatio=this.renderer.getPixelRatio(),oldFov=this.camera.fov;
 try{
 this.setMode('3d');await this.awaitAssets();this.camera.fov=oldFov;this.camera.updateProjectionMatrix();this.recording=true;this.controls.enabled=false;
 if(record){this.renderer.setPixelRatio(1);this.renderer.setSize(1280,720,false);this.camera.aspect=1280/720;this.camera.updateProjectionMatrix();}
 for(const group of [this.labels,this.dimensionGroup,this.boxGroup,this.research,this.cameras,this.selectionBox,this.rotHandle,this.floorPreview])if(group)group.visible=false;
 const positions=points.map(p=>new THREE.Vector3(...p.position)),targets=points.map(p=>new THREE.Vector3(...p.target));
 const path=new THREE.CatmullRomCurve3(positions),targetPath=new THREE.CatmullRomCurve3(targets);
 const frame=(t)=>{this.camera.position.copy(path.getPoint(t));this.camera.lookAt(targetPath.getPoint(t));this.renderer.render(this.scene,this.camera)};
 if(record){
 // Offline indexed frames have deterministic duration independent of GPU speed and background-tab scheduling.
 const fps=15,count=Math.max(2,Math.min(900,Math.round(Math.max(.1,duration)*fps))),frames=[];
 for(let i=0;i<count;i++){frame(i/(count-1));frames.push(this.renderer.domElement.toDataURL('image/jpeg',.85).split(',')[1]);onProgress((i+1)/count*.9);if(i%3===0)await new Promise(resolve=>setTimeout(resolve,0))}
 const response=await fetch('/api/export/video',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({frames,fps,width:1280,height:720})});
 if(!response.ok){let error;try{error=(await response.json()).error}catch{error='Не удалось закодировать видео'}throw new Error(error)}
 this.lastRecording={width:1280,height:720,frames:count,fps,duration:count/fps};onProgress(1);return await response.blob();
 }
 const start=performance.now();let t=0;while(t<1){t=Math.min((performance.now()-start)/(Math.max(.1,duration)*1000),1);frame(t);onProgress(t);await new Promise(resolve=>setTimeout(resolve,16))}return null;
 }finally{
 this.recording=false;this.controls.enabled=true;this.renderer.setPixelRatio(oldPixelRatio);this.camera.fov=oldFov;this.camera.position.fromArray(old.position);this.controls.target.fromArray(old.target);this.activeCamera=oldMode==='2d'?this.ortho:this.camera;this.mode=oldMode;this.controls.object=this.activeCamera;this.updateNavigation();this.resize();this.rebuild();this.controls.update();this.dirty=true;
 }
 }

 // Replay of the processing (web/replay.js) — the scene's whole replay interface. replayBegin saves what the replay changes and
 // hides the plan; replaySet shows one moment; replayEnd restores the saved state exactly and removes every replay object. Replay
 // objects (userData.replay) live in this.scene outside this.content: picking and rebuilds never see them; a rebuild ends the replay.
 // The points come sorted by their time of appearance: a moment is a drawRange, nothing is recomputed per frame.
 replayBegin({positions,track,place,colors,appear,revealSec=5}){
  if(this._replay)this.replayEnd();
  const p=this.project,walls=p.walls||[],wallIndex=new Map(walls.map((w,i)=>[w.id,i])),openingWall=new Map((p.openings||[]).map(o=>[o.id,wallIndex.get(o.wallId)]));
  const nearest=(x,z)=>{let best=Infinity,bi=0;walls.forEach((w,i)=>{const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],l2=dx*dx+dz*dz||1,u=Math.min(1,Math.max(0,((x-w.a[0])*dx+(z-w.a[1])*dz)/l2)),d=Math.hypot(w.a[0]+u*dx-x,w.a[1]+u*dz-z);if(d<best){best=d;bi=i}});return bi};
  const R=this._replay={camera:this.camera.position.clone(),target:this.controls.target.clone(),controls:this.controls.enabled,track,place,shadowAt:0,nWalls:walls.length,
    items:this.architecture.children.map(o=>{const flat=o.geometry?.type==='ShapeGeometry';return {o,visible:o.visible,scaleY:o.scale.y,y:o.position.y,kind:flat?(o.position.y<.1?'floor':'ceiling'):'wall',
      i:flat?0:(wallIndex.get(o.userData.wallId)??openingWall.get(o.userData.openingId)??nearest(o.position.x,o.position.z))}}),
    furniture:this.furniture.children.map(o=>({o,visible:o.visible,scale:o.scale.clone()}))};
  R.floors=R.items.filter(it=>it.kind==='floor');
  this.controls.enabled=false;
  const g=R.group=new THREE.Group();g.name='replay';
  const pos=new THREE.BufferAttribute(positions,3),n=positions.length/3,col=new Float32Array(n*3),c=new THREE.Color(colors.point);
  for(let i=0;i<n;i++){col[3*i]=c.r;col[3*i+1]=c.g;col[3*i+2]=c.b}  // per-point colour attribute: the colours of the video may come here later
  const cloudGeo=new THREE.BufferGeometry();cloudGeo.setAttribute('position',pos);cloudGeo.setAttribute('color',new THREE.BufferAttribute(col,3));
  // the age of a point is counted in the shader from its time of appearance (attribute), nothing per point on the CPU per frame
  R.appear=appear||new Float32Array(n);cloudGeo.setAttribute('appear',new THREE.BufferAttribute(R.appear,1));
  R.u={uNow:{value:-1},uFlash:{value:REPLAY_VIEW.flashSec/revealSec},uGrow:{value:REPLAY_VIEW.flashGrow},uFreshColor:{value:new THREE.Color(colors.fresh)}};
  const mat=new THREE.PointsMaterial({size:REPLAY_VIEW.pointSize,vertexColors:true,transparent:true,depthWrite:false,toneMapped:false});
  mat.onBeforeCompile=sh=>{Object.assign(sh.uniforms,R.u);
    sh.vertexShader='attribute float appear;uniform float uNow,uFlash,uGrow;varying float vFresh;\n'+sh.vertexShader.replace('gl_PointSize = size;',
      'float age=clamp((uNow-appear)/uFlash,0.,1.);vFresh=1.-age*age*(3.-2.*age);gl_PointSize = size*(1.+(uGrow-1.)*vFresh);');
    sh.fragmentShader='uniform vec3 uFreshColor;varying float vFresh;\n'+sh.fragmentShader.replace('#include <color_fragment>',
      '#include <color_fragment>\n{vec2 d=gl_PointCoord-.5;if(dot(d,d)>.25)discard;}diffuseColor.rgb=mix(diffuseColor.rgb,uFreshColor,vFresh);')};
  R.cloud=new THREE.Points(cloudGeo,mat);R.revealSec=revealSec;
  R.times=track.frames.map(f=>f.t);
  // the path: a thick line (Line2, width in screen pixels), drawn over the points; its length follows the video time (instanceCount)
  const pathGeo=new LineGeometry();pathGeo.setPositions(track.frames.flatMap(f=>f.p));
  R.path=new Line2(pathGeo,new LineMaterial({color:colors.path,linewidth:REPLAY_VIEW.pathWidth,worldUnits:false,transparent:true,depthTest:false,toneMapped:false}));R.res=new THREE.Vector2();
  // the frustum: a pyramid `frustumDepth` m deep by the intrinsics, its image plane filled half-transparent
  const {fx,fy,cx,cy,width:W,height:H}=track.intrinsics,d=REPLAY_VIEW.frustumDepth,o=new THREE.Vector3(),k=[[0,0],[W,0],[W,H],[0,H]].map(([u,v])=>new THREE.Vector3((u-cx)/fx*d,-(v-cy)/fy*d,-d));
  const faded=(m,opacity)=>{m.userData.opacity=opacity;return m};
  R.frustum=new THREE.Group();
  R.frustum.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints([o,k[0],o,k[1],o,k[2],o,k[3],k[0],k[1],k[1],k[2],k[2],k[3],k[3],k[0]]),faded(new THREE.LineBasicMaterial({color:colors.frustum,transparent:true,depthTest:false,toneMapped:false}),1)),
    new THREE.Mesh(new THREE.BufferGeometry().setFromPoints([k[0],k[1],k[2],k[0],k[2],k[3]]),faded(new THREE.MeshBasicMaterial({color:colors.plane,transparent:true,opacity:.35,depthTest:false,depthWrite:false,side:THREE.DoubleSide,toneMapped:false}),.35)),
    new THREE.Mesh(new THREE.SphereGeometry(.07,16,12),faded(new THREE.MeshBasicMaterial({color:colors.frustum,transparent:true,depthTest:false,toneMapped:false}),1)));
  R.cam=new THREE.PerspectiveCamera();
  g.add(R.cloud,R.path,R.frustum);g.traverse(m=>{m.userData.replay=true;m.raycast=()=>{};m.frustumCulled=false;m.renderOrder=m===R.frustum||m.parent===R.frustum?31:m===R.path?25:20});
  this.scene.add(g);
  // the frames of the replay (Bulat 19.11 «маленькие сцены частично закрыты»): with the panels over the scene known (callback freeRect),
  // acts 1–2 frame the cloud and the path, act 3 and the editor after it the plan with its furniture, each in the part of the scene left
  // free by the panels; without it (camview's scene) the old overview below
  if(this.cb.freeRect){const b=new THREE.Box3(),v=new THREE.Vector3();for(let i=0;i<n;i++)b.expandByPoint(v.fromArray(positions,3*i));for(const f of track.frames)b.expandByPoint(v.fromArray(f.p));if(!b.isEmpty())R.cloudBox=b}
  // the overview of acts 1–2: from above and the side, the whole plan in the frame
  const pts=walls.length?walls.flatMap(w=>[w.a,w.b]):[[0,0],[1,1]],xs=pts.map(v=>v[0]),zs=pts.map(v=>v[1]),ctr=new THREE.Vector3((Math.min(...xs)+Math.max(...xs))/2,0,(Math.min(...zs)+Math.max(...zs))/2);
  const ext=Math.max(Math.max(...xs)-Math.min(...xs),Math.max(...zs)-Math.min(...zs),2),aspect=this.el.clientWidth/this.el.clientHeight||1.5,dist=ext*1.6/Math.min(aspect,1.25);
  R.view={position:ctr.clone().add(new THREE.Vector3(dist*.28,dist*1.0,dist*.62)),target:ctr};
  for(const k of ['architecture','furniture','labels','dimensionGroup','cloud','boxGroup','research','cameras'])if(this[k])this[k].visible=false;
  if(this.selectionBox)this.selectionBox.visible=false;this.drawRotateHandle(null);
  this.renderer.shadowMap.needsUpdate=true;  // the hidden plan casts no shadow: the shadow map of the finished scene must go (Bulat 17.11)
  this.replaySet({act:1,revealed:0,fresh:0,cloudOpacity:0,frustumT:null,walls:0,floors:0,furniture:0,fade:1,camera:0});
 }
 replaySet(s){
  const R=this._replay;if(!R)return null;
  R.cloud.geometry.setDrawRange(0,s.revealed);R.u.uNow.value=s.now??(s.act===3?2:-1);R.now=R.u.uNow.value;
  R.cloud.material.opacity=s.cloudOpacity;R.cloud.visible=s.revealed>0&&s.cloudOpacity>.005;
  const on=s.frustumT!=null&&s.fade>.005;R.frustum.visible=R.path.visible=on;
  if(on){R.place(s.frustumT,R.cam);R.frustum.position.copy(R.cam.position);R.frustum.quaternion.copy(R.cam.quaternion);
    let n=0;while(n<R.times.length&&R.times[n]<=s.frustumT)n++;R.path.geometry.instanceCount=Math.max(n-1,0);R.path.visible=n>1;
    this.renderer.getSize(R.res);R.path.material.resolution.copy(R.res);R.path.material.opacity=s.fade;R.frustum.traverse(m=>{if(m.material)m.material.opacity=m.material.userData.opacity*s.fade})}
  const l=this.project.layers||{},plan=s.act===3,grow=(v,i,n)=>{if(n<=1)return Math.min(1,Math.max(0,v));return Math.min(1,Math.max(0,(v-i/(n-1)*.65)/.35))};
  this.architecture.visible=plan&&l.architecture!==false;this.furniture.visible=plan&&l.furniture!==false;
  let wsum=0;for(let i=0;i<R.nWalls;i++)wsum+=grow(s.walls,i,R.nWalls);
  for(const it of R.items){
   if(it.kind==='wall'){const g=Math.max(grow(s.walls,it.i,R.nWalls),1e-3);it.o.visible=it.visible&&g>1e-3;it.o.scale.y=it.scaleY*g;it.o.position.y=it.y*g}
   else if(it.kind==='floor')it.o.visible=it.visible&&grow(s.floors,R.floors.indexOf(it),R.floors.length)>0;
   else it.o.visible=it.visible&&s.walls>=1;
  }
  let fsum=0;R.furniture.forEach((it,k)=>{const g=grow(s.furniture,k,R.furniture.length);fsum+=g;it.o.visible=it.visible&&g>0;it.o.scale.copy(it.scale).multiplyScalar(Math.max(g,1e-3))});
  const e=s.camera;R.vp||=new THREE.Vector3();R.vp.copy(R.view.position).sub(R.view.target).applyAxisAngle(THREE.Object3D.DEFAULT_UP,s.orbit||0).add(R.view.target);  // orbit: the turn of the view round the plan in the hold after act 2
  let vt=R.view.target;
  if(R.cloudBox){const f=this.framePose(R.cloudBox,R.vp.clone().sub(R.view.target),this.cb.freeRect(true));if(f){R.vp.copy(f.position);vt=f.target}}
  if(plan&&!R.home)this.replayHomePose();
  const home=R.home||{position:R.camera,target:R.target};
  this.camera.position.copy(R.vp).lerp(home.position,e);
 this.controls.target.copy(vt).lerp(home.target,e);this.camera.lookAt(this.controls.target);
  if(plan&&performance.now()-R.shadowAt>400){R.shadowAt=performance.now();this.renderer.shadowMap.needsUpdate=true}
  this.dirty=true;
  return {walls:R.nWalls?wsum/R.nWalls:1,furniture:R.furniture.length?fsum/R.furniture.length:1,frustum:R.frustum.position.toArray()};
 }
 replayEnd(){
  const R=this._replay;if(!R)return;this._replay=null;
  for(const it of R.items){it.o.visible=it.visible;it.o.scale.y=it.scaleY;it.o.position.y=it.y}
  for(const it of R.furniture){it.o.visible=it.visible;it.o.scale.copy(it.scale)}
  this.scene.remove(R.group);R.group.traverse(m=>{m.geometry?.dispose();m.material?.dispose()});
  if(this.autoFit&&(this.el.clientWidth!==this.fitW||this.el.clientHeight!==this.fitH)){this.fit();R.camera=this.camera.position.clone();R.target=this.controls.target.clone();R.home=null}  // the scene resized during the replay
  if(!R.home)this.replayHomePose(R);const home=R.home||{position:R.camera,target:R.target};
  this.camera.position.copy(home.position);this.controls.target.copy(home.target);this.controls.enabled=R.controls;
  {const d=home.position.distanceTo(home.target);if(d>this.controls.maxDistance){this.controls.maxDistance=Math.ceil(d*1.05);this.camera.far=Math.max(this.camera.far,Math.ceil((d+(R.homeBox?R.homeBox.getSize(new THREE.Vector3()).length():0))*1.1));this.camera.updateProjectionMatrix()}}  // the orbit's limit must not pull the framed view in
  this.controls.update();
  this.applyLayers();this.renderer.shadowMap.needsUpdate=true;this.dirty=true;this.drawRotateHandle(this.selected);
 }
 // The editor's view the replay ends in: the plan with its furniture, as the editor will show them, framed in the scene less its panels and
 // seen the way the editor's camera looks; the owner's saved camera stays when it already holds the whole plan in the free part.
 replayHomePose(R=this._replay){if(!R||!this.cb.freeRect)return;
  for(const it of R.items){it.o.scale.y=it.scaleY;it.o.position.y=it.y}for(const it of R.furniture)it.o.scale.copy(it.scale);  // the measure takes the finished plan; the next replaySet animates again
  const saved=new Map([...R.items,...R.furniture].map(it=>[it.o,it.visible])),box=new THREE.Box3();
  for(const g of [this.architecture,this.furniture]){g.updateMatrixWorld(true);g.traverse(o=>{if(!o.isMesh||!o.geometry)return;for(let a=o;a&&a!==g;a=a.parent)if(!(saved.get(a)??a.visible))return;
   if(!o.geometry.boundingBox)o.geometry.computeBoundingBox();box.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld))})}
  if(box.isEmpty())return;R.homeBox=box;
  // free both of the editor's bars and of the replay's head (while it is there): act 3 flies into this view, the editor then keeps it
  const a=this.cb.freeRect(false),q=this.cb.freeRect(true),rect={left:Math.max(a.left,q.left),top:Math.max(a.top,q.top),right:Math.min(a.right,q.right),bottom:Math.min(a.bottom,q.bottom)};
  R.home=!this.autoFit&&this.poseFits(R.camera,R.target,box,rect)?{position:R.camera.clone(),target:R.target.clone()}:this.framePose(box,R.camera.clone().sub(R.target),rect)}
 // The pose that frames box in rect ({left,top,right,bottom}, px of the scene) seen along dir: the nearest camera at which every corner of box
 // projects inside rect shrunk by `margin` of its size on each side. In the camera's axes a corner at depth D = qz − pz projects inside
 // [xa, xb] (NDC) iff qx − xb·tanX·D ≤ px ≤ qx − xa·tanX·D: linear in the camera's place, so the depth pz goes by bisection and px, py
 // take the middle of what is left (an off-centre rect moves the camera sideways, the view keeps its direction).
 framePose(box,dir,rect,margin=.06){const w=this.el.clientWidth,h=this.el.clientHeight;if(!w||!h||!box||box.isEmpty()||!rect||dir.lengthSq()<1e-9)return null;
  const rw=rect.right-rect.left,rh=rect.bottom-rect.top;if(rw<8||rh<8)return null;
  const c=new THREE.PerspectiveCamera();c.position.copy(dir);c.lookAt(0,0,0);
  const r=new THREE.Vector3(1,0,0).applyQuaternion(c.quaternion),u=new THREE.Vector3(0,1,0).applyQuaternion(c.quaternion),f=new THREE.Vector3(0,0,-1).applyQuaternion(c.quaternion);
  const O=box.getCenter(new THREE.Vector3()),q=[];for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z]){const v=new THREE.Vector3(x,y,z).sub(O);q.push([v.dot(r),v.dot(u),v.dot(f)])}
  const tanY=Math.tan(THREE.MathUtils.degToRad(this.camera.fov)/2),tanX=tanY*w/h;
  const xa=2*(rect.left+margin*rw)/w-1,xb=2*(rect.right-margin*rw)/w-1,ya=1-2*(rect.bottom-margin*rh)/h,yb=1-2*(rect.top+margin*rh)/h;
  const span=pz=>{let x0=-Infinity,x1=Infinity,y0=-Infinity,y1=Infinity;for(const [qx,qy,qz] of q){const D=qz-pz;x0=Math.max(x0,qx-xb*tanX*D);x1=Math.min(x1,qx-xa*tanX*D);y0=Math.max(y0,qy-yb*tanY*D);y1=Math.min(y1,qy-ya*tanY*D)}return x0<=x1&&y0<=y1?[(x0+x1)/2,(y0+y1)/2]:null};
  let near=Math.min(...q.map(v=>v[2]))-Math.max(this.camera.near*2,.05),far=near-1;
  for(let k=0;!span(far);k++){if(k>60)return null;far=near-(near-far)*2}
  if(span(near))far=near;else for(let k=0;k<50;k++){const m=(near+far)/2;if(span(m))far=m;else near=m}
  const [px,py]=span(far),target=O.clone().addScaledVector(r,px).addScaledVector(u,py);
  return {position:target.clone().addScaledVector(f,far),target}}
 // Whether the camera at pos looking at target shows every corner of box inside rect (px of the scene) with `margin` of its size on each side,
 // the picture spanning at least `fill` of rect along one of its sides.
 poseFits(pos,target,box,rect,margin=.04,fill=.45){const w=this.el.clientWidth,h=this.el.clientHeight;if(!w||!h||!rect)return false;
  const c=new THREE.PerspectiveCamera(this.camera.fov,w/h,this.camera.near,this.camera.far);c.position.copy(pos);c.lookAt(target);c.updateMatrixWorld();
  let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity;
  for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z]){const v=new THREE.Vector3(x,y,z);if(v.clone().applyMatrix4(c.matrixWorldInverse).z>-c.near)return false;v.project(c);
   const sx=(v.x+1)/2*w,sy=(1-v.y)/2*h;x0=Math.min(x0,sx);x1=Math.max(x1,sx);y0=Math.min(y0,sy);y1=Math.max(y1,sy)}
  const rw=rect.right-rect.left,rh=rect.bottom-rect.top;
  return x0>=rect.left+margin*rw&&x1<=rect.right-margin*rw&&y0>=rect.top+margin*rh&&y1<=rect.bottom-margin*rh&&Math.max((x1-x0)/rw,(y1-y0)/rh)>=fill}
 get replaying(){return !!this._replay}
 // For checks: the size (m) of point k (in the order of appearance) at this moment of the replay, and the cloud's own size.
 replayPointSize(k){const R=this._replay;if(!R)return null;const base=REPLAY_VIEW.pointSize,f=flashOf((R.now-R.appear[k])/R.u.uFlash.value);return {size:base*(1+(REPLAY_VIEW.flashGrow-1)*f),base,appear:R.appear[k],now:R.now}}
 // The view saved by replayBegin (the editor's own camera) while a replay runs, else null: what the project's settings keep.
 replayHome(){const R=this._replay;return R?{position:R.camera.toArray(),target:R.target.toArray()}:null}
 // For checks: objects of the replay in the scene (0 when no replay runs).
 replayCount(){let n=0;this.scene.traverse(m=>{if(m.userData.replay)n++});return n}

 defaultPath(){const c=this.center||new THREE.Vector3(4,0,3);return [new THREE.Vector3(-3,3,5),new THREE.Vector3(3,3,5),new THREE.Vector3(5,4,-2),new THREE.Vector3(-3,4,-3)].map(v=>({position:v.add(c).toArray(),target:[c.x,.8,c.z]}))}
}

