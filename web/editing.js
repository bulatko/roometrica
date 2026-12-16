// Placement rules shared by numeric edits, mounting, duplication and dragging.
// Coordinates follow Three.js Y rotation; position is the bottom centre.
const EPS=1e-7;
// A wall-mounted item dragged along its wall goes to another wall only when the pointer is nearer to that one by this much (m).
export const WALL_SWITCH=.3;
const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function supportKind(o,catalog){return o.kind||catalog.find(c=>c.id===o.catalogId)?.kind}
function usableSupport(o,catalog){return o.mount==='floor'&&['cabinet','desk','diningTable','coffeeTable','custom'].includes(supportKind(o,catalog))}
function supportFit(o,parent){
 const angle=(o.rotation||0)-(parent.rotation||0),c=Math.abs(Math.cos(angle)),s=Math.abs(Math.sin(angle));
 return [parent.size[0]/2-(c*o.size[0]+s*o.size[2])/2,parent.size[2]/2-(s*o.size[0]+c*o.size[2])/2];
}
export function normalizePlacement(project,o,catalog=[]){
 const same=x=>(x.level??null)===(o.level??null);  // levels (Э1): supports and walls of its own level only; single-level projects have no level at all
 if(!o.position?.every(Number.isFinite)||!o.size?.every(v=>Number.isFinite(v)&&v>0&&v<=30)||!Number.isFinite(o.rotation??0))throw new Error('Проверьте координаты, поворот и размеры предмета.');
 if(o.position.some(v=>Math.abs(v)>1000))throw new Error('Координаты должны быть в пределах ±1000 м.');
 const original=JSON.stringify([o.position,o.rotation,o.supportId,o.wallId]);
 if(o.mount==='floor'){o.position[1]=o.keepHeight===true?Math.min(10,Math.max(0,o.position[1])):0;delete o.supportId;delete o.wallId;}  // keepHeight: a lamp, a shelf thing — it keeps its height (0…10 m)
 else if(o.mount==='surface'){
  delete o.wallId;
  let parent=project.objects.find(p=>p.id===o.supportId&&p.id!==o.id&&same(p));
  if(o.supportId&&!parent)throw new Error('Опора отсутствует. Выберите другую поверхность или размещение на полу.');
  if(!parent){
   const candidates=project.objects.filter(p=>p.id!==o.id&&same(p)&&usableSupport(p,catalog));
   candidates.sort((a,b)=>distance([o.position[0],o.position[2]],[a.position[0],a.position[2]])-distance([o.position[0],o.position[2]],[b.position[0],b.position[2]]));
   parent=candidates.find(p=>{const trial={...o,rotation:p.rotation||0};return supportFit(trial,p).every(v=>v>=-EPS)});
   if(parent)o.rotation=parent.rotation||0;
  }
  if(!parent||!usableSupport(parent,catalog))throw new Error('Нет подходящей опоры. Сначала добавьте тумбу или стол подходящего размера.');
  const [mx,mz]=supportFit(o,parent);
  if(mx<-EPS||mz<-EPS)throw new Error('Предмет не помещается целиком на опоре. Увеличьте опору или уменьшите предмет.');
  const r=parent.rotation||0,c=Math.cos(r),s=Math.sin(r),dx=o.position[0]-parent.position[0],dz=o.position[2]-parent.position[2];
  const x=clamp(dx*c-dz*s,-Math.max(0,mx),Math.max(0,mx)),z=clamp(dx*s+dz*c,-Math.max(0,mz),Math.max(0,mz));
  o.position=[parent.position[0]+x*c+z*s,parent.position[1]+parent.size[1],parent.position[2]-x*s+z*c];o.supportId=parent.id;
 }else if(o.mount==='wall'){
  delete o.supportId;
  // The item keeps its own wall (wallId) unless another wall that fits it is nearer by WALL_SWITCH,
  // and keeps its side unless its centre went past the wall line further than its depth.
  let best,own;
  for(const w of project.walls){if(!same(w))continue;
   const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],length=Math.hypot(dx,dz);
   if(!(length>EPS)||length+EPS<o.size[0]||w.height+EPS<o.size[1])continue;
   const ux=dx/length,uz=dz/length,along=clamp((o.position[0]-w.a[0])*ux+(o.position[2]-w.a[1])*uz,o.size[0]/2,length-o.size[0]/2);
   const px=w.a[0]+along*ux,pz=w.a[1]+along*uz,dist=Math.hypot(o.position[0]-px,o.position[2]-pz),c={w,ux,uz,px,pz,dist};
   if(!best||dist<best.dist)best=c;
   if(w.id===o.wallId)own=c;
  }
  if(!best)throw new Error('Нет стены, на которой предмет помещается по ширине и высоте.');
  const chosen=own&&best.dist>own.dist-WALL_SWITCH?own:best,{w,ux,uz,px,pz}=chosen;
  const s=(o.position[0]-px)*(-uz)+(o.position[2]-pz)*ux;let side=s>=0?1:-1;
  if(chosen===own){const r=o.rotation||0,kept=Math.sin(r)*(-uz)+Math.cos(r)*ux>=0?1:-1;if(-s*kept<=o.size[2]+EPS)side=kept}
  const offset=w.thickness/2+o.size[2]/2;
  o.position=[px-uz*offset*side,clamp(o.position[1],0,Math.max(0,w.height-o.size[1])),pz+ux*offset*side];o.rotation=-Math.atan2(uz,ux)+(side<0?Math.PI:0);o.wallId=w.id;
 }else throw new Error('Неизвестный способ размещения.');
 return original!==JSON.stringify([o.position,o.rotation,o.supportId,o.wallId]);
}
// A wall-mounted item follows its own wall when the wall is edited: the same distance along it from the end that stayed
// (from a; from b when only a moved), the same side, flush with the new face; normalizePlacement then clamps it between the ends.
function followWall(o,old,oldWall,w){
 const ox=oldWall.b[0]-oldWall.a[0],oz=oldWall.b[1]-oldWall.a[1],ol=Math.hypot(ox,oz),nx=w.b[0]-w.a[0],nz=w.b[1]-w.a[1],nl=Math.hypot(nx,nz);if(ol<EPS||nl<EPS)return;
 const p=old.position,s=((p[0]-oldWall.a[0])*ox+(p[2]-oldWall.a[1])*oz)/ol,r=old.rotation||0,side=Math.sin(r)*(-oz)+Math.cos(r)*ox>=0?1:-1;
 const along=distance(w.a,oldWall.a)>EPS&&distance(w.b,oldWall.b)<=EPS?nl-(ol-s):s,ux=nx/nl,uz=nz/nl,offset=w.thickness/2+o.size[2]/2;
 o.position=[w.a[0]+ux*along-uz*offset*side,p[1],w.a[1]+uz*along+ux*offset*side];o.rotation=-Math.atan2(uz,ux)+(side<0?Math.PI:0);
}
// notes: messages for the user (a wall-mounted item put on the floor because no wall fits it any more).
export function normalizeEdits(project,before,ids,catalog=[],wallsChanged=false,notes=[]){
 const oldById=new Map(before.objects.map(o=>[o.id,o])),pending=new Set(ids),done=new Set(),orphans=new Set();let adjusted=false;
 if(wallsChanged)for(const o of project.objects)if(o.mount==='wall'){
  pending.add(o.id);
  const old=oldById.get(o.id),oldWall=(before.walls||[]).find(w=>w.id===o.wallId),w=project.walls.find(w=>w.id===o.wallId);
  if(old&&oldWall&&w&&(distance(w.a,oldWall.a)>EPS||distance(w.b,oldWall.b)>EPS))followWall(o,old,oldWall,w);
  if(!w)orphans.add(o.id);
 }
 function visit(id){
  if(done.has(id))return;
  const o=project.objects.find(o=>o.id===id);if(!o)return;
  done.add(id);
  try{adjusted=normalizePlacement(project,o,catalog)||adjusted}
  catch(e){if(!wallsChanged||o.mount!=='wall')throw e;o.mount='floor';o.position[1]=0;delete o.wallId;adjusted=true;notes.push(`«${o.name||'Предмет'}» перенесён на пол: ${orphans.has(o.id)?'его стены больше нет, а ':''}на других стенах он не помещается.`)}
  const old=oldById.get(id);
  for(const child of project.objects.filter(c=>c.supportId===id)){
   const oldChild=oldById.get(child.id);
   if(old&&oldChild){const r=(o.rotation||0)-(old.rotation||0),c=Math.cos(r),s=Math.sin(r),dx=oldChild.position[0]-old.position[0],dz=oldChild.position[2]-old.position[2];child.position=[o.position[0]+c*dx+s*dz,o.position[1]+o.size[1],o.position[2]-s*dx+c*dz];child.rotation=(oldChild.rotation||0)+r;}
   visit(child.id);
  }
 }
 for(const id of pending)visit(id);
 return adjusted;
}
export function resizeWall(project,wall,length){
 const prior=structuredClone(project.walls),old=[...wall.b],dx=wall.b[0]-wall.a[0],dz=wall.b[1]-wall.a[1],len=Math.hypot(dx,dz);
 if(len<EPS)throw new Error('Нельзя изменить длину стены с совпадающими концами.');
 const next=[wall.a[0]+dx*length/len,wall.a[1]+dz*length/len],delta=[next[0]-old[0],next[1]-old[1]];
 const move=p=>[p[0]+delta[0],p[1]+delta[1]];
 // Preserve small raster-recognition offsets. Only connect nonparallel endpoint
 // junctions; nearby parallel faces of a thick wall must remain separate.
 for(const w of project.walls){if(w.id===wall.id)continue;const wx=w.b[0]-w.a[0],wz=w.b[1]-w.a[1],wl=Math.hypot(wx,wz);const nonparallel=wl>EPS&&Math.abs((dx*wx+dz*wz)/(len*wl))<.3;const tolerance=Math.min(.16,(wall.thickness+w.thickness)/2+.015);for(const key of ['a','b'])if(distance(w[key],old)<.001||(nonparallel&&distance(w[key],old)<=tolerance))w[key]=move(w[key]);}
 for(const room of project.rooms){const polygon=room.polygon;room.polygon=polygon.map((v,i)=>{const close=distance(v,old),parallel=[polygon[(i+1)%polygon.length],polygon[(i+polygon.length-1)%polygon.length]].some(n=>{const vx=n[0]-v[0],vz=n[1]-v[1],vl=Math.hypot(vx,vz);return vl>EPS&&Math.abs((dx*vx+dz*vz)/(len*vl))>.98});return close<.001||(parallel&&close<=Math.min(.16,wall.thickness+.015))?move(v):v;});}
 wall.b=next;
 // A partition can end on the middle of an adjacent wall. Remember its old
 // segment parameter and carry that junction with the deformed segment.
 const anchors=[];
 for(const target of prior){if(target.id===wall.id)continue;const tx=target.b[0]-target.a[0],tz=target.b[1]-target.a[1],tl=Math.hypot(tx,tz);for(const key of ['a','b']){let best;for(const anchor of prior){if(anchor.id===target.id)continue;const ax=anchor.b[0]-anchor.a[0],az=anchor.b[1]-anchor.a[1],al=Math.hypot(ax,az);if(al<EPS||tl<EPS||Math.abs((tx*ax+tz*az)/(tl*al))>.3)continue;const p=target[key],t=((p[0]-anchor.a[0])*ax+(p[1]-anchor.a[1])*az)/(al*al),gap=Math.abs((p[0]-anchor.a[0])*az-(p[1]-anchor.a[1])*ax)/al;if(t<=.001||t>=.999||gap>Math.min(.08,(target.thickness+anchor.thickness)/2))continue;if(!best||gap<best.gap)best={target:target.id,key,anchor:anchor.id,t,gap,point:p};}if(best)anchors.push(best);}}
 for(let pass=0;pass<project.walls.length;pass++){let moved=false;for(const link of anchors){const anchor=project.walls.find(w=>w.id===link.anchor),original=prior.find(w=>w.id===link.anchor),target=project.walls.find(w=>w.id===link.target),t=link.t,p=[link.point[0]+(1-t)*(anchor.a[0]-original.a[0])+t*(anchor.b[0]-original.b[0]),link.point[1]+(1-t)*(anchor.a[1]-original.a[1])+t*(anchor.b[1]-original.b[1])];if(distance(target[link.key],p)>EPS){target[link.key]=p;moved=true;}}if(!moved)break;}
 // Room polygons may explicitly include those T-junction vertices too.
 for(const room of project.rooms)room.polygon=room.polygon.map(p=>{for(const original of prior){const current=project.walls.find(w=>w.id===original.id);for(const key of ['a','b'])if(distance(p,original[key])<.001&&distance(current[key],original[key])>EPS)return [...current[key]];}return p;});
 for(const opening of project.openings||[]){const w=project.walls.find(w=>w.id===opening.wallId),oldWall=prior.find(w=>w.id===opening.wallId);if(!w||!oldWall)continue;const vx=oldWall.b[0]-oldWall.a[0],vz=oldWall.b[1]-oldWall.a[1],den=vx*vx+vz*vz;if(den<EPS)continue;for(const key of ['a','b']){const p=opening[key];if(!p)continue;const t=((p[0]-oldWall.a[0])*vx+(p[1]-oldWall.a[1])*vz)/den;opening[key]=[p[0]+(1-t)*(w.a[0]-oldWall.a[0])+t*(w.b[0]-oldWall.b[0]),p[1]+(1-t)*(w.a[1]-oldWall.a[1])+t*(w.b[1]-oldWall.b[1])];}}
}
// Plan edits of walls (2D): move a wall along its normal, drag a corner, delete, add. Junctions follow:
// an endpoint of another wall meets this one when it coincides, or when the walls are not parallel and it lies within their joint thickness.
const joined=(w,v)=>{const wx=w.b[0]-w.a[0],wz=w.b[1]-w.a[1],vx=v.b[0]-v.a[0],vz=v.b[1]-v.a[1],wl=Math.hypot(wx,wz),vl=Math.hypot(vx,vz);return {nonparallel:wl>EPS&&vl>EPS&&Math.abs((wx*vx+wz*vz)/(wl*vl))<.3,tolerance:Math.min(.16,(w.thickness+v.thickness)/2+.015)}};
export function corner(project,wall,key){const p=wall[key],out=[{wall,key}];for(const w of project.walls){if(w===wall)continue;const j=joined(wall,w);for(const k of ['a','b'])if(distance(w[k],p)<.001||(j.nonparallel&&distance(w[k],p)<=j.tolerance))out.push({wall:w,key:k})}return out}
// After wall endpoints moved: room vertices at a moved endpoint move with it; openings keep their place on their wall.
function carry(project,prior){
 const moves=[];for(const old of prior){const w=project.walls.find(w=>w.id===old.id);if(!w)continue;for(const k of ['a','b'])if(distance(w[k],old[k])>EPS)moves.push({from:old[k],delta:[w[k][0]-old[k][0],w[k][1]-old[k][1]],tolerance:Math.min(.16,w.thickness+.015)})}
 if(!moves.length)return;
 for(const room of project.rooms)room.polygon=room.polygon.map(v=>{let best=null;for(const m of moves){const d=distance(v,m.from);if(d<=m.tolerance&&(!best||d<best.d))best={d,m}}return best?[v[0]+best.m.delta[0],v[1]+best.m.delta[1]]:v});
 for(const opening of project.openings||[]){const w=project.walls.find(w=>w.id===opening.wallId),old=prior.find(w=>w.id===opening.wallId);if(!w||!old)continue;const ox=old.b[0]-old.a[0],oz=old.b[1]-old.a[1],ol=Math.hypot(ox,oz),nx=w.b[0]-w.a[0],nz=w.b[1]-w.a[1],nl=Math.hypot(nx,nz);if(ol<EPS||nl<EPS)continue;
  // distance along the wall from its fixed end is kept (a door does not slide when the far corner moves); the side offset is kept too
  const fixedB=distance(w.a,old.a)>EPS&&distance(w.b,old.b)<=EPS;for(const k of ['a','b']){const p=opening[k];if(!p)continue;const s=((p[0]-old.a[0])*ox+(p[1]-old.a[1])*oz)/ol,side=((p[1]-old.a[1])*ox-(p[0]-old.a[0])*oz)/ol,along=fixedB?nl-(ol-s):s;opening[k]=[w.a[0]+(nx*along-nz*side)/nl,w.a[1]+(nz*along+nx*side)/nl]}}
}
// T-junctions: a partition ending on the middle of a wall. From video the end sits about a wall thickness off the wall line
// (881309: 12.4 and 14.5 cm with 12 cm walls), so: not parallel, gap <= min(20 cm, thickness + 3 cm), projection inside the wall >= 17 cm from its ends.
// The end keeps its place along the wall (parameter t) and its gap; walls meeting at that end move with it.
export function tees(project,walls,skip=[]){const out=[],taken=new Set(skip.map(s=>s.wall.id+s.key));for(const v of walls){const vx=v.b[0]-v.a[0],vz=v.b[1]-v.a[1],vl=Math.hypot(vx,vz);if(vl<EPS)continue;for(const w of project.walls){if(walls.includes(w))continue;const j=joined(v,w);if(!j.nonparallel)continue;for(const key of ['a','b']){if(taken.has(w.id+key))continue;const p=w[key],s=((p[0]-v.a[0])*vx+(p[1]-v.a[1])*vz)/vl,gap=((p[1]-v.a[1])*vx-(p[0]-v.a[0])*vz)/vl;if(s<.17||s>vl-.17||Math.abs(gap)>Math.min(.2,v.thickness+.03))continue;const members=corner(project,w,key).filter(m=>!walls.includes(m.wall)&&!taken.has(m.wall.id+m.key));members.forEach(m=>taken.add(m.wall.id+m.key));out.push({wall:v.id,t:s/vl,gap,point:[...p],members})}}}return out}
function followTees(project,links){for(const l of links){const v=project.walls.find(w=>w.id===l.wall),vx=v.b[0]-v.a[0],vz=v.b[1]-v.a[1],vl=Math.hypot(vx,vz);if(vl<EPS)continue;const q=[v.a[0]+vx*l.t-vz/vl*l.gap,v.a[1]+vz*l.t+vx/vl*l.gap],d=[q[0]-l.point[0],q[1]-l.point[1]];for(const m of l.members)m.wall[m.key]=[m.wall[m.key][0]+d[0],m.wall[m.key][1]+d[1]]}}
const lineHit=(p,d,q,e)=>{const den=d[0]*e[1]-d[1]*e[0];if(Math.abs(den)<EPS)return null;const t=((q[0]-p[0])*e[1]-(q[1]-p[1])*e[0])/den;return [p[0]+d[0]*t,p[1]+d[1]*t]};
export function moveWall(project,wall,offset){
 const dx=wall.b[0]-wall.a[0],dz=wall.b[1]-wall.a[1],len=Math.hypot(dx,dz);if(len<EPS)throw new Error('Стена нулевой длины.');
 const prior=structuredClone(project.walls),n=[-dz/len,dx/len],delta=[n[0]*offset,n[1]*offset],ends=['a','b'].map(k=>corner(project,wall,k).slice(1));
 const links=tees(project,[wall],[{wall,key:'a'},{wall,key:'b'},...ends.flat()]);
 wall.a=[wall.a[0]+delta[0],wall.a[1]+delta[1]];wall.b=[wall.b[0]+delta[0],wall.b[1]+delta[1]];
 // a wall meeting this one at an angle keeps its direction and stretches to the moved line (its small gap to the line is kept); a near-parallel one is shifted
 for(const {wall:w,key} of ends.flat()){const other=key==='a'?'b':'a',u=[w[key][0]-w[other][0],w[key][1]-w[other][1]],ul=Math.hypot(...u),along=ul>EPS?(u[0]*n[0]+u[1]*n[1])/ul:0;w[key]=Math.abs(along)>.3?[w[key][0]+u[0]/ul*offset/along,w[key][1]+u[1]/ul*offset/along]:[w[key][0]+delta[0],w[key][1]+delta[1]]}
 followTees(project,links);carry(project,prior);checkWalls(project);
}
export function moveCorner(project,wall,key,delta){
 const prior=structuredClone(project.walls),members=corner(project,wall,key),links=tees(project,members.map(m=>m.wall),members);for(const {wall:w,key:k} of members)w[k]=[w[k][0]+delta[0],w[k][1]+delta[1]];
 followTees(project,links);carry(project,prior);checkWalls(project);
}
export function deleteWall(project,id){project.walls=project.walls.filter(w=>w.id!==id);project.openings=(project.openings||[]).filter(o=>o.wallId!==id)}
export function addWall(project,a,b){
 if(distance(a,b)<.1)throw new Error('Стена короче 10 см не добавляется.');
 const median=key=>{const v=project.walls.map(w=>w[key]).filter(Number.isFinite).sort((x,y)=>x-y);return v.length?v[v.length>>1]:null};
 let i=project.walls.length+1;const ids=new Set([...project.walls,...project.rooms,...project.objects].map(o=>o.id));while(ids.has('w'+i))i++;
 const wall={id:'w'+i,a:[...a],b:[...b],height:median('height')||project.ceilingHeight||2.7,thickness:median('thickness')||.12};project.walls.push(wall);return wall;
}
// A plan point snaps to the nearest wall endpoint within radius (not those in skip), else to a 1 cm grid.
export function snapPoint(project,p,radius=.15,skip=[]){let best=null;for(const w of project.walls)for(const k of ['a','b']){if(skip.some(s=>s.wall===w&&s.key===k))continue;const d=distance(w[k],p);if(d<=radius&&(!best||d<best.d))best={d,p:w[k]}}return best?[...best.p]:p.map(v=>Math.round(v*100)/100)}
// Snapping while editing walls in 2D (Bulat 12.11: «выравнивание по стенам» and «угол 0/45/90°"; no grid with a step, no axes).
// Priority: a wall end within radius (as snapPoint) > alignment / angle > the 1 cm grid. The alignment threshold is in screen
// pixels (metresPerPx of the 2D view), so it behaves the same at any zoom. enabled=false (switch «Привязка») or alt (Alt held
// during the drag) leave only snapPoint. skip: {wall,key} that are not references (the dragged corner and the ends of its wall).
// -> {p, guides:[{from,to}], snap:{end,x,z,angle}}: guides are dashed lines from the reference to the point.
export const SNAP={thresholdPx:8,angleDeg:5};
const grid=v=>Math.round(v*100)/100;
function references(project,skip){const out=[];for(const w of project.walls)for(const k of ['a','b']){if(skip.some(s=>(s.wall===w||s.wall?.id===w.id)&&s.key===k))continue;if(w[k].every(Number.isFinite))out.push(w[k])}return out}
function nearestRef(refs,i,v,tol){let best=null;for(const r of refs){const d=Math.abs(r[i]-v);if(d<=tol&&(!best||d<best.d))best={d,r}}return best?.r||null}
export function snapAngle(from,p,deg=SNAP.angleDeg){
 const vx=p[0]-from[0],vz=p[1]-from[1],len=Math.hypot(vx,vz);if(!(len>EPS))return null;
 const ang=Math.atan2(vz,vx),k=Math.round(ang/(Math.PI/4)),off=Math.abs(ang-k*Math.PI/4);if(off>deg*Math.PI/180+1e-12)return null;
 const q=((k%8)+8)%8,r=Math.SQRT1_2,dir=[[1,0],[r,r],[0,1],[-r,r],[-1,0],[-r,-r],[0,-1],[r,-r]][q];return {dir,deg:q*45,len:vx*dir[0]+vz*dir[1]}
}
export function snapEdit(project,p,{from=null,skip=[],radius=.15,metresPerPx=.01,thresholdPx=SNAP.thresholdPx,angleDeg=SNAP.angleDeg,enabled=true,alt=false}={}){
 let end=null;for(const w of project.walls)for(const k of ['a','b']){if(skip.some(s=>(s.wall===w||s.wall?.id===w.id)&&s.key===k))continue;const d=distance(w[k],p);if(d<=radius&&(!end||d<end.d))end={d,p:w[k]}}
 if(end)return {p:[...end.p],guides:[],snap:{end:true}};
 if(!enabled||alt)return {p:p.map(grid),guides:[],snap:{}};
 const tol=thresholdPx*metresPerPx,refs=references(project,skip),rx=nearestRef(refs,0,p[0],tol),rz=nearestRef(refs,1,p[1],tol);
 const a=from?snapAngle(from,p,angleDeg):null,guides=[],snap={};let q;
 if(a){
  const [dx,dz]=a.dir;snap.angle=a.deg;
  // the point on the ray where x or z meets a reference (the nearer to the cursor); an axis ray keeps its fixed coordinate exactly
  const hits=[];if(rx&&Math.abs(dx)>EPS)hits.push({t:(rx[0]-from[0])/dx,r:rx,i:0});if(rz&&Math.abs(dz)>EPS)hits.push({t:(rz[1]-from[1])/dz,r:rz,i:1});
  const at=(t,h)=>{const q=[from[0]+dx*t,from[1]+dz*t];if(dx===0)q[0]=from[0];if(dz===0)q[1]=from[1];if(h)q[h.i]=h.r[h.i];return q};
  const h=hits.filter(h=>h.t>EPS).sort((u,v)=>distance(at(u.t,u),p)-distance(at(v.t,v),p))[0];
  if(h){q=at(h.t,h);snap[h.i?'z':'x']=true;guides.push({from:[...h.r],to:[...q]})}
  else if(dx===0||dz===0)q=dx===0?[from[0],grid(p[1])]:[grid(p[0]),from[1]];
  else q=at(a.len);
  guides.push({from:[...from],to:[...q]});
 }else{
  q=[rx?rx[0]:grid(p[0]),rz?rz[1]:grid(p[1])];
  if(rx){snap.x=true;guides.push({from:[...rx],to:[...q]})}
  if(rz){snap.z=true;guides.push({from:[...rz],to:[...q]})}
 }
 return {p:q,guides,snap};
}
// Moving a whole wall along its normal: an axis-aligned wall (within angleDeg) puts its line on the x or z of another wall's end
// (lines of other walls and the continuation of collinear ones). -> {offset, guides}
export function snapWallOffset(project,wall,offset,{metresPerPx=.01,thresholdPx=SNAP.thresholdPx,angleDeg=SNAP.angleDeg,enabled=true,alt=false}={}){
 const dx=wall.b[0]-wall.a[0],dz=wall.b[1]-wall.a[1],len=Math.hypot(dx,dz),n=[-dz/len,dx/len],plain={offset:grid(offset),guides:[]};
 if(!enabled||alt||!(len>EPS))return plain;
 const sin=Math.sin(angleDeg*Math.PI/180),i=Math.abs(dz)/len<=sin?1:Math.abs(dx)/len<=sin?0:-1;if(i<0||Math.abs(n[i])<EPS)return plain;
 const skip=[...corner(project,wall,'a'),...corner(project,wall,'b')],mid=(wall.a[i]+wall.b[i])/2,line=mid+n[i]*offset;
 const r=nearestRef(references(project,skip),i,line,thresholdPx*metresPerPx);if(!r)return plain;
 const off=(r[i]-mid)/n[i],ends=[wall.a,wall.b].map(e=>[e[0]+n[0]*off,e[1]+n[1]*off]);ends.forEach(e=>{e[i]=r[i]});
 const near=ends.sort((u,v)=>distance(u,r)-distance(v,r))[0];
 return {offset:off,guides:[{from:[...r],to:near}],line:r[i],axis:i?'z':'x'};
}
function checkWalls(project){for(const w of project.walls)if(distance(w.a,w.b)<.05)throw new Error('Стена стала короче 5 см — правка отменена.')}
// Doors and windows added in the editor: an opening lies on one wall, inside its ends, not over its other openings.
export const OPENING_DEFAULTS={door:{width:.9,height:2.1,sillHeight:0},window:{width:1.2,height:1.4,sillHeight:.9}};
function wallAxis(w){const dx=w.b[0]-w.a[0],dz=w.b[1]-w.a[1],len=Math.hypot(dx,dz);return {len,ux:dx/len,uz:dz/len}}
function along(w,p){const {ux,uz}=wallAxis(w);return (p[0]-w.a[0])*ux+(p[1]-w.a[1])*uz}
function onWall(w,u){const {ux,uz}=wallAxis(w);return [Math.round((w.a[0]+ux*u)*1e4)/1e4,Math.round((w.a[1]+uz*u)*1e4)/1e4]}
// [start, end] along the wall of an opening.
export function openingSpan(w,o){const s=along(w,o.a),e=along(w,o.b);return [Math.min(s,e),Math.max(s,e)]}
// Free stretch of the wall around u between its ends and the other openings (gap: clearance to them).
function freeStretch(project,w,u,skipId,gap=.05){const {len}=wallAxis(w);let lo=0,hi=len;for(const x of project.openings||[]){if(x.wallId!==w.id||x.id===skipId)continue;const [s,e]=openingSpan(w,x);if(e<=u)lo=Math.max(lo,e+gap);else if(s>=u)hi=Math.min(hi,s-gap);else return null}return lo<hi?[lo,hi]:null}
// Place [centre - width/2, centre + width/2] inside the free stretch around u: shifted, never shrunk.
function fit(project,w,o,centre,width){const stretch=freeStretch(project,w,clamp(centre,0,wallAxis(w).len),o.id);if(!stretch||stretch[1]-stretch[0]<width-1e-9)throw new Error(`Проём ${width.toFixed(2)} м здесь не помещается: до концов стены и соседних проёмов ${stretch?(stretch[1]-stretch[0]).toFixed(2):'0.00'} м.`);const s=clamp(centre-width/2,stretch[0],stretch[1]-width);o.a=onWall(w,s);o.b=onWall(w,s+width)}
// The wall nearest to p within reach of its face, or null.
export function wallAt(project,p,reach=.15){let best=null;for(const w of project.walls){const {len,ux,uz}=wallAxis(w);if(!(len>EPS))continue;const t=clamp(along(w,p),0,len),d=Math.hypot(p[0]-w.a[0]-ux*t,p[1]-w.a[1]-uz*t);if(d<=(w.thickness||.12)/2+reach&&(!best||d<best.d))best={w,d}}return best?.w||null}
function uniqueOpeningId(project,kind){const ids=new Set((project.openings||[]).map(o=>o.id));let n=1;while(ids.has(`${kind}-user${n}`))n++;return `${kind}-user${n}`}
export function addOpening(project,kind,p,wall=null){
 const w=wall||wallAt(project,p);if(!w)throw new Error('Щёлкните по стене, чтобы поставить '+(kind==='door'?'дверь.':'окно.'));
 const d=OPENING_DEFAULTS[kind];if(!d)throw new Error('Неизвестный тип проёма');
 const sill=Math.min(d.sillHeight,Math.max(0,w.height-.3)),height=Math.min(d.height,w.height-sill);
 const o={id:uniqueOpeningId(project,kind),kind,wallId:w.id,a:[0,0],b:[0,0],height:Math.round(height*1000)/1000,sillHeight:sill,detection:{source:'editor'}};
 if(kind==='door'){o.hinge='left';o.flip=false}
 fit(project,w,o,along(w,p),d.width);project.openings=project.openings||[];project.openings.push(o);return o}
