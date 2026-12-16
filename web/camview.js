// The second render beside the demo video: the project seen by the camera of the video (project.cameraTrack, written by
// tools/build_demo_project.py --poses) at the video's current time. Walls always full height (no cutaway), no orbit controls,
// no pointer input; it draws only when the video time or the project changes.
import * as THREE from 'three';
import {RoomScene} from './scene.js';

export const NEAR=.05,FAR=180;
export const DOOR_OPACITY=.25;  // doors (leaf and casing) in the render: 75 % transparent, so what is behind them shows (Bulat 12.11)
const FLIP=new THREE.Quaternion(1,0,0,0);  // OpenCV camera axes (x right, y down, z forward) -> three.js (y up, looks down -z)

// Pose at time t: position linear, rotation slerp between the neighbouring frames; the nearest frame outside the track.
export function trackPose(track,t){
  const f=track.frames,n=f.length,q=new THREE.Quaternion();
  if(!(t>f[0].t))return {p:f[0].p.slice(),q:q.fromArray(f[0].q)};
  if(t>=f[n-1].t)return {p:f[n-1].p.slice(),q:q.fromArray(f[n-1].q)};
  let lo=0,hi=n-1;
  while(hi-lo>1){const m=(lo+hi)>>1;if(f[m].t<=t)lo=m;else hi=m}
  const a=(t-f[lo].t)/(f[hi].t-f[lo].t),p=f[lo].p.map((v,i)=>v+(f[hi].p[i]-v)*a);
  return {p,q:q.fromArray(f[lo].q).slerp(new THREE.Quaternion().fromArray(f[hi].q),a)};
}

// OpenCV intrinsics (pixels of width x height, principal point included) -> OpenGL projection matrix.
export function projectionFromK({fx,fy,cx,cy,width:W,height:H},near=NEAR,far=FAR){
  return new THREE.Matrix4().set(2*fx/W,0,1-2*cx/W,0, 0,2*fy/H,2*cy/H-1,0, 0,0,-(far+near)/(far-near),-2*far*near/(far-near), 0,0,-1,0);
}

// Sets a three.js camera to the track at time t (frames[].q: rotation camera -> project, OpenCV axes; frames[].p: camera centre).
export function trackCamera(track,t,camera){
  const {p,q}=trackPose(track,t);
  camera.position.fromArray(p);camera.quaternion.copy(q).multiply(FLIP);camera.near=NEAR;camera.far=FAR;
  camera.updateMatrixWorld(true);
  camera.projectionMatrix.copy(projectionFromK(track.intrinsics));camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  return camera;
}

export class CamView{
  constructor(host){
    this.host=host;this.t=null;this.video=null;this.project=null;this.stale=false;this.renders=0;this.timer=null;
    const rs=this.rs=new RoomScene(host,{});
    rs.cutaway=false;rs.readOnly=true;rs.showLabels=false;rs.showDimensions=false;
    rs.controls.enabled=false;rs.controls.update=()=>false;  // the camera belongs to the track, OrbitControls would re-aim it
    const rebuild=rs.rebuild.bind(rs);rs.rebuild=()=>{rebuild();this.fadeDoors()};
    rs.renderFrame=()=>{if(!this.track)return;trackCamera(this.track,this.t??0,rs.camera);rs.renderer.render(rs.scene,rs.camera);this.renders++};
    this.onTime=()=>this.setTime(this.video.currentTime);
    this.onFrame=()=>{this.onTime();this.frameCb=this.video?.requestVideoFrameCallback?.(this.onFrame)};
  }
  // Door leaves and casings get their own transparent copies of the materials: materials are shared (furniture.js material
  // cache) with the editor's scene, which keeps opaque doors. Copies of the previous build are freed.
  fadeDoors(){
    for(const m of this.doorMaterials||[])m.dispose();
    const copies=new Map();
    this.rs.architecture?.traverse(m=>{
      if(!m.isMesh||!(m.userData.doorLeaf||m.userData.doorCasingPart))return;
      if(!copies.has(m.material)){const c=m.material.clone();c.transparent=true;c.opacity=DOOR_OPACITY;c.depthWrite=false;copies.set(m.material,c)}
      m.material=copies.get(m.material);
    });
    this.doorMaterials=[...copies.values()];
  }
  get visible(){return !!this.track&&this.host.clientWidth>0}
  setVideo(video){
    if(this.video===video)return;
    if(this.video){for(const e of ['timeupdate','seeked','seeking','loadeddata'])this.video.removeEventListener(e,this.onTime);if(this.frameCb!=null)this.video.cancelVideoFrameCallback?.(this.frameCb)}
    this.video=video;this.frameCb=null;
    if(!video)return;
    for(const e of ['timeupdate','seeked','seeking','loadeddata'])video.addEventListener(e,this.onTime);
    this.frameCb=video.requestVideoFrameCallback?.(this.onFrame);
    this.onTime();
  }
  setTime(t){if(!Number.isFinite(t)||t===this.t)return;this.t=t;this.rs.dirty=true;this.onTimeChange?.(t)}
  // A new or edited project: rebuilt after a short pause (edits come in bursts), or when the view is shown again.
  setProject(project,catalog,track=project?.cameraTrack){  // track: the record shown (several records, 17.11); by default the project's own
    this.project=project;this.catalog=catalog;this.track=track?.frames?.length?track:null;
    clearTimeout(this.timer);
    if(!this.track){this.rs.setProject(null,catalog);return}
    this.stale=true;this.timer=setTimeout(()=>this.refresh(),this.rs.project===project?250:0);
  }
  refresh(){
    clearTimeout(this.timer);
    if(!this.stale||!this.project)return;
    if(!this.visible)return;  // collapsed: rebuilt on show()
    this.stale=false;this.rs.setProject(this.project,this.catalog);this.rs.resize();
  }
  show(){this.rs.resize();this.refresh();this.rs.dirty=true}
  // Pixel-exact camera of the render at time t, for checks: column-major view (project -> camera) and projection.
  cameraAt(t){const c=trackCamera(this.track,t,new THREE.PerspectiveCamera());return {view:c.matrixWorldInverse.toArray(),proj:c.projectionMatrix.toArray()}}
}

