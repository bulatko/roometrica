// «Повтор обработки» (web/replay.js), the pure part: times of appearance of the points (revealTimes) on the real project
// creek-beach-q and on a synthetic track, the order of the acts (timeline) and the captions; then the replay interface of
// RoomScene (web/scene.js) in node: what replayBegin/replaySet change, replayEnd restores exactly, the project is untouched.
//   node tests/test_replay.mjs [project.zip]      (default: $RES_IN/creek-beach-q.zip, else ../res_in/creek-beach-q.zip)
import assert from 'node:assert/strict';
import {register} from 'node:module';
import {execFileSync} from 'node:child_process';
const root=new URL('../web/',import.meta.url).href;
register('data:text/javascript,'+encodeURIComponent(`const root=${JSON.stringify(root)};export async function resolve(s,c,n){if(s==='three')return{url:root+'vendor/three/build/three.module.js',shortCircuit:true};if(s.startsWith('three/addons/'))return{url:root+'vendor/three/examples/jsm/'+s.slice(13),shortCircuit:true};return n(s,c)}`));
const ctx=new Proxy(function(){},{get:(t,k)=>k==='canvas'?{}:k===Symbol.toPrimitive?()=>0:ctx,apply:()=>ctx,set:()=>true});
globalThis.document={createElement:()=>({getContext:()=>ctx,style:{},width:0,height:0,addEventListener(){},toDataURL:()=>''}),createElementNS:()=>({style:{},addEventListener(){}})};
globalThis.window??=globalThis;
const THREE=await import('three');
const {revealTimes,revealOrder,countUpTo,timeline,ACTS,DURATION,canReplay,captions,planPhase,BUDGET,wallIndex,wallBlocks,WALL_PULL}=await import(root+'replay.js');
const ok=m=>console.log('ok '+m);

// a point d metres in front of the camera of frame k along its optical axis (OpenCV z forward; q: camera -> project)
const ahead=(fr,d)=>new THREE.Vector3(0,0,d).applyQuaternion(new THREE.Quaternion().fromArray(fr.q)).add(new THREE.Vector3(...fr.p)).toArray();
function common(points,track,duration,name){
  const t=revealTimes(points,track,{duration});
  assert.equal(t.length,points.length,`${name}: одно время на точку`);
  for(const v of t)assert.ok(v>=0&&v<=1&&Number.isFinite(v),`${name}: время вне [0,1]: ${v}`);
  const {sorted}=revealOrder(t);let prev=-1;
  for(let i=0;i<=200;i++){const n=countUpTo(sorted,i/200),m=t.reduce((s,v)=>s+(v<=i/200),0);assert.equal(n,m,`${name}: счёт появившихся при t=${i/200}`);assert.ok(n>=prev,`${name}: доля появившихся убывает при t=${i/200}`);prev=n}
  assert.equal(countUpTo(sorted,1),points.length,`${name}: при t=1 появились не все`);
  assert.deepEqual(revealTimes(points,track,{duration}),t,`${name}: повторный вызов дал другое`);
  return t;
}

// 1. synthetic: the camera stands at the origin looking along +z for t 0..5, then turns round (looks along -z) for t 6..10
{
  const I={width:640,height:480,fx:500,fy:500,cx:320,cy:240};
  const frames=Array.from({length:11},(_,k)=>({t:k,p:[0,1,0],q:k<=5?[0,0,0,1]:[0,1,0,0]}));const track={intrinsics:I,frames};
  const behind=[0,1,-1],front=[0,1,1],far=[0,1,40],side=[30,1,0];
  const pts=[behind,front,far,side,...frames.map(f=>ahead(f,1))];
  const t=common(pts,track,10,'синтетика');
  assert.ok(t[0]>0,`точка за спиной первой камеры появилась при t=0`);assert.ok(Math.abs(t[0]-.6)<1e-6,'за спиной: появляется, когда камера развернулась (кадр 6)');
  assert.equal(t[1],0,'точка перед первой камерой: при t=0');
  assert.equal(t[2],0,'дальше дальности, ни разу не видна: время ближайшей камеры (все камеры в одной точке -> первая)');
  frames.forEach((f,k)=>assert.ok(t[4+k]<=f.t/10+1e-6,`точка в метре перед камерой кадра ${k}: ${t[4+k]} > ${f.t/10}`));
  ok(`синтетика: за спиной первой камеры ${t[0]} (> 0), перед ней 0, в метре перед кадром k — не позже k; монотонность, 100 % при t=1, повтор тот же`);
}