// Slide an opening along its wall by delta metres; it stops at the wall ends and at its neighbours.
export function moveOpening(project,o,delta){const w=project.walls.find(w=>w.id===o.wallId);if(!w)throw new Error('Стена проёма не найдена.');const [s,e]=openingSpan(w,o),width=e-s,centre=(s+e)/2;
 const stretch=freeStretch(project,w,centre,o.id);if(!stretch)return;const ns=clamp(s+delta,stretch[0],Math.max(stretch[0],stretch[1]-width));o.a=onWall(w,ns);o.b=onWall(w,ns+width)}
export function resizeOpening(project,o,{width,height,sillHeight}){const w=project.walls.find(w=>w.id===o.wallId);if(!w)throw new Error('Стена проёма не найдена.');
 if(width!==undefined){if(!(width>=.2))throw new Error('Ширина проёма — не меньше 0.20 м.');const [s,e]=openingSpan(w,o);fit(project,w,o,(s+e)/2,width)}
 const sill=sillHeight!==undefined?sillHeight:o.sillHeight,h=height!==undefined?height:o.height;
 if(!(sill>=0))throw new Error('Подоконник не может быть ниже пола.');if(!(h>=.1))throw new Error('Высота проёма — не меньше 0.10 м.');
 if(sill+h>w.height+1e-6)throw new Error(`Проём выше стены: подоконник + высота ${(sill+h).toFixed(2)} м, стена ${w.height.toFixed(2)} м.`);
 o.sillHeight=sill;o.height=h}
