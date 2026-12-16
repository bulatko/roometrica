// A door opening with leaf === false (a passage of the post-processed plan, see roomplan/video_service.py) is drawn
// without a door leaf: no leaf mesh in 3D, no leaf and no swing arc in 2D; a usual door keeps both.
// Runs the app's own RoomScene.makeOpening in node (stubs as in tests/demo_place.mjs).
import assert from 'node:assert/strict';
import {register} from 'node:module';
const root=new URL('../web/',import.meta.url).href;
register('data:text/javascript,'+encodeURIComponent(`const root=${JSON.stringify(root)};export async function resolve(s,c,n){if(s==='three')return{url:root+'vendor/three/build/three.module.js',shortCircuit:true};if(s.startsWith('three/addons/'))return{url:root+'vendor/three/examples/jsm/'+s.slice(13),shortCircuit:true};return n(s,c)}`));
const ctx=new Proxy(function(){},{get:(t,k)=>k==='canvas'?{}:k===Symbol.toPrimitive?()=>0:ctx,apply:()=>ctx,set:()=>true});
globalThis.document={createElement:()=>({getContext:()=>ctx,style:{},width:0,height:0,addEventListener(){},toDataURL:()=>''}),createElementNS:()=>({style:{},addEventListener(){}})};
globalThis.window??=globalThis;
const THREE=await import('three');
const {RoomScene}=await import(root+'scene.js');
const count=(mode,o)=>{
  const self={mode,cutaway:true,project:{ceilingHeight:2.7,walls:[{id:'w1',a:[0,0],b:[4,0],height:2.7,thickness:.12}]},architecture:new THREE.Group()};
  RoomScene.prototype.makeOpening.call(self,o);
  let leaves=0,lines=0,casing=0;self.architecture.traverse(m=>{if(m.userData.doorLeaf)leaves++;if(m.isLine)lines++;if(m.userData.doorCasing)casing++});
  return {leaves,lines,casing};
};
const door={id:'d1',kind:'door',wallId:'w1',a:[1,0],b:[2,0],height:2.1,sillHeight:0};
const passage={...door,id:'p1',leaf:false};
let r=count('3d',door);assert.equal(r.leaves,1);assert.equal(r.casing,1);
r=count('3d',passage);assert.equal(r.leaves,0);assert.equal(r.casing,1);
r=count('2d',door);assert.equal(r.lines,1);
r=count('2d',passage);assert.equal(r.lines,0);
console.log('passage leaf: ok');
