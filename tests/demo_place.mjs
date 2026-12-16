// Runs the app's own makeFurniture and RoomScene.loadAsset in node on a project with GLB assets.
// Usage: node tests/demo_place.mjs <input.json {project,catalog}> -> stdout JSON [{id,model:[[x,y,z]..],placed:[[x,y,z]..]}]
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
const root=new URL('../web/',import.meta.url).href;
register('data:text/javascript,'+encodeURIComponent(`const root=${JSON.stringify(root)};export async function resolve(s,c,n){if(s==='three')return{url:root+'vendor/three/build/three.module.js',shortCircuit:true};if(s.startsWith('three/addons/'))return{url:root+'vendor/three/examples/jsm/'+s.slice(13),shortCircuit:true};return n(s,c)}`));
const ctx=new Proxy(function(){},{get:(t,k)=>k==='canvas'?{}:k===Symbol.toPrimitive?()=>0:ctx,apply:()=>ctx,set:()=>true});
globalThis.document={createElement:()=>({getContext:()=>ctx,style:{},width:0,height:0,addEventListener(){},toDataURL:()=>''}),createElementNS:()=>({style:{},addEventListener(){}})};
globalThis.window??=globalThis;
const THREE=await import('three');
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {makeFurniture}=await import(root+'furniture.js');
const {RoomScene}=await import(root+'scene.js');
const {project,catalog}=JSON.parse(readFileSync(process.argv[2],'utf8'));
const verts=(root3,base)=>{const out=[];root3.updateWorldMatrix(true,true);root3.traverse(m=>{if(!m.isMesh)return;const p=m.geometry.attributes.position,v=new THREE.Vector3();for(let i=0;i<p.count;i++){v.fromBufferAttribute(p,i).applyMatrix4(m.matrixWorld);out.push(v.toArray())}});return out};
const parent=new THREE.Group(),errors=new Map(),out=[];
const self={project,furniture:parent,assetErrors:errors,cb:{onAssetError:m=>errors.set('cb',m)},el:{dispatchEvent(){}},dirty:false,renderer:{shadowMap:{}},boxGroup:{children:[]},selected:null};
for(const o of project.objects){if(!o.assetId)continue;const g=makeFurniture(o,catalog);parent.add(g);await RoomScene.prototype.loadAsset.call(self,o,g);if(g.userData.assetState!=='ready')throw new Error('asset not ready: '+o.id+' '+[...errors.values()].join('; '));
const a=project.assets.find(a=>a.id===o.assetId),raw=Uint8Array.from(atob(a.data),c=>c.charCodeAt(0)).buffer,model=(await new GLTFLoader().parseAsync(raw,'')).scene;out.push({id:o.id,model:verts(model),placed:verts(g),scale:g.scale.toArray()})}
process.stdout.write(JSON.stringify(out));
