"""Floor of a plan by video from its walls (numpy + Pillow only).

The decoder's room contours are not consistent with its walls (they cross walls and miss corridors),
so the floor is built from the walls on a 2 cm raster and the contours only name and seed the rooms:

  barrier  = walls (+ half a thickness past each end, the corner joint) and every opening on them (closed);
  body     = slots <= THIN m between two faces (one partition the converter did not merge) are wall, not floor;
  inside   = a free cell from which at most INSIDE of 16 rays leave the plan without crossing the walls,
             gaps <= 2*SEAL m between walls sealed (a room with a missing piece of wall stays inside, the yard
             outside an L-shaped flat does not);
  floor    = inside + for each contour its largest piece between walls where at most OPEN_SIDE rays leave
             (a room whose wall is missing altogether is bounded by its contour, never beyond half-open space);
             pieces under MIN_PIECE m2 dropped;
  rooms    = each contour piece grows through the floor up to GROW m; floor still unclaimed and at least
             MIN_ROOM m2 (corridors, halls) is a room of its own, smaller leftovers join the neighbours,
             an isolated closet is a room. A room around a free-standing wall gets a slit, not floor under it.
"""
import math
import numpy as np
from PIL import Image, ImageDraw

RES=.02
MAX_CELLS=6_000_000
MAX_BYTES=800_000_000   # peak of the arrays alive at once: ~48 B per plan cell + ~8 B per cell of the rotated D x D canvases
WINDOW=3.
SPREAD_STEP=.25      # m, wall sampling for the spread window of outliers()
MAX_SPAN=1000.          # no plan is wider: walls farther than this from the densest group of walls are outliers
INSIDE=4
OPEN_SIDE=8
SEAL=.5
MIN_ROOM=1.0
MIN_PIECE=.3
THIN=.45
GROW=.8

class Grid:
    def __init__(self,walls,margin=1.,anchor=(0.,0.)):
        pts=np.array([w[k] for w in walls for k in ('a','b')],float)
        lo=pts.min(0)-margin;sx,sz=pts.max(0)+margin-lo
        # A hard ceiling on the cells: a bigger plan gets a coarser step, not a refusal.
        # Memory: escapes() rotates the barrier into D x D canvases, D = hypot(w, h), so a long thin plan costs
        # far more than w*h; the step is chosen for the biggest arrays, all at once.
        self.res=max(RES,math.sqrt(sx*sz/MAX_CELLS)*1.001,math.sqrt((48*sx*sz+8*(sx*sx+sz*sz))/MAX_BYTES)*1.001)
        # Cells on a lattice fixed to `anchor` (the project origin by default): the raster does not depend on
        # where the outermost wall happens to end.
        self.x0,self.z0=[math.floor((lo[k]+anchor[k])/self.res)*self.res-anchor[k] for k in (0,1)];sx+=lo[0]-self.x0;sz+=lo[1]-self.z0
        self.w=int(math.ceil(sx/self.res))+1;self.h=int(math.ceil(sz/self.res))+1
    def px(self,p): return ((p[0]-self.x0)/self.res-.5,(p[1]-self.z0)/self.res-.5)
    def cell(self,p):
        j,i=int(round(self.px(p)[0])),int(round(self.px(p)[1]))
        return (i,j) if 0<=i<self.h and 0<=j<self.w else None
    def canvas(self): img=Image.new('L',(self.w,self.h),0);return img,ImageDraw.Draw(img)
    def polygons(self,polys):
        img,dr=self.canvas()
        for poly in polys:
            if len(poly)>=3: dr.polygon([self.px(p) for p in poly],fill=1)
        return np.asarray(img,bool)
    def convex(self,quads):
        """Cells whose centre lies inside one of the convex quads (exact, unlike the polygon fill)."""
        out=np.zeros((self.h,self.w),bool)
        for q in quads:
            q=np.asarray(q,float);(x0,z0),(x1,z1)=q.min(0),q.max(0)
            j0,j1=max(0,int((x0-self.x0)/self.res)),min(self.w,int((x1-self.x0)/self.res)+2);i0,i1=max(0,int((z0-self.z0)/self.res)),min(self.h,int((z1-self.z0)/self.res)+2)
            if j0>=j1 or i0>=i1: continue
            X,Z=np.meshgrid(self.x0+(np.arange(j0,j1)+.5)*self.res,self.z0+(np.arange(i0,i1)+.5)*self.res);inside=np.ones(X.shape,bool)
            sign=np.sign((q[1,0]-q[0,0])*(q[2,1]-q[0,1])-(q[1,1]-q[0,1])*(q[2,0]-q[0,0])) or 1
            for k in range(len(q)):
                a,b=q[k],q[(k+1)%len(q)];inside&=sign*((b[0]-a[0])*(Z-a[1])-(b[1]-a[1])*(X-a[0]))>=0
            out[i0:i1,j0:j1]|=inside
        return out
    def point(self,c): return [round(float(self.x0+c[1]*self.res),4),round(float(self.z0+c[0]*self.res),4)]

