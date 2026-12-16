// T-junctions in web/editing.js: a partition ending on the middle of a wall stays on it when the wall is moved or its corner is dragged;
// its other end stays, its length changes by the shift, a door on the partition keeps its place along it. Also with a video-like 12 cm gap.
import assert from 'node:assert/strict';
import {moveWall,moveCorner} from '../web/editing.js';
const len=w=>Math.hypot(w.b[0]-w.a[0],w.b[1]-w.a[1]);
const lineGap=(p,w)=>((p[1]-w.a[1])*(w.b[0]-w.a[0])-(p[0]-w.a[0])*(w.b[1]-w.a[1]))/len(w);
const close=(a,b,tol,msg)=>assert.ok(Math.abs(a-b)<=tol,`${msg}: ${a} != ${b}`);
// 4 x 3 room, partition w5 from the bottom wall (its end `gap` off the wall line, as recognized from video) up to the top wall
const room=gap=>({walls:[{id:'w1',a:[0,0],b:[4,0],height:2.7,thickness:.12},{id:'w2',a:[4,0],b:[4,3],height:2.7,thickness:.12},{id:'w3',a:[4,3],b:[0,3],height:2.7,thickness:.12},{id:'w4',a:[0,3],b:[0,0],height:2.7,thickness:.12},
 {id:'w5',a:[2,gap],b:[2,3-gap],height:2.7,thickness:.12}],rooms:[],objects:[],openings:[{id:'d5',kind:'door',wallId:'w5',a:[2,2],b:[2,2.8-gap],height:2.1,sillHeight:0}],ceilingHeight:2.7});
for(const gap of [0,.124]){
 { // move the bottom wall 0.3 m out: the partition end goes with it, its top end stays, the door stays
  const p=room(gap),w5=p.walls[4],before=len(w5),top=[...w5.b];moveWall(p,p.walls[0],-.3);
  close(lineGap(w5.a,p.walls[0]),gap,.001,`gap ${gap}: конец перегородки не на стене`);
  close(w5.a[0],2,.001,`gap ${gap}: конец уехал вдоль стены`);close(len(w5)-before,.3,1e-6,`gap ${gap}: длина изменилась не на сдвиг`);
  assert.deepEqual(w5.b,top,'второй конец сдвинулся');close(p.openings[0].a[0],2,1e-9,'дверь');close(p.openings[0].a[1],2,1e-9,'дверь');
 }
 { // drag the bottom right corner 0.3 m down: the bottom wall tilts, the partition end follows it at the same place along it
  const p=room(gap),w5=p.walls[4],before=len(w5),top=[...w5.b];moveCorner(p,p.walls[0],'b',[0,-.3]);
  close(lineGap(w5.a,p.walls[0]),gap,.001,`gap ${gap}: после угла конец не на стене`);
  const shift=Math.hypot(w5.a[0]-2,w5.a[1]-gap);assert.ok(shift>.14,`конец не последовал за стеной: ${shift}`);
  close(len(w5)-before,shift,.002,`gap ${gap}: после угла длина изменилась не на сдвиг`);assert.deepEqual(w5.b,top,'второй конец сдвинулся');
 }
}
{ // a partition end near a wall end belongs to that corner, not to the middle of the wall: unchanged behaviour
 const p=room(0);p.walls[4].a=[.1,.13];moveWall(p,p.walls[0],-.3);assert.deepEqual(p.walls[4].a,[.1,.13]);
}
console.log('tjunction OK');