// The camera of the current video frame in the editor's scene (Bulat 12.11): the same track pose as the render beside the video
// (trackCamera). 2D: a dot and a field-of-view wedge on the floor along the view direction; 3D: a frustum pyramid by K and a dot.
// Lives in scene.scene outside scene.content: rebuilds keep it, picking (furniture + architecture) never sees it. Time changes
// only move it and set the dirty flag.
export const MARKER={color:'#1394c1',wedge:.8,depth:.4};
export class CameraMarker{
  constructor(rs){
    this.rs=rs;this.track=null;this.enabled=true;this.t=null;this.cam=new THREE.PerspectiveCamera();
    const g=this.group=new THREE.Group();g.name='video-camera-marker';g.userData.cameraMarker=true;g.visible=false;
    this.flat=new THREE.Group();this.frustum=new THREE.Group();g.add(this.flat,this.frustum);rs.scene.add(g);
    const setMode=rs.setMode.bind(rs);rs.setMode=m=>{setMode(m);this.sync()};  // 2D / 3D parts follow the editor's view
  }
  // Geometry from the intrinsics of the track; null removes the marker.
  setTrack(track){
    if(track===this.track)return;this.track=track?.frames?.length&&track.intrinsics?track:null;this.t=null;
    for(const part of [this.flat,this.frustum]){part.traverse(o=>{o.geometry?.dispose();o.material?.dispose()});part.clear()}
    if(this.track){
      const {fx,fy,cx,cy,width:W,height:H}=this.track.intrinsics,line=new THREE.LineBasicMaterial({color:MARKER.color,depthTest:false,toneMapped:false});
      const fill=(opacity)=>new THREE.MeshBasicMaterial({color:MARKER.color,transparent:true,opacity,depthTest:false,depthWrite:false,side:THREE.DoubleSide,toneMapped:false});
      const half=Math.atan(W/2/fx),L=MARKER.wedge,tip=[[0,0,0],[L,0,-L*Math.tan(half)],[L,0,L*Math.tan(half)]];
      const wedge=new THREE.Mesh(new THREE.BufferGeometry().setFromPoints(tip.map(p=>new THREE.Vector3(...p))),fill(.28));
      const edge=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(tip.map(p=>new THREE.Vector3(...p))),line);
      const dot2=new THREE.Mesh(new THREE.CircleGeometry(.09,24).rotateX(-Math.PI/2),fill(1));dot2.name='marker-dot-2d';
      this.flat.add(wedge,edge,dot2);this.flat.userData.halfFov=half;
      const d=MARKER.depth,c=[[0,0],[W,0],[W,H],[0,H]].map(([u,v])=>new THREE.Vector3((u-cx)/fx*d,-(v-cy)/fy*d,-d)),o=new THREE.Vector3();
      const seg=[o,c[0],o,c[1],o,c[2],o,c[3],c[0],c[1],c[1],c[2],c[2],c[3],c[3],c[0]];
      const pyr=new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(seg),line);
      const dot3=new THREE.Mesh(new THREE.SphereGeometry(.05,16,12),fill(1));dot3.name='marker-dot-3d';
      this.frustum.add(pyr,dot3);
      for(const part of [this.flat,this.frustum])part.traverse(m=>{m.renderOrder=30;m.raycast=()=>{}});
    }
    this.sync();
  }
  setEnabled(on){this.enabled=!!on;this.sync()}
  setTime(t){if(!Number.isFinite(t))return;this.t=t;this.sync()}
  sync(){
    const g=this.group,show=!!(this.track&&this.enabled&&this.t!=null);g.visible=show;
    if(show){
      trackCamera(this.track,this.t,this.cam);
      const p=this.cam.position,dir=this.cam.getWorldDirection(new THREE.Vector3());
      this.frustum.position.copy(p);this.frustum.quaternion.copy(this.cam.quaternion);
      this.flat.position.set(p.x,.3,p.z);this.flat.rotation.set(0,Math.atan2(-dir.z,dir.x),0);
      this.flat.visible=this.rs.mode==='2d';this.frustum.visible=this.rs.mode!=='2d';
    }
    this.rs.dirty=true;
  }
  // For checks: centre, view direction (world), which parts are shown.
  state(){const d=this.cam.getWorldDirection(new THREE.Vector3());return {visible:this.group.visible,t:this.t,centre:this.cam.position.toArray(),dir:d.toArray(),flat:this.flat.visible,frustum:this.frustum.visible,
    dot2d:this.flat.getObjectByName('marker-dot-2d')?.getWorldPosition(new THREE.Vector3()).toArray()||null}}
}