def _axis(w):
    a=np.asarray(w['a'],float);b=np.asarray(w['b'],float);length=float(np.linalg.norm(b-a))
    d=(b-a)/max(length,1e-9);return a,d,np.array([-d[1],d[0]]),length

def wall_rect(w,extend=0.):
    a,d,n,length=_axis(w);t=w.get('thickness') or .12;h=t/2
    a0,b0=a-d*extend,a+d*(length+extend)
    return [a0+n*h,b0+n*h,b0-n*h,a0-n*h]

def barrier(grid,walls,openings,extra=()):
    """Walls with corner joints, openings (closed) and extra segments [(a, b, thickness)]."""
    byid={w['id']:w for w in walls}
    rects=[wall_rect(w,(w.get('thickness') or .12)/2) for w in walls]
    for o in openings:
        t=(byid.get(o.get('wallId')) or {}).get('thickness') or .12
        if math.dist(o['a'],o['b'])>1e-3: rects.append(wall_rect(dict(a=o['a'],b=o['b'],thickness=t)))
    for a,b,t in extra:
        if math.dist(a,b)>1e-3: rects.append(wall_rect(dict(a=a,b=b,thickness=max(t,2.5*grid.res))))
    return grid.convex(rects)

def label(mask):
    """4-connected components: (labels 1..n, 0 outside, n) by runs and union-find."""
    h,w=mask.shape;pad=np.zeros((h,w+2),np.int8);pad[:,1:-1]=mask
    d=np.diff(pad,axis=1);rs,ss=np.nonzero(d==1);_,es=np.nonzero(d==-1)
    parent=list(range(len(rs)))
    def find(x):
        while parent[x]!=x: parent[x]=parent[parent[x]];x=parent[x]
        return x
    starts=np.searchsorted(rs,np.arange(h+1))
    for r in range(1,h):
        i,ie=starts[r],starts[r+1];k,ke=starts[r-1],starts[r]
        while i<ie and k<ke:
            if ss[i]<es[k] and ss[k]<es[i]:
                a,b=find(i),find(k)
                if a!=b: parent[a]=b
            if es[i]<es[k]: i+=1
            else: k+=1
    roots={};lab=np.zeros((h,w),np.int32)
    for x in range(len(rs)):
        r=roots.setdefault(find(x),len(roots)+1);lab[rs[x],ss[x]:es[x]]=r
    return lab,len(roots)

def _shift(a,di,dj,fill=0):
    out=np.full_like(a,fill)
    out[max(di,0):a.shape[0]+min(di,0),max(dj,0):a.shape[1]+min(dj,0)]=a[max(-di,0):a.shape[0]+min(-di,0),max(-dj,0):a.shape[1]+min(-dj,0)]
    return out

def grow(lab,mask,steps):
    """Spread labels into unlabeled cells of mask, one 4-neighbour ring per step (geodesic)."""
    lab=lab.copy()
    for _ in range(steps):
        empty=mask&(lab==0)
        if not empty.any(): break
        changed=False
        for di,dj in ((1,0),(-1,0),(0,1),(0,-1)):
            s=_shift(lab,di,dj);take=empty&(s>0)
            if take.any(): lab[take]=s[take];empty&=~take;changed=True
        if not changed: break
    return lab

