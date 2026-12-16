// Doors and windows added in the editor (web/editing.js): defaults, inside the wall ends, never over another opening,
// sliding stops at the ends and at the neighbours, resizing keeps the centre, a partition (one thick wall) works the same.
import assert from 'node:assert/strict';
import {addOpening,moveOpening,resizeOpening,deleteOpening,openingSpan,moveWall} from '../web/editing.js';
const near=(a,b,eps=1e-3)=>assert.ok(Math.abs(a-b)<=eps,`${a} != ${b}`);
const project=()=>({walls:[{id:'w1',a:[0,0],b:[3,0],height:2.7,thickness:.12},{id:'w2',a:[3,0],b:[3,4],height:2.7,thickness:.3,partition:true}],rooms:[],openings:[]});
const span=(p,o)=>openingSpan(p.walls.find(w=>w.id===o.wallId),o);
{ // defaults, centred on the click
 const p=project(),d=addOpening(p,'door',[1.5,.04]);assert.equal(d.wallId,'w1');assert.equal(d.kind,'door');const [s,e]=span(p,d);near(s,1.05);near(e,1.95);near(d.height,2.1);near(d.sillHeight,0);
 const w=addOpening(p,'window',[3.1,2]);assert.equal(w.wallId,'w2');const [s2,e2]=span(p,w);near(e2-s2,1.2);near((s2+e2)/2,2);near(w.height,1.4);near(w.sillHeight,.9);
 assert.notEqual(d.id,w.id);assert.equal(p.openings.length,2);
}
{ // a click near an end: shifted inside the wall, not shrunk
 const p=project(),d=addOpening(p,'door',[.1,0]);let [s,e]=span(p,d);near(s,0);near(e,.9);
 const d2=addOpening(p,'door',[2.95,0]);[s,e]=span(p,d2);near(s,2.1);near(e,3);
}
{ // next to an opening: shifted past it with 5 cm clearance; no room left -> an error, nothing added
 const p=project();addOpening(p,'door',[1.2,0]);const d2=addOpening(p,'door',[1.9,0]);const [s,e]=span(p,d2);near(s,1.7);near(e,2.6);
 assert.throws(()=>addOpening(p,'door',[2.9,0]),/не помещается/);assert.equal(p.openings.length,2);
 assert.throws(()=>addOpening(p,'door',[1.5,1.5]),/Щёлкните по стене/);
}
{ // sliding stops at the wall end and at the neighbour
 const p=project(),d=addOpening(p,'door',[.6,0]),d2=addOpening(p,'door',[2.4,0]);
 moveOpening(p,d,5);let [s,e]=span(p,d);near(e,span(p,d2)[0]-.05);moveOpening(p,d,-10);[s,e]=span(p,d);near(s,0);near(e-s,.9);
}
{ // resize keeps the centre, refuses to overlap, height + sill within the wall
 const p=project(),d=addOpening(p,'door',[1.5,0]);resizeOpening(p,d,{width:1.2});let [s,e]=span(p,d);near((s+e)/2,1.5);near(e-s,1.2);
 assert.throws(()=>resizeOpening(p,d,{width:3.5}),/не помещается/);assert.throws(()=>resizeOpening(p,d,{height:2.8}),/выше стены/);
 const w=addOpening(p,'window',[3,1]);resizeOpening(p,w,{sillHeight:1.2});near(w.sillHeight,1.2);
 deleteOpening(p,d.id);assert.equal(p.openings.length,1);
}
{ // an added opening moves with its wall (existing rule for detected openings)
 const p=project(),d=addOpening(p,'door',[1.5,0]);moveWall(p,p.walls[0],.4);near(d.a[1],p.walls[0].a[1]);near(span(p,d)[0],1.05,.01);
}
console.log('openings OK');
