// «Повтор обработки» on opening a project built from a video (Bulat 17.11, AIJ stand): in the editor's own 3D scene, on the
// project's data, three acts — the video (act 1), the camera poses and the points of the scene as the camera first sees them
// (act 2), the plan: walls, openings, furniture (act 3) — then the editor exactly as after a usual opening.
// Pure functions first (no DOM, no THREE; camera poses only through camview.js), then the conductor Replay (DOM + RoomScene's
// replay interface replayBegin / replaySet / replayEnd).
import {trackPose,trackCamera} from './camview.js';
import {REPLAY_VIEW,isPatch} from './scene.js';

// The acts, their run and the hold after it (a pause that shows the result, Bulat 17.11), in seconds: the only place of the durations.
export const ACTS=[{act:1,title:'Видео',sec:2.5,hold:1.2},{act:2,title:'3D-информация',sec:5,hold:2.8},{act:3,title:'План',sec:4.5,hold:2}];
export const DURATION=ACTS.reduce((s,a)=>s+a.sec+a.hold,0);
export const ORBIT=22*Math.PI/180;  // the hold after act 2: the view turns this much round the plan's centre, the volume reads by parallax
export const FADE=.3;
// The window under the video in act 2 (Bulat 17.11 «точки поверх кадра видео, раскрашенные по глубине»): the frame of the video,
// dimmed, and over it the points seen by the camera of this frame, coloured by the distance, near (light) to far (dark).
export const DEPTH={grid:[96,54],slack:.15,slackM:.15,near:.3,far:6,dot:3,dotAt:327,dim:'brightness(55%) saturate(60%)',
  stops:['#84e0d5','#2fbead','#005a60'],flash:'#3debcb'};  // the AIRI palette only (Bulat 17.11): --light-teal near, --teal, --green far; a fresh point --neon-teal  // the end of the last hold: the replay layer fades out
export const REVEAL={near:.1,depth:2,fresh:.06};  // a point is seen at most `depth` m in front of the camera (2 m: creek-beach-q 3 % at t=0, 63 % at the half); «fresh» = last 6 % of the time
export const BUDGET=4e7;  // points × frames of revealTimes above it: the frames of the track are taken with a step (creek-beach-q: 60 000 × 603 = 3.6e7, no step)
export const WAIT=2.5;  // act 1 «Загружаем видео»: the clock starts when the video can play, at most WAIT s after the layer shows
// act 1 is the upload of the video for processing (a bar under the big video); in the hold after it the video flies to its place in
// the column and the column shows up as it lands (Bulat 17.11)
export const COLORS={point:'#2fbead',fresh:'#3debcb',path:'#005a60',frustum:'#005a60',plane:'#2fbead'};  // --teal, --neon-teal, --green, --green, --teal

// The project has what the replay needs: a camera track with intrinsics, a point cloud, the video.
export function canReplay(p){return !!(p&&p.cameraTrack?.frames?.length>=2&&p.cameraTrack.intrinsics&&p.pointCloud?.length>=1000&&p.demoVideo?.file&&!((p.levels?.length||0)>1))}  // levels (Э1): the replay is for one record and one level