def dilate(mask,steps):
    """Square structuring element (2*steps+1 cells): separable max."""
    for di,dj in ((1,0),(0,1)):
        out=mask.copy()
        for k in range(1,steps+1): out|=_shift(mask,di*k,dj*k)|_shift(mask,-di*k,-dj*k)
        mask=out
    return mask

def close(mask,steps): return ~dilate(~dilate(mask,steps),steps)

def erode(mask,steps):
    for _ in range(steps): mask=mask&_shift(mask,1,0)&_shift(mask,-1,0)&_shift(mask,0,1)&_shift(mask,0,-1)
    return mask

def largest(mask):
    lab,n=label(mask)
    if not n: return mask&False
    return lab==(np.argmax(np.bincount(lab.ravel())[1:])+1)

def escapes(bar,dirs=16):
    """Per cell: of `dirs` rays from its centre, how many leave the raster without crossing the barrier."""
    h,w=bar.shape;cx,cy=w/2,h/2;D=int(math.ceil(math.hypot(w,h)))+2;img=Image.fromarray(bar.astype(np.uint8)*255)
    J,I=np.meshgrid(np.arange(w,dtype=np.float32)+.5,np.arange(h,dtype=np.float32)+.5);count=np.zeros((h,w),np.int16)
    for k in range(dirs//2):
        th=k*2*math.pi/dirs;c,s=math.cos(th),math.sin(th)
        rot=np.asarray(img.transform((D,D),Image.AFFINE,(c,s,cx-c*D/2-s*D/2,-s,c,cy+s*D/2-c*D/2),resample=Image.NEAREST),bool)
        ahead=~np.maximum.accumulate(rot[:,::-1],axis=1)[:,::-1];behind=~np.maximum.accumulate(rot,axis=1)
        u=np.clip((c*(J-cx)-s*(I-cy)+D/2).astype(int),0,D-1);v=np.clip((s*(J-cx)+c*(I-cy)+D/2).astype(int),0,D-1)
        count+=ahead[v,u];count+=behind[v,u]
    return count

def floor_mask(grid,walls,openings,contours,extra=()):
    """-> (floor mask, free mask, contour pieces [mask]) by the rule of the module docstring."""
    bar=barrier(grid,walls,openings,extra);free=~bar;esc=escapes(close(bar,int(SEAL/grid.res)))
    free&=~close(bar,int(round(THIN/2/grid.res)))  # a slot <= THIN m between two faces is wall body, not floor
    pieces=[largest(grid.polygons([c])&free) if len(c)>=3 else np.zeros_like(free) for c in contours]
    covered=np.zeros_like(free)
    for m in pieces: covered|=m
    floor=free&((esc<=INSIDE)|(covered&(esc<=OPEN_SIDE)))
    lab,n=label(floor)
    if n:
        area=np.bincount(lab.ravel(),minlength=n+1)*grid.res**2;floor&=(area>=MIN_PIECE)[lab]
    return floor,free,[m&floor for m in pieces]

def rooms_mask(grid,floor,pieces):
    """-> labels: k+1 = contour k, then the rooms without a contour."""
    lab=np.zeros(floor.shape,np.int32)
    order=sorted(range(len(pieces)),key=lambda k:-pieces[k].sum())
    for k in order: lab[pieces[k]&(lab==0)]=k+1
    lab=grow(lab,floor,int(GROW/grid.res))
    rest,n=label(floor&(lab==0));nxt=len(pieces)+1
    if n:
        area=np.bincount(rest.ravel(),minlength=n+1)*grid.res**2
        for r in range(1,n+1):
            if area[r]>=MIN_ROOM: lab[rest==r]=nxt;nxt+=1
    lab=grow(lab,floor,10**6)
    rest,n=label(floor&(lab==0))  # a closet with no neighbour to join
    for r in range(1,n+1): lab[rest==r]=nxt;nxt+=1
    return lab

def trace(mask):
    """Outer boundary of a mask as grid-corner loops [(row, col)]; the largest loop first."""
    m=np.pad(mask,1);loops=[];edges={}
    I,J=np.nonzero(m[1:-1,1:-1]);I=I+1;J=J+1
    for di,dj,(s,e) in ((-1,0,((0,0),(0,1))),(0,1,((0,1),(1,1))),(1,0,((1,1),(1,0))),(0,-1,((1,0),(0,0)))):
        sel=~m[I+di,J+dj]
        for i,j in zip(I[sel]-1,J[sel]-1):
            edges.setdefault((i+s[0],j+s[1]),[]).append((i+e[0],j+e[1]))
    while edges:
        start=next(iter(edges));loop=[start];cur=start;prev=None
        while True:
            outs=edges.get(cur)
            if not outs: break
            if len(outs)>1 and prev is not None:
                dr,dc=cur[0]-prev[0],cur[1]-prev[1]
                pref=[(dc,-dr),(dr,dc),(-dc,dr)]  # right, straight, left: hug the own cell at a pinch
                nxt=min(outs,key=lambda q:pref.index((q[0]-cur[0],q[1]-cur[1])) if (q[0]-cur[0],q[1]-cur[1]) in pref else 9)
            else: nxt=outs[0]
            outs.remove(nxt)
            if not outs: del edges[cur]
            prev,cur=cur,nxt
            if cur==start: break
            loop.append(cur)
        if len(loop)>=4: loops.append(loop)
    loops.sort(key=lambda l:-abs(_area(l)))
    return loops

def _area(loop): return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(loop,loop[1:]+loop[:1]))/2

