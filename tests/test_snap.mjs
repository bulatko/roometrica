// Snapping while editing walls in 2D (web/editing.js snapEdit, snapWallOffset): alignment to x/z of other corners within a
// threshold in screen pixels, angle 0/45/90° within 5°, wall ends first, the switch and Alt turn it off.
import assert from 'node:assert/strict';
import {snapEdit,snapWallOffset,snapAngle} from '../web/editing.js';
const exact=(v,w,msg)=>assert.ok(Math.abs(v-w)<1e-9,`${msg}: ${v} != ${w}`);
const W=(id,a,b)=>({id,a,b,height:2.7,thickness:.12});
const plan=()=>({walls:[W('w1',[0,0],[4,0]),W('w2',[4,0],[4,3]),W('w3',[4,3],[0,3]),W('w4',[0,3],[0,0]),W('w5',[6,1],[8,1]),W('w6',[12,-5],[13,-5])],rooms:[],objects:[],openings:[]});
const px=.01;  // metres per screen pixel
let n=0;const ok=m=>{n++;console.log('ok',m)};
{ // x 4 px from a foreign corner -> exactly its x, with a guide from it; 20 px -> no snapping
 const p=plan(),r=snapEdit(p,[6.04,5.5],{metresPerPx:px});
 exact(r.p[0],6,'x');assert.equal(r.snap.x,true);assert.equal(r.guides.length,1);assert.deepEqual(r.guides[0].from,[6,1]);assert.deepEqual(r.guides[0].to,r.p);
 const f=snapEdit(p,[6.2,5.5],{metresPerPx:px});assert.deepEqual(f.p,[6.2,5.5]);assert.equal(f.guides.length,0);
 ok('x в 4 px от чужого угла -> ровно его x (6), направляющая от [6,1]; в 20 px -> без привязки');
}
{ // the threshold is in pixels: the same 4 px / 20 px at two zooms
 const p=plan();
 for(const m of [.01,.02]){exact(snapEdit(p,[6+4*m,5.5],{metresPerPx:m}).p[0],6,`4 px при ${m} м/px`);assert.notEqual(snapEdit(p,[6+20*m,5.5],{metresPerPx:m}).p[0],6)}
 ok('порог в пикселях: 4 px прилипает, 20 px нет — при 0.01 и 0.02 м/px одинаково');
}
{ // angle: 43 -> 45, 3 -> 0, 88 -> 90, 20 -> unchanged (from a point far from every reference)
 const p=plan(),from=[10,10],at=(deg,l=2)=>[from[0]+l*Math.cos(deg*Math.PI/180),from[1]+l*Math.sin(deg*Math.PI/180)];
 let r=snapEdit(p,at(43),{from,metresPerPx:px});assert.equal(r.snap.angle,45);exact(r.p[0]-from[0],r.p[1]-from[1],'45°');
 r=snapEdit(p,at(3),{from,metresPerPx:px});assert.equal(r.snap.angle,0);assert.equal(r.p[1],from[1]);
 r=snapEdit(p,at(88),{from,metresPerPx:px});assert.equal(r.snap.angle,90);assert.equal(r.p[0],from[0]);
 r=snapEdit(p,at(-92),{from,metresPerPx:px});assert.equal(r.snap.angle,270);assert.equal(r.p[0],from[0]);
 r=snapEdit(p,at(20),{from,metresPerPx:px});assert.equal(r.snap.angle,undefined);assert.deepEqual(r.p,at(20).map(v=>Math.round(v*100)/100));
 assert.equal(snapAngle(from,at(39.9)),null);assert.equal(snapAngle(from,at(40.1)).deg,45);
 ok('угол 43° -> 45°, 3° -> 0°, 88° -> 90°, -92° -> 270°, 20° -> без изменений; граница 5°');
}
{ // angle and alignment together: the point on the 45° ray with the x of a reference corner (12 of w6)
 const p=plan(),from=[10,10],r=snapEdit(p,[12.03,12.05],{from,metresPerPx:px});
 assert.equal(r.snap.angle,45);assert.equal(r.snap.x,true);assert.equal(r.p[0],12);exact(r.p[1],12,'z на луче 45°');assert.equal(r.guides.length,2);
 ok('угол + выравнивание: точка на луче 45° с x опорного угла -> [12, 12], две направляющие');
}
{ // the ends of the dragged wall itself are not references
 const p=plan(),w5=p.walls[4],skip=[{wall:w5,key:'a'},{wall:w5,key:'b'}];
 assert.equal(snapEdit(p,[6.04,4],{metresPerPx:px}).p[0],6);
 assert.equal(snapEdit(p,[6.04,4],{metresPerPx:px,skip}).p[0],6.04);
 ok('опорой не служат концы самой стены (skip): 6.04 остаётся 6.04, без skip -> 6');
}
{ // the switch and Alt turn it off (wall end 15 cm and the 1 cm grid stay)
 const p=plan(),from=[10,10];
 for(const o of [{enabled:false},{alt:true}]){
  const r=snapEdit(p,[6.04,5.5],{metresPerPx:px,...o});assert.deepEqual(r.p,[6.04,5.5]);assert.equal(r.guides.length,0);
  assert.deepEqual(snapEdit(p,[10+2*Math.cos(.75),10+2*Math.sin(.75)],{from,metresPerPx:px,...o}).snap,{});
  assert.deepEqual(snapEdit(p,[4.05,2.9],{metresPerPx:px,...o}).p,[4,3]);
 }
 ok('«Привязка» выкл. и Alt: без выравнивания и угла; конец стены 15 см и сетка 1 см остаются');
}
{ // a wall end within 15 cm wins over alignment
 const p=plan(),r=snapEdit(p,[4.05,2.9],{metresPerPx:px});assert.deepEqual(r.p,[4,3]);assert.equal(r.snap.end,true);
 ok('приоритет: конец стены в 15 см -> [4, 3]');
}
{ // a whole wall moved along its normal puts its line on z of another wall's corner (w5 at z=1)
 const p=plan(),w3=p.walls[2],r=snapWallOffset(p,w3,1.97,{metresPerPx:px});  // normal of (4,3)->(0,3) is (0,-1): line z = 3 - offset
 exact(3-r.offset,1,'линия стены');assert.equal(r.guides.length,1);
 assert.equal(snapWallOffset(p,w3,1.7,{metresPerPx:px}).offset,1.7);
 assert.equal(snapWallOffset(p,w3,1.97,{metresPerPx:px,alt:true}).offset,1.97);
 ok('перенос стены целиком: линия z=1.03 -> 1 (линия w5), 1.3 -> без привязки, Alt -> без привязки');
}
console.log(`SNAP TESTS OK (${n})`);
