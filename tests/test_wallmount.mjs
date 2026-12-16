// Wall-mounted items (mount 'wall') in web/editing.js: they attach to a wall added with addWall, keep their own wall while dragged
// (another wall only when it is WALL_SWITCH nearer) and their side (another side only past the wall line by more than their depth),
// follow their own wall when it is moved, its corner dragged or its length changed, and go to the nearest wall or the floor when it is deleted.
import assert from 'node:assert/strict';
import {normalizePlacement,normalizeEdits,moveWall,moveCorner,resizeWall,deleteWall,addWall} from '../web/editing.js';
const close=(a,b,tol,msg)=>assert.ok(Math.abs(a-b)<=tol,`${msg}: ${a} != ${b} (±${tol})`);
// a 4 x 3 room and a partition w5 drawn with "+ Стена" across it at z = 1.5 from x = 1 to x = 3
const room=()=>{const p={walls:[{id:'w1',a:[0,0],b:[4,0],height:2.7,thickness:.12},{id:'w2',a:[4,0],b:[4,3],height:2.7,thickness:.12},{id:'w3',a:[4,3],b:[0,3],height:2.7,thickness:.12},{id:'w4',a:[0,3],b:[0,0],height:2.7,thickness:.12}],
 rooms:[{id:'r1',name:'Комната',color:'#dddddd',polygon:[[0,0],[4,0],[4,3],[0,3]]}],objects:[],openings:[{id:'win',kind:'window',wallId:'w1',a:[1,0],b:[2,0],height:1.4,sillHeight:.9}],ceilingHeight:2.7};
 addWall(p,[1,1.5],[3,1.5]);return p};
const tv=(x,z)=>({id:'tv',name:'Телевизор',catalogId:'tv-2',kind:'tv',size:[.97,.6,.1],color:'#222',mount:'wall',position:[x,1.2,z],rotation:0});
const wall=(p,id)=>p.walls.find(w=>w.id===id);
// along the wall from a, signed distance from its line (left normal of a->b), face gap
function rel(o,w){const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],L=Math.hypot(dx,dz),ux=dx/L,uz=dz/L,x=o.position[0]-w.a[0],z=o.position[2]-w.a[1],s=-x*uz+z*ux;
 return {along:x*ux+z*uz,s,gap:Math.abs(s)-w.thickness/2-o.size[2]/2,side:s>=0?1:-1,L,facing:Math.sin(o.rotation)*-uz*(s>=0?1:-1)+Math.cos(o.rotation)*ux*(s>=0?1:-1)}}
const flush=(o,w,msg)=>{const r=rel(o,w);assert.equal(o.wallId,w.id,`${msg}: стена ${o.wallId}, ждали ${w.id}`);close(r.gap,0,1e-9,`${msg}: зазор до грани`);close(r.facing,1,1e-9,`${msg}: смотрит не от стены`);
 assert.ok(r.along>=o.size[0]/2-1e-9&&r.along<=r.L-o.size[0]/2+1e-9,`${msg}: за концом стены (вдоль ${r.along}, длина ${r.L})`);return r};
// distance from p to the nearest centre point of an item of this width on the wall line (the measure of normalizePlacement)
function fitDist(p,w,width){const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],L=Math.hypot(dx,dz),ux=dx/L,uz=dz/L;const t=Math.min(Math.max((p[0]-w.a[0])*ux+(p[1]-w.a[1])*uz,width/2),L-width/2);return Math.hypot(p[0]-w.a[0]-ux*t,p[1]-w.a[1]-uz*t)}
let n=0,failed=0;const test=(name,f)=>{try{f();n++;console.log('ok',name)}catch(e){failed++;console.log('FAIL',name,'—',e.message.split('\n')[0])}};