def simplify(loop,eps=1.):
    pts=np.array(loop,float)
    if len(pts)<4: return pts
    # Split the closed loop at its two farthest-apart vertices, Douglas-Peucker each half.
    k=int(np.argmax(((pts-pts[0])**2).sum(1)))
    def dp(p):
        if len(p)<3: return p
        a,b=p[0],p[-1];ab=b-a;L=np.hypot(*ab)
        dist=np.abs(ab[0]*(p[:,1]-a[1])-ab[1]*(p[:,0]-a[0]))/L if L>0 else np.hypot(*(p-a).T)
        i=int(np.argmax(dist))
        if dist[i]<=eps: return np.array([a,b])
        return np.vstack([dp(p[:i+1])[:-1],dp(p[i:])])
    return np.vstack([dp(pts[:k+1])[:-1],dp(np.vstack([pts[k:],pts[:1]]))[:-1]])

def open_holes(mask):
    """A room around a free-standing wall: cut a one-cell slit from each hole up to the outside, so the
    single outline of the room goes around the wall instead of laying floor under it."""
    lab,n=label(~mask)
    if n<2: return mask
    mask=mask.copy();border=set(np.unique(np.concatenate([lab[0],lab[-1],lab[:,0],lab[:,-1]])))
    for k in range(1,n+1):
        if k in border: continue
        I,J=np.nonzero(lab==k);t=int(np.argmin(I));i,j=int(I[t])-1,int(J[t])
        while i>=0 and mask[i,j]: mask[i,j]=False;i-=1
    return mask

def polygon(grid,mask):
    loops=trace(open_holes(mask))
    if not loops: return None
    pts=simplify(loops[0])
    if len(pts)<3: return None
    return [[round(float(grid.x0+c*grid.res),4),round(float(grid.z0+r*grid.res),4)] for r,c in pts]

def area(poly): return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(poly,poly[1:]+poly[:1])))/2

