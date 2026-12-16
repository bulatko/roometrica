// Plan edits of walls in web/editing.js: moving a wall drags the walls meeting it at corners, a corner drags every wall ending there,
// openings stay on their wall, room vertices follow, deletion takes the wall's openings, a new wall snaps to existing corners.
import assert from 'node:assert/strict';
import {moveWall,moveCorner,deleteWall,addWall,snapPoint,corner} from '../web/editing.js';
const near=(p,q,tol=1e-6)=>assert.ok(Math.hypot(p[0]-q[0],p[1]-q[1])<=tol,`${JSON.stringify(p)} != ${JSON.stringify(q)}`);
const onWall=(o,w)=>{for(const p of [o.a,o.b]){const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],l=Math.hypot(dx,dz),t=((p[0]-w.a[0])*dx+(p[1]-w.a[1])*dz)/(l*l),gap=Math.abs((p[0]-w.a[0])*dz-(p[1]-w.a[1])*dx)/l;assert.ok(t>=-1e-6&&t<=1+1e-6&&gap<.01,`проём ${o.id} не на стене ${w.id}`)}};
// a 4 x 3 room; the left corner of the bottom wall is 1.5 cm off (as recognized from video)
const room=()=>({walls:[{id:'w1',a:[0,0],b:[4,0],height:2.7,thickness:.12},{id:'w2',a:[4,0],b:[4,3],height:2.7,thickness:.12},{id:'w3',a:[4,3],b:[0,3],height:2.7,thickness:.12},{id:'w4',a:[0,3],b:[-.015,.01],height:2.7,thickness:.12}],
 rooms:[{id:'r1',name:'Комната',color:'#dddddd',polygon:[[0,0],[4,0],[4,3],[0,3]]}],objects:[],openings:[{id:'d1',kind:'door',wallId:'w3',a:[3,3],b:[2.2,3],height:2.1,sillHeight:0},{id:'win',kind:'window',wallId:'w1',a:[1,0],b:[2,0],height:1.4,sillHeight:.9}],ceilingHeight:2.7});
{ // move the bottom wall 0.5 m out (normal of a->b = (0,1) points into the room; -0.5 moves it to z=-0.5)
 const p=room();moveWall(p,p.walls[0],-.5);
 near(p.walls[0].a,[0,-.5]);near(p.walls[0].b,[4,-.5]);
 near(p.walls[1].a,[4,-.5]);near(p.walls[1].b,[4,3]);  // right wall stretched, direction kept
 near(p.walls[3].b,[-.015-.015/2.99*.5,-.49]);near(p.walls[3].a,[0,3]); // left wall stretched along itself, the 1.5 cm offset kept
 near(p.openings[1].a,[1,-.5]);near(p.openings[1].b,[2,-.5]);onWall(p.openings[1],p.walls[0]);  // the window went with its wall
 near(p.openings[0].a,[3,3]);near(p.openings[0].b,[2.2,3]); // the door on the opposite wall did not move
 near(p.rooms[0].polygon[0],[0,-.5]);near(p.rooms[0].polygon[1],[4,-.5]);near(p.rooms[0].polygon[2],[4,3]);
}
{ // move the right wall: the door on the top wall keeps its distance from the fixed far corner
 const p=room();moveWall(p,p.walls[1],-1);  // normal of (4,0)->(4,3) is (-1,0); -1 moves it to x=5
 near(p.walls[1].a,[5,0]);near(p.walls[2].a,[5,3]);near(p.walls[2].b,[0,3]);
 near(p.openings[0].a,[3,3]);near(p.openings[0].b,[2.2,3]);onWall(p.openings[0],p.walls[2]);
}
{ // drag the top right corner: both walls ending there follow, openings stay on them
 const p=room();assert.deepEqual(corner(p,p.walls[1],'b').map(c=>c.wall.id+c.key),['w2b','w3a']);
 moveCorner(p,p.walls[1],'b',[.3,.2]);near(p.walls[1].b,[4.3,3.2]);near(p.walls[2].a,[4.3,3.2]);near(p.walls[2].b,[0,3]);near(p.rooms[0].polygon[2],[4.3,3.2]);
 for(const o of p.openings)onWall(o,p.walls.find(w=>w.id===o.wallId));
 assert.throws(()=>moveCorner(p,p.walls[1],'b',[-.3,-3.2+.01]),/короче 5 см/);
}
{ // the offset corner (1.5 cm apart, not parallel) is one corner
 const p=room();assert.deepEqual(corner(p,p.walls[0],'a').map(c=>c.wall.id+c.key),['w1a','w4b']);
}
{ // delete a wall with its openings; add a wall snapped to corners
 const p=room();deleteWall(p,'w1');assert.deepEqual(p.walls.map(w=>w.id),['w2','w3','w4']);assert.deepEqual(p.openings.map(o=>o.id),['d1']);
 const a=snapPoint(p,[4.05,2.9]),b=snapPoint(p,[1.234,1.5]);near(a,[4,3]);near(b,[1.23,1.5]);
 const w=addWall(p,a,b);assert.equal(w.id,'w5');assert.equal(w.thickness,.12);assert.equal(w.height,2.7);assert.equal(p.walls.length,4);
 assert.throws(()=>addWall(p,[0,0],[.05,0]),/короче 10 см/);
}
console.log('wall edit OK');