// Time of appearance of every point in [0,1] (fraction of the video): the first frame of the track in whose view pyramid
// (intrinsics, in front of the camera, not deeper than opts.depth) the point lies; a point never seen gets the time of the
// nearest camera position. points: [[x,y,z]…] or flat [x,y,z,…]; opts.duration: seconds of the video (default: last frame).
// Walls of the finished plan as a screen (Bulat 17.11 «точки за стенами видно не было»): on the plan (x, z) a point is hidden when the
// segment from the camera to it crosses a wall outside the wall's openings (door, passage, window — all let the view through). The point
// is first pulled WALL_PULL m towards the camera: points on the wall itself and the noise at its surface stay visible.
export const WALL_PULL=.1;
// The walls once, flat: seg = [ax, az, ex, ez] per wall (e = b - a), ops = the intervals [u0, u1] of its openings along e (u in [0, 1]).
export function wallIndex(walls=[],openings=[]){
  const n=walls.length,seg=new Float64Array(4*n),ops=[];
  walls.forEach((w,i)=>{const ex=w.b[0]-w.a[0],ez=w.b[1]-w.a[1],l2=ex*ex+ez*ez||1;seg.set([w.a[0],w.a[1],ex,ez],4*i);
    const u=q=>((q[0]-w.a[0])*ex+(q[1]-w.a[1])*ez)/l2;
    ops.push(openings.filter(o=>o.wallId===w.id).flatMap(o=>{const a=u(o.a),b=u(o.b);return [Math.min(a,b),Math.max(a,b)]}))});
  return {n,seg,ops};
}
// Is the point (px, pz) hidden from the camera (cx, cz) by a wall of the index W? No allocation.
export function wallBlocks(cx,cz,px,pz,W){
  let dx=px-cx,dz=pz-cz;const L=Math.hypot(dx,dz);if(L<=WALL_PULL)return false;
  const k=(L-WALL_PULL)/L;dx*=k;dz*=k;
  for(let i=0;i<W.n;i++){
    const ax=W.seg[4*i],az=W.seg[4*i+1],ex=W.seg[4*i+2],ez=W.seg[4*i+3],den=dx*ez-dz*ex;if(Math.abs(den)<1e-12)continue;
    const qx=ax-cx,qz=az-cz,t=(qx*ez-qz*ex)/den,u=(qx*dz-qz*dx)/den;
    if(t<=0||t>=1||u<0||u>1)continue;
    const o=W.ops[i];let open=false;for(let j=0;j<o.length;j+=2)if(u>=o[j]&&u<=o[j+1]){open=true;break}
    if(!open)return true;
  }
  return false;
}
export function revealTimes(points,track,opts={}){
  const flat=Array.isArray(points[0])?Float64Array.from(points.flat()):Float64Array.from(points),n=flat.length/3;
  const walls=opts.walls||null,f=track.frames,{fx,fy,cx,cy,width:W,height:H}=track.intrinsics,near=opts.near??REVEAL.near,depth=opts.depth??REVEAL.depth;
  const duration=opts.duration>0?opts.duration:f[f.length-1].t||1,norm=t=>Math.min(1,Math.max(0,t/duration));
  // above the budget the frames go with a step (the last frame always kept): the tab is not hung on a big cloud
  const step=Math.max(1,Math.ceil(n*f.length/(opts.budget??BUDGET))),frames=step===1?f:f.filter((_,k)=>k%step===0||k===f.length-1);
  const times=new Float32Array(n).fill(-1);let left=Int32Array.from({length:n},(_,i)=>i),m=n;
  for(const fr of frames){
    if(!m)break;
    const {p,q}=trackPose(track,fr.t),{x,y,z,w}=q,tn=norm(fr.t);
    // R: camera (OpenCV axes) -> project; a point in camera axes is R^T (X - p)
    const r00=1-2*(y*y+z*z),r01=2*(x*y-z*w),r02=2*(x*z+y*w),r10=2*(x*y+z*w),r11=1-2*(x*x+z*z),r12=2*(y*z-x*w),r20=2*(x*z-y*w),r21=2*(y*z+x*w),r22=1-2*(x*x+y*y);
    let k=0;
    for(let j=0;j<m;j++){
      const i=left[j],dx=flat[3*i]-p[0],dy=flat[3*i+1]-p[1],dz=flat[3*i+2]-p[2];
      const zc=r02*dx+r12*dy+r22*dz;
      if(zc>near&&zc<=depth){const u=fx*(r00*dx+r10*dy+r20*dz)/zc+cx,v=fy*(r01*dx+r11*dy+r21*dz)/zc+cy;if(u>=0&&u<=W&&v>=0&&v<=H&&!(walls&&wallBlocks(p[0],p[2],flat[3*i],flat[3*i+2],walls))){times[i]=tn;continue}}
      left[k++]=i;
    }
    m=k;
  }
  for(let j=0;j<m;j++){  // never seen: the nearest camera position
    const i=left[j];let best=Infinity,bt=0;
    for(const fr of frames){const d=(flat[3*i]-fr.p[0])**2+(flat[3*i+1]-fr.p[1])**2+(flat[3*i+2]-fr.p[2])**2;if(d<best){best=d;bt=fr.t}}
    times[i]=norm(bt);
  }
  return times;
}

// Order of the points by their time (stable) and the sorted times: the scene draws the first `revealed` of them (drawRange).
export function revealOrder(times){const order=Array.from(times.keys()).sort((a,b)=>times[a]-times[b]||a-b);return {order,sorted:Float32Array.from(order,i=>times[i])}}
// Number of sorted times <= t.
export function countUpTo(sorted,t){let lo=0,hi=sorted.length;while(lo<hi){const m=(lo+hi)>>1;if(sorted[m]<=t)lo=m+1;else hi=m}return lo}

