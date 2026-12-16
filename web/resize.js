// Resize handles of a piece of furniture (2D plan and 3D): pure math, no three.js, so node tests can import it.
// Object frame: yaw r about +Y; local x = width (size[0]), local z = depth (size[2]), y = height (size[1]) from the bottom (position[1]).
// world = position + (lx*cos r + lz*sin r, -lx*sin r + lz*cos r)  (the same as three.js rotation.y and normalizePlacement).
export const MIN_SIZE=.05;
// 8 footprint handles: sx, sz in {-1,0,1} (0 = middle of a side) + 'top' (height, 3D only); a wall-mounted object has only 1,0 and -1,0.
export const HANDLES=[[-1,-1],[0,-1],[1,-1],[1,0],[1,1],[0,1],[-1,1],[-1,0]].map(([sx,sz])=>({key:`${sx},${sz}`,sx,sz}));
export const TOP={key:'top',top:true};
const rot=r=>[Math.cos(r||0),Math.sin(r||0)];
export function toWorld(o,lx,lz){const [c,s]=rot(o.rotation);return [o.position[0]+lx*c+lz*s,o.position[2]-lx*s+lz*c]}
export function toLocal(o,dx,dz){const [c,s]=rot(o.rotation);return [dx*c-dz*s,dx*s+dz*c]}  // a world vector in the object's axes
// World points of the handles: footprint ones at height y (default the top of the object), the top one at the top centre.
// A wall-mounted object has no depth handles (its back stays on the wall; depth is set in the inspector): only the two width handles.
export const handlesOf=o=>o.mount==='wall'?HANDLES.filter(H=>H.sz===0):HANDLES;
export function handlePoints(o,{top=false,y}={}){
 const h=y??o.position[1]+o.size[1],pts=handlesOf(o).map(H=>{const [x,z]=toWorld(o,H.sx*o.size[0]/2,H.sz*o.size[2]/2);return {...H,p:[x,h,z]}});
 if(top)pts.push({...TOP,p:[o.position[0],o.position[1]+o.size[1],o.position[2]]});
 return pts;
}
// New size and position of `start` (the object when the drag began) for handle `h` moved by the world vector delta=[dx,dy,dz]
// (dy is used only by the top handle). The opposite side / corner stays; the bottom stays; a wall-mounted object keeps its back
// (local -z) on the wall. proportional (Shift): all three axes in one ratio. Every axis >= min.
export function resizeObject(start,h,delta,{proportional=false,min=MIN_SIZE}={}){
 const s0=start.size,[w0,h0,d0]=s0,wall=start.mount==='wall';
 let size;
 if(h.top){
  const hh=Math.max(min,h0+delta[1]);
  if(proportional){const k=Math.max(hh/h0,...s0.map(v=>min/v));size=s0.map(v=>v*k)}else size=[w0,hh,d0];
 }else{
  const [lx,lz]=toLocal(start,delta[0],delta[2]);
  if(proportional){
   // ratio along the line from the fixed corner/side through the handle
   const ax=h.sx?w0:0,az=h.sz?d0:0,k0=1+((h.sx*lx)*ax+(h.sz*lz)*az)/(ax*ax+az*az);
   const k=Math.max(k0,...s0.map(v=>min/v));size=s0.map(v=>v*k);
  }else size=[h.sx?Math.max(min,w0+h.sx*lx):w0,h0,h.sz?Math.max(min,d0+h.sz*lz):d0];
 }
 // shift of the centre in local axes: the side opposite to the handle stays; without a handle on an axis the centre stays on it,
 // except a wall-mounted object, whose back stays on the wall
 const sx=h.top?0:h.sx,sz=h.top?0:h.sz;
 const cx=sx*(size[0]-w0)/2,cz=wall?(size[2]-d0)/2:sz*(size[2]-d0)/2;
 const [x,z]=toWorld(start,cx,cz);
 return {size,position:[x,start.position[1],z]};
}
