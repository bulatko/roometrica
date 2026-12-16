// Resize handles of furniture (web/resize.js): a side handle changes one axis, a corner two, the opposite side stays,
// Shift keeps the proportions of all three axes, every axis >= 5 cm, a wall-mounted object stays in the plane of its wall.
import assert from 'node:assert/strict';
import {resizeObject,handlePoints,HANDLES,TOP,MIN_SIZE,toWorld} from '../web/resize.js';
import {normalizePlacement} from '../web/editing.js';
const near=(a,b,tol=1e-6,msg='')=>assert.ok(Math.abs(a-b)<=tol,`${msg} ${a} != ${b}`);
const H=key=>HANDLES.find(h=>h.key===key);
// world point of the local face/corner (fx,fz in {-1,0,1}) of o
// a point of the footprint (side middle, corner, centre) at the top, from the geometry (a wall-mounted object has no handles on its corners)
const face=(o,fx,fz)=>{const [x,z]=toWorld(o,fx*o.size[0]/2,fz*o.size[2]/2);return [x,o.position[1]+o.size[1],z]};
const shift=(o,h,dl)=>{const r=o.rotation,c=Math.cos(r),s=Math.sin(r);return [dl[0]*c+dl[1]*s,0,-dl[0]*s+dl[1]*c]};  // local (x,z) -> world
const r=.7,o={id:'o',mount:'floor',position:[1.3,0,-2.1],rotation:r,size:[1.2,.8,.6]};
let n=0;const ok=m=>{n++;console.log('ok',m)};
for(const [key,axis,dl] of [['1,0',0,[.2,0]],['-1,0',0,[-.2,0]],['0,1',2,[0,.2]],['0,-1',2,[0,-.2]]]){
 const h=H(key),res=resizeObject(o,h,shift(o,h,dl)),q={...o,...res};
 near(res.size[axis],o.size[axis]+.2,1e-9,`${key} ось ${axis}`);
 for(const i of [0,1,2])if(i!==axis)near(res.size[i],o.size[i],1e-12,`${key} ось ${i}`);
 const a=face(o,-h.sx,-h.sz),b=face(q,-h.sx,-h.sz);
 near(Math.hypot(a[0]-b[0],a[2]-b[2]),0,1e-6,`${key} противоположная сторона`);near(res.position[1],o.position[1],0,'низ');
 const t=face(q,h.sx,h.sz),t0=face(o,h.sx,h.sz),moved=shift(o,h,dl);near(Math.hypot(t[0]-t0[0]-moved[0],t[2]-t0[2]-moved[2]),0,1e-6,`${key} ручка под указателем`);
 ok(`сторона ${key}: ось ${axis} +0.2, противоположная на месте, остальные оси те же`);
}
{ // a pointer motion across the handle's axis changes nothing
 const res=resizeObject(o,H('1,0'),shift(o,H('1,0'),[0,.3]));assert.deepEqual(res.size,o.size);near(Math.hypot(res.position[0]-o.position[0],res.position[2]-o.position[2]),0,1e-12);
 ok('смещение поперёк оси ручки стороны ничего не меняет');
}
for(const key of ['1,1','-1,1','1,-1','-1,-1']){
 const h=H(key),res=resizeObject(o,h,shift(o,h,[h.sx*.2,h.sz*-.1])),q={...o,...res};
 near(res.size[0],o.size[0]+.2,1e-9,key);near(res.size[2],o.size[2]-.1,1e-9,key);near(res.size[1],o.size[1],0,key);
 const a=face(o,-h.sx,-h.sz),b=face(q,-h.sx,-h.sz);near(Math.hypot(a[0]-b[0],a[2]-b[2]),0,1e-6,`${key} противоположный угол`);
 ok(`угол ${key}: ширина +0.2, глубина -0.1, противоположный угол на месте`);
}
for(const key of ['1,1','-1,0','0,1']){
 const h=H(key),res=resizeObject(o,h,shift(o,h,[h.sx*.3,h.sz*.05]),{proportional:true}),q={...o,...res},k=res.size[0]/o.size[0];
 assert.ok(k>1.01,`${key} не выросло: ${k}`);for(const i of [1,2])near(res.size[i]/o.size[i],k,1e-9,`${key} пропорция оси ${i}`);
 const a=face(o,-h.sx,-h.sz),b=face(q,-h.sx,-h.sz);near(Math.hypot(a[0]-b[0],a[2]-b[2]),0,1e-6,`${key} Shift: противоположное на месте`);
 ok(`Shift ${key}: все три оси ×${k.toFixed(4)}, противоположное на месте`);
}
{ const res=resizeObject(o,TOP,[0,.25,0]);near(res.size[1],o.size[1]+.25,1e-12);near(res.size[0],o.size[0],0);near(res.size[2],o.size[2],0);
 assert.deepEqual(res.position,o.position);
 const p=resizeObject(o,TOP,[0,.4,0],{proportional:true}),k=p.size[1]/o.size[1];near(k,1.5,1e-12);near(p.size[0]/o.size[0],k,1e-12);near(p.size[2]/o.size[2],k,1e-12);
 ok('верхняя ручка: высота +0.25, низ и след на месте; с Shift все оси ×1.5');
}
for(const [h,d] of [[H('1,0'),shift(o,H('1,0'),[-5,0])],[H('1,1'),shift(o,H('1,1'),[-5,-5])],[TOP,[0,-5,0]]]){
 const res=resizeObject(o,h,d);assert.ok(res.size.every(v=>v>=MIN_SIZE-1e-12),JSON.stringify(res.size));
 const p=resizeObject(o,h,d,{proportional:true});assert.ok(p.size.every(v=>v>=MIN_SIZE-1e-12),JSON.stringify(p.size));
 near(p.size[0]/o.size[0],p.size[1]/o.size[1],1e-9);near(p.size[2]/o.size[2],p.size[1]/o.size[1],1e-9);
 if(!h.top){const q={...o,...res},a=face(o,-h.sx,-h.sz),b=face(q,-h.sx,-h.sz);near(Math.hypot(a[0]-b[0],a[2]-b[2]),0,1e-6,'минимум: противоположное на месте')}
}
near(resizeObject(o,H('1,0'),shift(o,H('1,0'),[-5,0])).size[0],MIN_SIZE,1e-12);ok('минимум 5 см по каждой оси (и с Shift)');
{ // wall-mounted: after a width/depth/height change and normalizePlacement the back stays on the wall face, the object on its wall
 const wall={id:'w1',a:[0,0],b:[4,2],thickness:.12,height:2.6},project={walls:[wall],objects:[]};
 const t={id:'t',mount:'wall',position:[2,1.2,1],rotation:0,size:[.9,.5,.3]};project.objects.push(t);normalizePlacement(project,t);
 const L=Math.hypot(4,2),ux=4/L,uz=2/L,plane=q=>{const b=[q.position[0]-Math.sin(q.rotation)*q.size[2]/2,q.position[2]-Math.cos(q.rotation)*q.size[2]/2];return Math.abs((b[0]-wall.a[0])*(-uz)+(b[1]-wall.a[1])*ux)};
 near(plane(t),wall.thickness/2,1e-9,'исходно задник на стене');
 for(const [h,dl,prop] of [[H('1,0'),[.3,0],false],[H('0,1'),[0,.2],false],[H('0,-1'),[0,-.1],false],[H('1,1'),[.2,.2],true],[TOP,null,false]]){
  const q=structuredClone(t),res=resizeObject(t,h,dl?shift(t,h,dl):[0,.2,0],{proportional:prop});q.size=res.size;q.position=res.position;
  near(plane(q),wall.thickness/2,1e-9,`${h.key} до нормализации`);const p2={walls:[wall],objects:[q]};normalizePlacement(p2,q);
  near(plane(q),wall.thickness/2,1e-9,`${h.key} задник после нормализации`);assert.equal(q.wallId,'w1');near(q.position[1],t.position[1],1e-9,`${h.key} низ`);
  if(h.sx){const fixed=face(t,-h.sx,-1),now=face(q,-h.sx,-1);near(Math.hypot(fixed[0]-now[0],fixed[2]-now[2]),0,1e-6,`${h.key} противоположная сторона по стене`)}
 }
 assert.deepEqual(handlePoints(t).map(h=>h.key).sort(),['-1,0','1,0'],'у навесного только ручки ширины');assert.deepEqual(handlePoints(t,{top:true}).map(h=>h.key).sort(),['-1,0','1,0','top'],'в 3D у навесного ширина и высота');
 assert.equal(handlePoints({...t,mount:'floor'}).length,8,'у напольного 8 ручек на следе');
 ok('навесной предмет: ручки только ширины (и высоты в 3D); задник в плоскости стены (±1e-9), на своей стене, низ на месте; противоположная сторона по стене на месте');
}
console.log(`RESIZE OK (${n})`);