// 2. the real project
const zip=process.argv[2]||`${process.env.RES_IN||'../res_in'}/creek-beach-q.zip`;
const p=JSON.parse(execFileSync('python3',['-c','import sys,zipfile;sys.stdout.write(zipfile.ZipFile(sys.argv[1]).read("project.json").decode())',zip],{maxBuffer:1<<30}).toString());
{
  const track=p.cameraTrack,dur=p.demoVideo.durationSec,f=track.frames;
  assert.ok(canReplay(p),'creek-beach-q: canReplay ложно');
  assert.equal(f.length,603);assert.equal(p.pointCloud.length,60000);
  const t0=Date.now(),t=common(p.pointCloud,track,dur,'creek-beach-q'),ms=Date.now()-t0;
  const ks=[0,1,57,150,301,450,602],probe=ks.map(k=>ahead(f[k],1)),tp=revealTimes(probe,track,{duration:dur});
  ks.forEach((k,j)=>assert.ok(tp[j]<=f[k].t/dur+1e-6,`creek-beach-q: точка в метре перед кадром ${k}: ${tp[j]} > ${f[k].t/dur}`));
  const {sorted}=revealOrder(t),half=countUpTo(sorted,.5),first=countUpTo(sorted,0);
  assert.ok(first<p.pointCloud.length*.5,`при t=0 видна уже половина облака: ${first}`);
  const t0b=Date.now(),tb=revealTimes(p.pointCloud,track,{duration:dur,budget:Infinity}),msb=Date.now()-t0b;
  assert.ok(60000*603<=BUDGET,'creek-beach-q выше бюджета');assert.deepEqual(tb,t,'creek-beach-q: с бюджетом и без шага времена разные');
  ok(`бюджет ${BUDGET.toExponential(1)}: creek-beach-q (60000 × 603) без шага — времена побитно те же, что при бюджете ∞ (${msb} мс)`);
  ok(`creek-beach-q: 60000 точек, 603 кадра, времена в [0,1]; при t=0 — ${first}, t=0.5 — ${half}, t=1 — 60000; в метре перед кадрами ${ks.join(',')} — не позже кадра; два прогона равны (${ms} мс на два вызова и проверки)`);
  const c=captions(p,12345);
  assert.equal(c[1],'Загружаем видео · 0:57 · 603 кадра');assert.match(c[2],/^Выделяем 3D: позы камеры и точки сцены · 12.345 точек$/u);assert.match(c[3],/^Строим план: стены, проёмы, мебель · 4 помещения · \d+ м²$/);
  ok(`подписи: «${c[1]}» · «${c[2]}» · «${c[3]}»`);
  const bare=structuredClone({...p,pointCloud:p.pointCloud.slice(0,10)});assert.ok(!canReplay(bare),'облако из 10 точек: повтор не нужен');
  assert.ok(!canReplay({...p,cameraTrack:undefined})&&!canReplay({...p,demoVideo:undefined}),'без трека или видео canReplay истинно');
  ok('canReplay: есть у creek-beach-q; нет без трека, без видео, с облаком < 1000 точек');
}

// 2b. a big cloud on a long track: above the budget the frames go with a step, the count stays within a few seconds
{
  const I={width:640,height:480,fx:500,fy:500,cx:320,cy:240},N=400000,F=3000;
  const frames=Array.from({length:F},(_,k)=>({t:k/30,p:[Math.cos(k/F*6.28)*3,1.4,Math.sin(k/F*6.28)*3],q:[0,Math.sin(k/F*3.14),0,Math.cos(k/F*3.14)]}));
  const pts=new Float64Array(N*3);for(let i=0;i<N;i++){pts[3*i]=Math.sin(i*12.9898)*5;pts[3*i+1]=(i%300)/100;pts[3*i+2]=Math.cos(i*78.233)*5}
  const t0=Date.now(),t=revealTimes(pts,{intrinsics:I,frames},{duration:F/30}),ms=Date.now()-t0;
  assert.equal(t.length,N);for(let i=0;i<N;i+=997)assert.ok(t[i]>=0&&t[i]<=1,`большое облако: время вне [0,1]: ${t[i]}`);
  assert.ok(ms<6000,`большое облако ${N} × ${F}: счёт ${ms} мс (> 6 с)`);
  ok(`большое облако ${N} точек × ${F} кадров (${(N*F).toExponential(1)} > бюджета): шаг ${Math.ceil(N*F/BUDGET)} кадров, счёт ${ms} мс`);
}