test('предмет привязывается к стене, добавленной addWall',()=>{
 const p=room(),o=tv(2,1.3);assert.equal(p.walls[4].id,'w5');normalizePlacement(p,o);
 const r=flush(o,wall(p,'w5'),'к новой стене');assert.equal(r.side,-1);close(r.along,1,1e-9,'место вдоль');close(o.position[2],1.5-.06-.05,1e-9,'z у грани');
});
test(`скольжение: указатель ближе к соседней стене на 0.1 м — остаётся на своей, на 0.5 м — переходит`,()=>{
 const p=room(),o=tv(2,1.3);normalizePlacement(p,o);const w5=wall(p,'w5'),w2=wall(p,'w2'),z=o.position[2];
 const at=d=>{let lo=2.5,hi=4;for(let i=0;i<60;i++){const m=(lo+hi)/2;if(fitDist([m,z],w5,.97)-fitDist([m,z],w2,.97)<d)lo=m;else hi=m}return lo};
 const a=tv(at(.1),z);a.wallId='w5';a.rotation=o.rotation;normalizePlacement(p,a);
 const r=flush(a,w5,'на 0.1 м ближе к соседней');close(r.along,2-.485,1e-9,'прижат к концу своей стены');assert.equal(r.side,-1);
 const b=tv(at(.5),z);b.wallId='w5';b.rotation=o.rotation;normalizePlacement(p,b);flush(b,w2,'на 0.5 м ближе к соседней');
 const c=tv(at(.5),z);normalizePlacement(p,c);flush(c,w2,'без своей стены — ближайшая');
});
test('через линию стены: на половину глубины — сторона та же, на 1.5 глубины — меняется; поворот не прыгает',()=>{
 const p=room(),o=tv(2,1.3);normalizePlacement(p,o);const w5=wall(p,'w5'),rot=o.rotation;
 for(const x of [1.6,2.1,2.4]){const q={...tv(x,1.4),wallId:'w5',rotation:o.rotation};normalizePlacement(p,q);const r=flush(q,w5,'скольжение');assert.equal(r.side,-1);assert.equal(q.rotation,rot,'поворот при скольжении')}
 const half={...tv(2,1.5+.05),wallId:'w5',rotation:o.rotation};normalizePlacement(p,half);assert.equal(flush(half,w5,'за линией на 0.5 глубины').side,-1,'сторона сменилась на 0.5 глубины');
 const far={...tv(2,1.5+.15),wallId:'w5',rotation:o.rotation};normalizePlacement(p,far);assert.equal(flush(far,w5,'за линией на 1.5 глубины').side,1,'сторона не сменилась на 1.5 глубины');
});
for(const shift of [.3,-.3])test(`перенос стены на ${shift} м: вплотную к новой грани, доля вдоль та же (≤ 1 мм), сторона та же`,()=>{
 const p=room(),o=tv(1.8,1.3);normalizePlacement(p,o);p.objects.push(o);const before=structuredClone(p),r0=rel(o,wall(p,'w5'));
 moveWall(p,wall(p,'w5'),shift);normalizeEdits(p,before,[],[],true);close(wall(p,'w5').a[1],1.5+shift,1e-9,'стена перенесена');
 const r=flush(o,wall(p,'w5'),'после переноса');close(r.along/r.L,r0.along/r0.L,1e-3,'доля вдоль стены');assert.equal(r.side,r0.side,'сторона');
});
test('удлинение стены за конец b: предмет на месте вдоль от конца a',()=>{
 const p=room(),o=tv(2.3,1.3);normalizePlacement(p,o);p.objects.push(o);const before=structuredClone(p),x=o.position[0];
 resizeWall(p,wall(p,'w5'),2.6);normalizeEdits(p,before,[],[],true);flush(o,wall(p,'w5'),'после удлинения');close(o.position[0],x,1e-9,'вдоль от a');
});
test('угол стены повёрнут: то же расстояние вдоль от a, та же сторона, вплотную; укорочена — прижат к концу',()=>{
 const p=room(),o=tv(2,1.3);normalizePlacement(p,o);p.objects.push(o);let before=structuredClone(p);
 moveCorner(p,wall(p,'w5'),'b',[0,.8]);normalizeEdits(p,before,[],[],true);let r=flush(o,wall(p,'w5'),'после поворота');close(r.along,1,1e-9,'вдоль от a');assert.equal(r.side,-1);
 before=structuredClone(p);moveCorner(p,wall(p,'w5'),'b',[-.9,-.8]);normalizeEdits(p,before,[],[],true);r=flush(o,wall(p,'w5'),'после укорочения');close(r.along,r.L-.485,1e-9,'прижат к концу b');
 before=structuredClone(p);moveCorner(p,wall(p,'w5'),'a',[-.5,0]);normalizeEdits(p,before,[],[],true);flush(o,wall(p,'w5'),'конец a отодвинут');
});
test('стену удалили: ближайшая подходящая стена; подходящих нет — на пол с сообщением',()=>{
 const p=room(),o=tv(2,1.3);normalizePlacement(p,o);p.objects.push(o);let before=structuredClone(p);
 deleteWall(p,'w5');let notes=[];normalizeEdits(p,before,[],[],true,notes);flush(o,wall(p,'w1'),'после удаления');assert.deepEqual(notes,[]);
 const q=room(),big={...tv(2,1.3),size:[1.9,.6,.1]};normalizePlacement(q,big);q.objects.push(big);for(const w of q.walls)if(w.id!=='w5')w.b=[w.a[0]+(w.b[0]-w.a[0])/3,w.a[1]+(w.b[1]-w.a[1])/3];
 before=structuredClone(q);deleteWall(q,'w5');notes=[];normalizeEdits(q,before,[],[],true,notes);
 assert.equal(big.mount,'floor','без подходящей стены — на пол');assert.equal(big.position[1],0);assert.equal(big.wallId,undefined);assert.equal(notes.length,1,'сообщение');assert.match(notes[0],/на пол/);
});
test('напольные предметы, предметы на опоре и проёмы при правке стен не меняются',()=>{
 const p=room(),floor={id:'f',name:'Тумба',kind:'cabinet',size:[.6,.5,.45],color:'#fff',mount:'floor',position:[2,0,1],rotation:.3},on={id:'s',name:'Ваза',kind:'custom',size:[.2,.3,.2],color:'#fff',mount:'surface',supportId:'f',position:[2,.5,1],rotation:.3};
 p.objects.push(floor,on);const before=structuredClone(p);moveWall(p,wall(p,'w5'),.3);normalizeEdits(p,before,[],[],true);
 assert.deepEqual(p.objects,before.objects);assert.deepEqual(p.openings,before.openings);
});
if(failed){console.log(`AssertionError: не прошли ${failed} из ${n+failed}`);process.exit(1)}
console.log(`${n} тестов: навесные предметы OK`);