// colour at s in [0,1] between the stops (hex), as a css string
function mixStops(stops,s){const h=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)),n=stops.length-1,i=Math.min(n-1,Math.floor(s*n)),t=s*n-i,a=h(stops[i]),b=h(stops[i+1]);
  return `rgb(${a.map((v,j)=>Math.round(v+(b[j]-v)*t)).join(',')})`}
// The big video of act 1: 56 % of the scene's width, but no taller than 64 % of its height (a portrait frame fits by height)
const bigWidth=(L,i)=>Math.min(L.width*.56,L.height*.64*i.width/i.height);
const clamp01=v=>Math.min(1,Math.max(0,v)),ease=v=>{v=clamp01(v);return v*v*(3-2*v)};
// Act and progress at tSec seconds from the start: act (1|2|3), a — share of the act passed, done after the last act.
export function timeline(tSec){
  const t=Math.max(0,tSec);let start=0;
  for(const A of ACTS){
    if(t<start+A.sec)return {act:A.act,t,start,a:(t-start)/A.sec,phase:'run',h:0,done:false};
    if(t<start+A.sec+A.hold)return {act:A.act,t,start,a:1,phase:'hold',h:(t-start-A.sec)/A.hold,done:false};
    start+=A.sec+A.hold;
  }
  const L=ACTS[ACTS.length-1];return {act:L.act,t,start:DURATION-L.sec-L.hold,a:1,phase:'hold',h:1,done:true};
}
// Act 3 schedule for a in [0,1]: walls one after another, floors and openings with them, then furniture one by one; the cloud,
// the frustum and the trajectory fade; the view comes to the project's usual one.
export function planPhase(a){return {walls:clamp01(a/.5),floors:clamp01((a-.1)/.3),furniture:clamp01((a-.4)/.45),fade:1-ease(a/.6),camera:ease(a/.9)}}
// Growth of item i of n when the whole sequence is at s in [0,1]: each item takes 35 % of the run, starts staggered.
export function stagger(s,i,n,span=.35){if(n<=1)return clamp01(s);return clamp01((s-i/(n-1)*(1-span))/span)}

const plural=(n,one,few,many)=>{const a=n%100,b=n%10;return a>10&&a<20?many:b===1?one:b>=2&&b<=4?few:many};
export const mmss=sec=>Number.isFinite(sec)&&sec>0?`${Math.floor(sec/60)}:${String(Math.round(sec%60)).padStart(2,'0')}`:'—';
export // The area of the captions counts what the editor's stat counts (app.js inArea): rooms and parts of a room (a patch with `zone`),
// not the floor patches without a room (Bulat 19.11: the replay said 124 м² where the scene says 56,5).
function roomArea(poly){let s=0;for(let i=0;i<poly.length;i++){const [x1,z1]=poly[i],[x2,z2]=poly[(i+1)%poly.length];s+=x1*z2-x2*z1}return Math.abs(s)/2}
// Captions of the acts, numbers from the project.
export function captions(p,revealed=0){
  const frames=p.cameraTrack.frames.length,rooms=(p.rooms||[]).filter(r=>!isPatch(r)).length,area=Math.round((p.rooms||[]).filter(r=>!isPatch(r)||!!r.zone).reduce((s,r)=>s+roomArea(r.polygon||[]),0));
  const sec=Number(p.demoVideo.durationSec)||p.cameraTrack.frames[frames-1].t;
  return {1:`Загружаем видео · ${mmss(sec)} · ${frames} ${plural(frames,'кадр','кадра','кадров')}`,
    2:`Выделяем 3D: позы камеры и точки сцены · ${revealed.toLocaleString('ru-RU')} ${plural(revealed,'точка','точки','точек')}`,
    3:`Строим план: стены, проёмы, мебель · ${rooms} ${plural(rooms,'помещение','помещения','помещений')} · ${area} м²`};
}
// Captions of the holds: the result of each act.
export const mb=bytes=>(bytes/1048576).toLocaleString('ru-RU',{minimumFractionDigits:1,maximumFractionDigits:1});
export function results(p,bytes=null){
  const frames=p.cameraTrack.frames.length,points=p.pointCloud.length,rooms=(p.rooms||[]).filter(r=>!isPatch(r)).length,area=Math.round((p.rooms||[]).filter(r=>!isPatch(r)||!!r.zone).reduce((s,r)=>s+roomArea(r.polygon||[]),0));
  const sec=Number(p.demoVideo.durationSec)||p.cameraTrack.frames[frames-1].t,walls=(p.walls||[]).length,items=(p.objects||[]).length;
  return {1:`Видео загружено · ${bytes>0?mb(bytes)+' МБ · ':''}${mmss(sec)} · ${frames} ${plural(frames,'кадр','кадра','кадров')}`,
    2:`3D-информация получена · ${frames} ${plural(frames,'поза','позы','поз')} камеры · ${points.toLocaleString('ru-RU')} ${plural(points,'точка','точки','точек')}`,
    3:`План построен · ${rooms} ${plural(rooms,'помещение','помещения','помещений')} · ${area} м² · ${walls} ${plural(walls,'стена','стены','стен')} · ${items} ${plural(items,'предмет','предмета','предметов')}`};
}