// 2c. walls as a screen: a wall between the camera and the point hides it, its opening does not, a point on the wall stays visible
{
  const W=wallIndex([{id:'w',a:[5,-1],b:[5,1]}],[]),Wo=wallIndex([{id:'w',a:[5,-1],b:[5,1]}],[{wallId:'w',a:[5,-.3],b:[5,.3]}]);
  assert.ok(wallBlocks(0,0,10,0,W),'стена между камерой и точкой не заслонила');assert.ok(!wallBlocks(0,0,10,0,Wo),'проём заслонил');
  assert.ok(!wallBlocks(0,0,5+WALL_PULL*.5,0,W),'точка на стене (в пределах допуска) не видна');assert.ok(!wallBlocks(0,0,4,0,W)&&!wallBlocks(0,0,10,3,W),'точка перед стеной или мимо неё заслонена');
  const I={width:640,height:480,fx:500,fy:500,cx:320,cy:240},track={intrinsics:I,frames:[{t:0,p:[0,1,0],q:[0,0,0,1]},{t:1,p:[0,1,0],q:[0,0,0,1]}]};
  const sw=wallIndex([{id:'w',a:[-1,1],b:[1,1]}],[]),t=revealTimes([[0,1,1.5],[0,1,.5]],track,{duration:1,walls:sw});
  assert.ok(t[1]===0&&revealTimes([[0,1,1.5]],track,{duration:1})[0]===0,'без стен точка за ней видна сразу');
  ok(`стены-заслон: стена заслоняет, проём — нет, точка на стене (допуск ${WALL_PULL * 100} см) видна; revealTimes с полем walls`);
}