def dedupe_doors(openings):
    """Doors at one place (parallel, within 0.25 m, overlapping half of the shorter) -> the best scored one."""
    doors=[o for o in openings if o['kind']=='door']
    rank=lambda o:(o.get('detection',{}).get('source','').startswith(('cloud','geometry'))==False,o.get('detection',{}).get('score',0),math.dist(o['a'],o['b']))
    drop=set()
    for x in sorted(doors,key=rank,reverse=True):
        if id(x) in drop: continue
        for y in doors:
            if y is x or id(y) in drop: continue
            a,b=np.asarray(x['a'],float),np.asarray(x['b'],float);L=float(np.linalg.norm(b-a))
            if L<1e-6: continue
            d=(b-a)/L;c,e=np.asarray(y['a'],float),np.asarray(y['b'],float);M=float(np.linalg.norm(e-c))
            if M<1e-6: drop.add(id(y));continue
            f=(e-c)/M
            if abs(d[0]*f[1]-d[1]*f[0])>math.sin(math.radians(15)) or abs(float(((c+e)/2-a)@np.array([-d[1],d[0]])))>.25: continue
            u0,u1=sorted((float((c-a)@d),float((e-a)@d)))
            if min(u1,L)-max(u0,0.)>=.5*min(L,M): drop.add(id(y))
    return [o for o in openings if id(o) not in drop]

def outliers(walls):
    """Ids of walls far from the plan. They take no part in the floor (one false wall 200 m away would blow the
    raster up and cut the flat to a coarse step):
      - any count of walls: an end farther than MAX_SPAN m from the centre of the wall with the most wall centres
        within MAX_SPAN of it (1-3 walls with one 10 km away: the far one goes; 2 walls far apart, a tie: the first
        wall's group stays) - a hard limit of the plan span;
      - 4 walls and more: also an end outside the window around the 10-90 % quantiles of all wall ends,
        widened by the spread of the plan and at least WINDOW m."""
    bad={w['id'] for w in walls if not np.isfinite(np.array([w['a'],w['b']],float)).all()}
    ok=[w for w in walls if w['id'] not in bad]
    if not ok: return bad
    c=np.array([(np.asarray(w['a'],float)+np.asarray(w['b'],float))/2 for w in ok]);dist=np.hypot(*(c[:,None]-c[None]).transpose(2,0,1))
    k=int(np.argmax((dist<=MAX_SPAN).sum(1)))
    bad|={w['id'] for w in ok if max(math.dist(w['a'],c[k]),math.dist(w['b'],c[k]))>MAX_SPAN}
    return bad|_spread_outliers([w for w in ok if w['id'] not in bad])

def _spread_outliers(walls):
    if len(walls)<4: return set()
    pts=np.array([w[k] for w in walls for k in ('a','b')],float)
    if not np.isfinite(pts).all(): return {w['id'] for w in walls if not np.isfinite(np.array([w['a'],w['b']],float)).all()}
    # Quantiles over points along the walls (every SPREAD_STEP m), not over the ends: a plan of a few long walls around
    # the living room and many short ones in a bathroom would otherwise put the long walls outside the window.
    along=[np.asarray(w['a'],float)+(np.asarray(w['b'],float)-np.asarray(w['a'],float))*t for w in walls
           for t in np.linspace(0,1,max(2,int(math.dist(w['a'],w['b'])/SPREAD_STEP)+1))]
    q=np.array(along) if along else pts
    lo,hi=np.percentile(q,10,axis=0),np.percentile(q,90,axis=0);pad=np.maximum(WINDOW,hi-lo);lo,hi=lo-pad,hi+pad
    return {w['id'] for w in walls if any(((np.asarray(w[k],float)<lo)|(np.asarray(w[k],float)>hi)).any() for k in ('a','b'))}

def rooms(walls,openings,contours,skip=(),anchor=(0.,0.)):
    """-> [(polygon, contour index or None)] of the floor between walls (walls with ids in skip left out)."""
    walls=[w for w in walls if w['id'] not in skip];openings=[o for o in openings if o.get('wallId') not in skip]
    if not walls: return []
    grid=Grid(walls,anchor=anchor);floor,_,pieces=floor_mask(grid,walls,openings,contours)
    lab=rooms_mask(grid,floor,pieces);out=[]
    for k in range(1,int(lab.max())+1):
        m=lab==k
        if m.sum()*grid.res**2<.05: continue
        poly=polygon(grid,m)
        if poly and area(poly)>=.05: out.append((poly,k-1 if k<=len(contours) else None))
    return out