// The conductor: overlay layer in #scene-loading (class replay), the big video of act 1, the video of the panel driven through
// act 2, the scene through its replay interface. Ends (or is skipped) into the state of a usual opening; onEnd is called once.
export class Replay{
  constructor({scene,project,layer,video,panel,camview,onEnd}){
    this.scene=scene;this.camview=camview;this.project=project;this.layer=layer;this.video=video;this.panel=panel;this.onEnd=onEnd;this.active=false;this.t0=null;this.cur=null;
    const track=project.cameraTrack;this.track=track;
    this.duration=Number(project.demoVideo.durationSec)>0?Number(project.demoVideo.durationSec):track.frames[track.frames.length-1].t;
    this.total=project.pointCloud.length;this.sorted=null;
    this.st={act:1,phase:'run',t:0,revealed:0,wallsProgress:0,furnitureProgress:0,cloudOpacity:0,videoTime:0};this.results=results(project);
  }
  start(){
    const L=this.layer,cap=captions(this.project);
    L.hidden=false;L.classList.add('replay');
    L.querySelector('.replay-layer')?.remove();
    const box=document.createElement('div');box.className='replay-layer';
    box.innerHTML=`<div class="replay-head"><span class="replay-tag">Повтор обработки</span><ol class="replay-steps">${ACTS.map(A=>`<li data-act="${A.act}"><span class="replay-bar"><i></i></span><span class="replay-step">${A.title}</span></li>`).join('')}</ol><button id="replay-skip" class="button" type="button">Пропустить</button></div><div class="replay-caption"><span id="replay-caption">${cap[1]}</span></div>`;
    this.showPanel(0);  // act 1: the video panel is not on the screen until the big video lands in it
    L.append(box);this.box=box;this.caption=box.querySelector('#replay-caption');
    // act 1 plays the panel's own <video> big in the scene (one element, one load of the file). It stays in the panel's DOM (so
    // whatever finds «#video-panel video» finds it) and flies position:fixed — no edge of the scene area or the column clips it;
    // a placeholder of its size keeps its place in the column for the landing. If anyone else seeks it, the replay gives way.
    const i=this.track.intrinsics,v=this.big=this.video;
    if(v){this.home={style:v.getAttribute('style'),controls:v.controls,preload:v.preload};const ph=this.placeholder=document.createElement('div');ph.className='replay-placeholder';
      ph.style.aspectRatio=v.style.aspectRatio||`${i.width} / ${i.height}`;v.pause();v.before(ph);v.controls=false;v.classList.add('replay-video');v.style.aspectRatio=`${i.width} / ${i.height}`;
      this.setAt=v.currentTime;this.onSeek=()=>{if(this.active&&Math.abs(v.currentTime-this.setAt)>.05)setTimeout(()=>this.finish({keepVideo:true}))};v.addEventListener('seeking',this.onSeek)}
    box.querySelector('#replay-skip').onclick=()=>this.skip();
    this.bytes=null;if(this.video)this.sizeOfVideo();
    // the times of the points: once, before the clock starts (~0.6 s for 60 000 points × 603 frames)
    this.walls=wallIndex(this.project.walls,this.project.openings);  // the screen of the walls: the times of appearance and the depth window
    const times=revealTimes(this.project.pointCloud,this.track,{duration:this.duration,walls:this.walls}),{order,sorted}=revealOrder(times);this.sorted=sorted;
    const positions=this.positions=new Float32Array(this.total*3);order.forEach((i,k)=>{const q=this.project.pointCloud[i];positions[3*k]=q[0];positions[3*k+1]=q[1];positions[3*k+2]=q[2]});
    const begin={positions,appear:sorted,revealSec:ACTS[1].sec,track:this.track,place:(t,cam)=>trackCamera(this.track,t,cam),colors:COLORS};
    this.scene.replayBegin(begin);
    // the render beside the video (camview.js, its own RoomScene) shows what is restored by this moment, seen by the video's camera:
    // the points as they appear, then the walls and the furniture growing — not the finished model (Bulat 17.11)
    const cv=this.camview;if(cv?.track&&cv.project===this.project){cv.refresh();if(cv.rs.project===this.project&&cv.rs.replayBegin){cv.rs.replayBegin(begin);this.cv=cv.rs}}
    this.active=true;this.bigPlays=false;this.t0=null;this.apply(0);
    const go=()=>{
      if(!this.active||this.t0!=null)return;clearTimeout(this.wait);v?.removeEventListener('canplay',go);
      if(v){v.muted=true;try{this.seekTo(0)}catch{}v.play().then(()=>{this.bigPlays=true}).catch(()=>{})}
      this.t0=performance.now();this.apply(0);
      const loop=()=>{if(!this.active)return;this.apply((performance.now()-this.t0)/1000);if(this.active)this.raf=requestAnimationFrame(loop)};
      this.raf=requestAnimationFrame(loop);
      this.timer=setInterval(()=>{if(this.active)this.apply((performance.now()-this.t0)/1000)},100);  // keeps the clock when frames are rare
    };
    if(!v||v.readyState>=3)go();else{v.preload='auto';v.addEventListener('canplay',go);this.wait=setTimeout(go,WAIT*1000)}
  }
  apply(tSec){
    if(!this.active)return;
    const tl=timeline(tSec);if(tl.done)return this.finish();
    const st=this.st,cap=captions(this.project,st.revealed),hold=tl.phase==='hold',A=ACTS[tl.act-1];st.act=tl.act;st.t=tSec;st.phase=tl.phase;
    const fill=[1,2,3].map(k=>k<tl.act?1:k===tl.act?tl.a:0);
    this.box.querySelectorAll('.replay-steps li').forEach((li,k)=>{li.querySelector('i').style.width=(fill[k]*100).toFixed(1)+'%';li.classList.toggle('current',k+1===tl.act);li.classList.toggle('done',k+1<tl.act||k+1===tl.act&&hold)});
    const set={act:tl.act,camera:0,revealed:0,fresh:0,cloudOpacity:0,frustumT:null,walls:0,floors:0,furniture:0,fade:1,orbit:0};
    if(tl.act===1&&this.big&&this.placeholder){
      const big=this.big,want=hold?A.sec+tl.h*A.hold:tl.a*A.sec;
      if(!big.seeking&&big.readyState>=1&&(this.bigPlays?want-big.currentTime>.5:Math.abs(big.currentTime-want)>.3))this.seekTo(want);  // autoplay refused or playback stalled: the clock leads
      if(big.paused&&this.bigPlays)big.play().catch(()=>{});
      st.videoTime=big.currentTime;
      const fly=hold?tl.h:0;this.flyVideo(fly);this.showPanel(ease(fly));this.upload(tl.a,ease(fly),hold);
    }else{
      if(this.placeholder){  // the landing: the flight's last rectangle and the video's rectangle at home, for checks
        const R=r=>[r.left,r.top,r.width,r.height].map(v=>Math.round(v*10)/10);this.flyVideo(1);const flown=R(this.big.getBoundingClientRect());
        this.homeVideo();this.showPanel(null);this.uploadBox?.remove();this.landing={flown,home:R(this.video.getBoundingClientRect())}}
      if(tl.act===1)st.videoTime=this.video?.currentTime??0;  // the hold of act 1: the video has landed in the column
      else if(tl.act===2){
        const frac=hold?1:tl.a,vt=frac*this.duration;st.videoTime=vt;
        if(this.video&&!this.video.seeking&&this.video.readyState>=1&&Math.abs(this.video.currentTime-vt)>.01)this.seekTo(vt);
        // the hold shows the result: the whole cloud and path, the frustum in its last pose, the view turning slowly round the plan
        set.revealed=hold?this.total:countUpTo(this.sorted,frac);set.now=frac;set.cloudOpacity=1;set.frustumT=vt;set.orbit=hold?ORBIT*ease(tl.h):0;
      }else{
        const ph=planPhase(tl.a);st.videoTime=this.duration;
        Object.assign(set,{revealed:this.total,fresh:this.total,cloudOpacity:ph.fade,fade:ph.fade,frustumT:this.duration,walls:ph.walls,floors:ph.floors,furniture:ph.furniture,camera:ph.camera,orbit:ORBIT});
        if(hold){const out=clamp01((tl.h*A.hold-(A.hold-FADE))/FADE);this.box.style.opacity=out>0?String(1-out):''}  // the end: the layer fades, then LOADED
      }
    }
    const r=this.scene.replaySet(set);if(!r)return this.finish();  // the scene was rebuilt: the replay is over
    // the window under the video: act 1 hold and act 2 — the frame with the points by depth; act 3 — the plan growing, without the cloud
    if(this.cv){const cvSet={...set,frustumT:null,camera:0,orbit:0};if(tl.act===3)Object.assign(cvSet,{revealed:0,cloudOpacity:0});this.cv.replaySet(cvSet);this.cv.dirty=true}
    if(tl.act===2||tl.act===1&&hold)this.drawDepth(tl.act===2?(hold?1:tl.a):0,set.revealed);else this.dropDepth();
    st.revealed=set.revealed;st.cloudOpacity=set.cloudOpacity;st.wallsProgress=r.walls;st.furnitureProgress=r.furniture;st.frustum=r.frustum;
    this.caption.textContent=hold?(tl.act===1?results(this.project,this.bytes)[1]:this.results[tl.act]):tl.act===2?captions(this.project,set.revealed)[2]:cap[tl.act];
  }
  // The panel's video back in its place in the panel, as it was (style, controls), paused.
  homeVideo(){const v=this.video,ph=this.placeholder;if(!v||!ph)return;this.placeholder=null;v.pause();v.classList.remove('replay-video');
    if(this.home.style==null)v.removeAttribute('style');else v.setAttribute('style',this.home.style);v.controls=this.home.controls;ph.remove()}
  seekTo(t){this.setAt=t;this.video.currentTime=t}  // the replay's own seeks (any other seek ends the replay)
  release(){const v=this.video;if(!v||!this.home)return;v.removeEventListener('seeking',this.onSeek);v.preload=this.home.preload}
  // The big video: centred in the scene area, then (fly 0..1) to the rectangle of its place in the panel (or fades if the panel is collapsed).
  flyVideo(fly){
    const big=this.big,L=this.layer.getBoundingClientRect(),src=this.placeholder?.getBoundingClientRect();
    const i=this.track.intrinsics,w0=bigWidth(L,i),h0=w0*i.height/i.width,x0=L.left+(L.width-w0)/2,y0=L.top+(L.height-h0)/2;
    const to=src&&src.width>0?{x:src.left,y:src.top,w:src.width}:{x:x0+w0*.35,y:y0+h0*.35,w:w0*.3},e=ease(fly);
    big.style.width=w0+'px';big.style.left=x0+'px';big.style.top=y0+'px';
    const s=1+(to.w/w0-1)*e;big.style.transform=`translate(${(to.x-x0)*e}px,${(to.y-y0)*e}px) scale(${s})`;
    big.style.opacity=src&&src.width>0?1:1-e;
  }
  // The video panel during act 1: 0 — not shown (visibility hidden: its video keeps its place for the landing), (0,1] — fading in, null — as it was.
  // The flying video is inside the column, so the column itself is not faded (opacity would fade the video too): its background
  // and its other parts are.
  showPanel(a){const P=this.panel;if(!P)return;const parts=[...P.querySelectorAll(':scope>header,#video-panel-info,#camview')],on=a!=null&&a>0;
    P.style.visibility=a==null||on?'':'hidden';P.style.backgroundColor=on&&a<1?`rgba(255,255,255,${a})`:'';parts.forEach(e=>e.style.opacity=on&&a<1?String(a):'')}
  skip(){this.finish()}
  // The upload bar under the big video: filled through act 1 (frac), then full with the result while it fades with the flight (out).
  upload(frac,out,done){
    let b=this.uploadBox;
    if(!b){b=this.uploadBox=document.createElement('div');b.className='replay-upload';b.innerHTML='<span class="replay-upload-bar"><i></i></span><span class="replay-upload-text"></span>';this.box.append(b)}
    const L=this.layer.getBoundingClientRect(),i=this.track.intrinsics,w0=bigWidth(L,i),h0=w0*i.height/i.width;
    b.style.left=(L.width-w0)/2+'px';b.style.width=w0+'px';b.style.top=(L.height+h0)/2+14+'px';b.style.opacity=String(1-out);
    b.querySelector('i').style.width=(done?100:frac*100).toFixed(1)+'%';
    const pct=Math.round((done?1:frac)*100),B=this.bytes;
    const t=b.querySelector('.replay-upload-text');t.classList.toggle('done',!!done);
    t.textContent=done?results(this.project,B)[1]:`Загружаем видео на обработку · ${pct} %${B>0?` · ${mb(B*frac)} из ${mb(B)} МБ`:''}`;
  }
  // The real size of the video: the total of a one-byte range request (headers only, the body is not read).
  async sizeOfVideo(){
    try{const ac=new AbortController(),r=await fetch(this.video.currentSrc||this.video.src,{headers:{Range:'bytes=0-0'},signal:ac.signal});
      const total=Number((r.headers.get('Content-Range')||'').split('/')[1])||(r.status===200?Number(r.headers.get('Content-Length')):0);ac.abort();
      if(total>0)this.bytes=total}catch{}
  }
  // The frame + depth window over #camview. frac: the video's share (its pose), revealed: the points that have appeared (sorted).
  // A coarse depth buffer (DEPTH.grid cells) drops the points hidden behind nearer ones (rooms behind walls). No allocation per call.
  drawDepth(frac,revealed){
    const host=this.camview?.host,v=this.video;if(!host||!this.positions)return;
    let c=this.depth;
    if(!c){c=this.depth=document.createElement('canvas');c.className='replay-depth';host.append(c);const n=this.total;
      this.dp={x:new Float32Array(n),y:new Float32Array(n),z:new Float32Array(n),k:new Int32Array(n),cell:new Int32Array(n),zb:new Float32Array(DEPTH.grid[0]*DEPTH.grid[1]),
        lut:Array.from({length:64},(_,i)=>mixStops(DEPTH.stops,i/63))};this.depthKey=null}
    const W=Math.max(1,Math.round(host.clientWidth*devicePixelRatio)),H=Math.max(1,Math.round(host.clientHeight*devicePixelRatio)),key=`${W}x${H}:${frac}:${revealed}:${v?.currentTime}`;
    if(key===this.depthKey)return;this.depthKey=key;
    if(c.width!==W||c.height!==H){c.width=W;c.height=H}
    const g=c.getContext('2d'),I=this.track.intrinsics,sx=W/I.width,sy=H/I.height,dp=this.dp,[GW,GH]=DEPTH.grid;
    g.filter=DEPTH.dim;g.fillStyle='#161c27';g.fillRect(0,0,W,H);if(v&&v.readyState>=2)g.drawImage(v,0,0,W,H);g.filter='none';
    const {p,q}=trackPose(this.track,frac*this.duration),{x,y,z,w}=q;
    const r00=1-2*(y*y+z*z),r01=2*(x*y-z*w),r02=2*(x*z+y*w),r10=2*(x*y+z*w),r11=1-2*(x*x+z*z),r12=2*(y*z-x*w),r20=2*(x*z-y*w),r21=2*(y*z+x*w),r22=1-2*(x*x+y*y);
    const P=this.positions;let m=0;dp.zb.fill(Infinity);
    for(let k=0;k<revealed;k++){
      const dx=P[3*k]-p[0],dy=P[3*k+1]-p[1],dz=P[3*k+2]-p[2],zc=r02*dx+r12*dy+r22*dz;
      if(zc<DEPTH.near||zc>DEPTH.far)continue;
      const u=I.fx*(r00*dx+r10*dy+r20*dz)/zc+I.cx,vv=I.fy*(r01*dx+r11*dy+r21*dz)/zc+I.cy;
      if(u<0||u>=I.width||vv<0||vv>=I.height)continue;
      if(this.walls&&wallBlocks(p[0],p[2],P[3*k],P[3*k+2],this.walls))continue;  // behind a wall of the plan
      const cell=Math.floor(u/I.width*GW)+GW*Math.floor(vv/I.height*GH);
      dp.x[m]=u*sx;dp.y[m]=vv*sy;dp.z[m]=zc;dp.k[m]=k;dp.cell[m]=cell;m++;if(zc<dp.zb[cell])dp.zb[cell]=zc;
    }
    let lo=Infinity,hi=-Infinity,n=0;
    for(let j=0;j<m;j++){const zc=dp.z[j];if(zc>dp.zb[dp.cell[j]]*(1+DEPTH.slack)+DEPTH.slackM){dp.k[j]=-1;continue}if(zc<lo)lo=zc;if(zc>hi)hi=zc;n++}
    lo=Math.max(DEPTH.near,Number.isFinite(lo)?lo:DEPTH.near);hi=Math.min(DEPTH.far,Math.max(lo+.5,Number.isFinite(hi)?hi:DEPTH.far));
    const dot=DEPTH.dot*W/(DEPTH.dotAt*devicePixelRatio)*devicePixelRatio,flashFrac=REPLAY_VIEW.flashSec/ACTS[1].sec,grow=REPLAY_VIEW.flashGrow;
    // round points (Bulat 17.11), diameter s: one path per colour (64 depth colours + the flash), one fill each — not a fill per point
    const paths=Array.from({length:65},()=>new Path2D());
    for(let j=0;j<m;j++){
      if(dp.k[j]<0)continue;
      const a=Math.min(1,Math.max(0,(frac-this.sorted[dp.k[j]])/flashFrac)),f=1-a*a*(3-2*a),r=dot*(1+(grow-1)*f)/2;
      const path=paths[f>.35?64:Math.round(Math.min(1,Math.max(0,(dp.z[j]-lo)/(hi-lo)))*63)];path.moveTo(dp.x[j]+r,dp.y[j]);path.arc(dp.x[j],dp.y[j],r,0,6.283185307179586);
    }
    for(let i=63;i>=0;i--){g.fillStyle=dp.lut[i];g.fill(paths[i])}g.fillStyle=DEPTH.flash;g.fill(paths[64]);  // far (63) first, near (0) over them, the flash last
    // the legend: the gradient, «ближе … м» and «… м дальше», white over the dimmed frame
    const u=W/DEPTH.dotAt/devicePixelRatio*devicePixelRatio,bx=8*u,bw=Math.min(W-16*u,150*u),by=H-10*u,bh=5*u,gr=g.createLinearGradient(bx,0,bx+bw,0);
    DEPTH.stops.forEach((col,i)=>gr.addColorStop(i/(DEPTH.stops.length-1),col));g.fillStyle=gr;g.fillRect(bx,by,bw,bh);
    g.fillStyle='#fff';g.font=`500 ${Math.round(9*u)}px Inter,"Segoe UI",Arial,sans-serif`;g.textBaseline='bottom';
    g.textAlign='left';g.fillText(`ближе ${lo.toFixed(1)} м`,bx,by-2*u);g.textAlign='right';g.fillText(`${hi.toFixed(hi<10?1:0)} м дальше`,bx+bw,by-2*u);
    this.depthInfo={drawn:n,legend:[`ближе ${lo.toFixed(1)} м`,`${hi.toFixed(hi<10?1:0)} м дальше`],near:lo,far:hi};
  }
  dropDepth(){this.depth?.remove();this.depth=null;this.depthKey=null}
  // A failed start: nothing of the replay is left (layer, its video, the panel's styles); the caller opens the project as usual.
  abort(){this.dropDepth();try{this.cv?.replayEnd()}catch{}this.cv=null;this.active=false;cancelAnimationFrame(this.raf);clearInterval(this.timer);clearTimeout(this.wait);this.homeVideo();this.release();this.box?.remove();this.layer.querySelector('.replay-layer')?.remove();this.showPanel(null)}
  finish({keepVideo=false}={}){  // keepVideo: someone else seeked the video — it stays where they put it
    if(!this.active)return;this.active=false;cancelAnimationFrame(this.raf);clearInterval(this.timer);clearTimeout(this.wait);
    this.homeVideo();this.release();this.dropDepth();
    this.scene.replayEnd();if(this.cv){this.cv.replayEnd();this.cv.dirty=true;this.cv=null}
    if(this.video&&!keepVideo){this.video.pause();try{this.video.currentTime=0}catch{}}
    this.box?.remove();this.showPanel(null);this.uploadBox=null;
    this.onEnd?.();
  }
  // For checks: act, seconds from the start, length, revealed / total points, progress of walls and furniture, cloud opacity, video time.
  state(){const s=this.st;return {act:s.act,phase:s.phase,depth:this.depth?this.depthInfo||null:null,t:this.active?(this.t0==null?0:(performance.now()-this.t0)/1000):s.t,waiting:this.active&&this.t0==null,duration:DURATION,revealed:s.revealed,total:this.total,
    wallsProgress:s.wallsProgress,furnitureProgress:s.furnitureProgress,cloudOpacity:s.cloudOpacity,videoTime:s.videoTime,frustum:s.frustum||null,active:this.active,landing:this.landing||null,
    big:this.placeholder&&this.big?{ready:this.big.readyState,net:this.big.networkState,paused:this.big.paused,plays:this.bigPlays,error:this.big.error?.code??null,time:this.big.currentTime}:null}}
}