// 3. the acts
{
  assert.equal(ACTS.map(a=>a.title).join('|'),'Видео|3D-информация|План');
  // a run and a hold after every act (Bulat 17.11): 2.5+1.2, 5+2.8, 4.5+2 = 18 s
  assert.equal(ACTS.reduce((s,a)=>s+a.sec+a.hold,0),DURATION);assert.ok(DURATION>=15&&DURATION<=21,`длительность ${DURATION} с вне 15–21`);
  const r1=ACTS[0].sec,b1=r1+ACTS[0].hold,r2=b1+ACTS[1].sec,b2=r2+ACTS[1].hold,r3=b2+ACTS[2].sec,T=x=>{const v=timeline(x);return v.act+v.phase[0]};
  assert.deepEqual([0,r1-1e-3,r1,b1-1e-3,b1,r2-1e-3,r2,b2-1e-3,b2,r3-1e-3,r3,DURATION-1e-3].map(T),['1r','1r','1h','1h','2r','2r','2h','2h','3r','3r','3h','3h']);
  assert.ok(!timeline(DURATION-1e-3).done&&timeline(DURATION).done&&timeline(DURATION+5).done,'конец повтора');
  assert.ok(Math.abs(timeline(b1+ACTS[1].sec/2).a-.5)<1e-9&&timeline(r2+.1).a===1,'доля хода акта; в паузе ход полный');
  const e=planPhase(1),s=planPhase(0);assert.ok(e.walls===1&&e.furniture===1&&e.fade===0&&e.camera===1&&s.walls===0&&s.fade===1&&s.camera===0,'акт 3: начало и конец');
  ok(`акты: ${ACTS.map(a=>`${a.title} ${a.sec} с + пауза ${a.hold} с`).join(', ')} = ${DURATION} с`);
}
// 4. RoomScene's replay interface on creek-beach-q (the scene built in node, stubs as in tests/test_passage_leaf.mjs)
{
  const {RoomScene}=await import(root+'scene.js'),{trackCamera,trackPose}=await import(root+'camview.js'),{COLORS}=await import(root+'replay.js');
  const rs=Object.create(RoomScene.prototype),before=JSON.stringify(p);
  Object.assign(rs,{scene:new THREE.Scene(),content:new THREE.Group(),renderer:{shadowMap:{},getSize:v=>v.set(1200,800)},sun:new THREE.DirectionalLight(),cb:{onAssetError(){}},camera:new THREE.PerspectiveCamera(),
    controls:{target:new THREE.Vector3(4,0,3),enabled:true,update(){}},el:{clientWidth:1200,clientHeight:800,dispatchEvent(){}},mode:'3d',cutaway:true,showLabels:true,showDimensions:true,catalog:[],project:p});
  rs.scene.add(rs.content);rs.camera.position.set(9,8,7);rs.rebuild();
  const snap=()=>{const o=[];rs.scene.traverse(m=>o.push([m.uuid,m.visible,...m.position.toArray(),...m.scale.toArray(),...m.quaternion.toArray()].join(' ')));return [o.join('\n'),rs.camera.position.toArray().join(),rs.controls.target.toArray().join(),rs.controls.enabled].join('\n')};
  const s0=snap(),track=p.cameraTrack,dur=p.demoVideo.durationSec,{order,sorted}=revealOrder(revealTimes(p.pointCloud,track,{duration:dur}));
  const positions=new Float32Array(order.length*3);order.forEach((i,k)=>positions.set(p.pointCloud[i],3*k));
  rs.replayBegin({positions,track,place:(t,c)=>trackCamera(track,t,c),colors:COLORS});
  assert.ok(rs.replaying&&rs.replayCount()>0,'replayBegin: нет объектов повтора');
  assert.ok(!rs.architecture.visible&&!rs.furniture.visible&&!rs.cloud.visible&&!rs.labels.visible,'акт 1: стены, мебель, облако или подписи видны');
  assert.ok(!rs.controls.enabled,'во время повтора вид не управляется мышью');
  const home=rs.replayHome();assert.deepEqual(home,{position:[9,8,7],target:[4,0,3]},'replayHome: не камера редактора');
  const vt=dur*.4,frac=.4,n=countUpTo(sorted,frac),r2=rs.replaySet({act:2,revealed:n,fresh:countUpTo(sorted,frac-.06),cloudOpacity:1,frustumT:vt,walls:0,floors:0,furniture:0,fade:1,camera:0});
  const pose=trackPose(track,vt).p,gap=Math.hypot(...r2.frustum.map((v,i)=>v-pose[i]));
  assert.ok(gap<1e-6,`акт 2: фрустум не в позе трека: ${gap} м`);assert.ok(!rs.architecture.visible,'акт 2: стены видны');
  const r3=rs.replaySet({act:3,revealed:60000,fresh:60000,cloudOpacity:.5,frustumT:dur,walls:.5,floors:.5,furniture:.2,fade:.5,camera:.5});
  assert.ok(r3.walls>0&&r3.walls<1,`акт 3: wallsProgress ${r3.walls}`);assert.ok(rs.architecture.visible,'акт 3: стен не видно');
  const grown=rs.architecture.children.filter(m=>m.userData.wallId&&m.visible).map(m=>m.scale.y);
  assert.ok(grown.some(v=>v<1)&&grown.some(v=>v===1),'акт 3: стены не растут по очереди');
  const path=rs._replay.path,plane=rs._replay.frustum.children[1];
  assert.ok(path.isLine2&&path.material.linewidth===3&&!path.material.worldUnits,`путь не Line2 шириной 3 px: ${path.type} ${path.material.linewidth}`);
  plane.geometry.computeBoundingBox();const depth=-plane.geometry.boundingBox.min.z;
  assert.ok(Math.abs(depth-1)<1e-6&&plane.material.opacity>0&&plane.material.color.getHexString()==='2fbead',`фрустум: глубина ${depth}, заливка ${plane.material.color.getHexString()}`);
  rs.replayEnd();assert.equal(rs.replayHome(),null,'replayHome после конца не null');
  assert.equal(rs.replayCount(),0,'после replayEnd остались объекты повтора');
  rs.applyLayers();assert.equal(snap(),s0,'replayEnd: сцена не та, что до повтора');
  assert.equal(JSON.stringify(p),before,'повтор изменил project');
  rs.replayBegin({positions,track,place:(t,c)=>trackCamera(track,t,c),colors:COLORS});rs.replaySet({act:3,revealed:10,fresh:0,cloudOpacity:1,frustumT:1,walls:.3,floors:0,furniture:0,fade:1,camera:.3});
  rs.rebuild();assert.ok(!rs.replaying&&rs.replayCount()===0,'пересборка сцены во время повтора его не закончила');
  assert.equal(rs.replaySet({act:3,revealed:0,fresh:0,cloudOpacity:0,frustumT:null,walls:0,floors:0,furniture:0,fade:0,camera:0}),null);
  ok(`RoomScene: replayBegin/replaySet/replayEnd — акт 1 пуст, фрустум в позе трека (${gap.toExponential(1)} м), стены растут по очереди (${r3.walls.toFixed(2)}), конец = сцена до повтора, project не тронут, пересборка заканчивает повтор`);
}
console.log('REPLAY MATH OK');