export function deleteOpening(project,id){project.openings=(project.openings||[]).filter(o=>o.id!==id)}

// Undo / redo entries without the heavy data (17.11, faculty projects of 24 MB × 35 steps): the edits never change the point cloud, the
// camera track, the video, the recordings or the sources, so an entry keeps the JSON of the rest and only references to those (taken
// from the current project when it still has them); assets are referenced one by one, by id — an asset that is gone from the current
// project keeps its own object, so an undo brings it back. historyState rebuilds the state with the keys in their original order.
// Plain strings (whole-project JSON, as «Исходник» keeps) are still read.
export const HEAVY_KEYS=['assets','sources','pointCloud','cameraTrack','demoVideo','recordings'];
export function historyEntry(state,current={}){
 const keys=Object.keys(state),light={},heavy={},byId=new Map((current.assets||[]).map(a=>[a.id,a]));
 for(const k of keys){
  if(!HEAVY_KEYS.includes(k)){light[k]=state[k];continue}
  if(k==='assets')heavy.assets=(state.assets||[]).map(a=>{const c=byId.get(a.id);return c&&c.data===a.data&&c.url===a.url?c:a});
  else heavy[k]=k in current&&sameHeavy(current[k],state[k])?current[k]:state[k];
 }
 return {j:JSON.stringify(light),keys,heavy};
}
// cheap sameness of a heavy field (no JSON of a 100 000-point cloud per entry): the same reference, or arrays of the same length with
// the same first, middle and last items (data strings compared by length and ends), or small objects by JSON
function sameHeavy(a,b){
 if(a===b)return true;if(Array.isArray(a)&&Array.isArray(b)){if(a.length!==b.length)return false;if(!a.length)return true;
  const key=v=>JSON.stringify(v,(k,x)=>typeof x==='string'&&x.length>256?x.length+':'+x.slice(0,64)+x.slice(-64):x);
  return [0,a.length>>1,a.length-1].every(i=>key(a[i])===key(b[i]))}
 return JSON.stringify(a)===JSON.stringify(b);
}
export function historyState(entry){
 if(typeof entry==='string')return JSON.parse(entry);
 const light=JSON.parse(entry.j),o={};for(const k of entry.keys)o[k]=k in light?light[k]:entry.heavy[k];
 if(o.assets)o.assets=o.assets.slice();return o;
}
export const historyBytes=entries=>entries.reduce((s,e)=>s+(typeof e==='string'?e.length:e.j.length),0);

// What goes to the server: a model served by address (asset.url) goes without its data — the server has it; with the present server
// (no url) the project goes as it is, the very same object.
export const wireProject=p=>p?.assets?.some(a=>a.url)?{...p,assets:p.assets.map(a=>{if(!a.url)return a;const {data,...rest}=a;return rest})}:p;

// Wall geometry of one level (levels, Э1): an edit runs on the project as the level sees it — the same wall / room / opening / object
// objects, filtered — so corners, tees, the room vertices and openings that follow wall ends, and snapping touch that level only; an
// array the edit replaced or grew goes back merged (the other levels' items first), new items get the level. No levels — the project.
export function levelEdit(project,lv,fn){
 if(lv==null||!(project?.levels?.length>1))return fn(project);
 const keys=['walls','rooms','openings','objects'],view={...project},orig={};for(const k of keys){orig[k]=(project[k]||[]).filter(x=>x.level===lv);view[k]=orig[k].slice()}
 try{return fn(view)}finally{for(const k of keys){const same=view[k].length===orig[k].length&&view[k].every((x,i)=>x===orig[k][i]);if(same)continue;for(const x of view[k])x.level??=lv;project[k]=[...(project[k]||[]).filter(x=>x.level!==lv),...view[k]]}}
}
