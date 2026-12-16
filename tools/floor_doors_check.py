"""Floor and doors of projects by video against their walls (used by tools/oracle_floor_doors.sh).

  floor_doors_check.py synth  --root <app dir>          -> synthetic plans (б)
  floor_doors_check.py real   --root <app dir> [--png <dir> --tag <before|after>] [--compare]   (в)

Metric "inside the walls" (independent of roomplan/floorplan.py): W = project walls (flat ends) + every
opening as a closed piece of its wall; a cell of a 5 cm grid outside W is inside when at most 4 of 16 rays
from its centre leave the plan (30 m) without crossing W. A missing piece of wall leaves a cell
inside as long as it is seen under <= 90 degrees, so a room with a gap stays inside and the yard
outside an L-shaped flat does not. Rays stop at the walls sealed by a 0.5 m closing (the floordoor.py
rule); the band the sealing adds (doorways, corner gaps, notches <= 1 m by the outer face) is neutral: neither
inside nor outside, its area is printed. A slot <= 0.45 m between two faces (one partition the converter did not merge) is wall body. Areas on the same raster: floor outside = floor \\ inside,
holes = inside \\ W \\ floor, both relative to the floor area.
"""
import argparse, json, math, os, sys
import numpy as np

CASES=['2pPWHjMF8kU','JbrOYz25KJI','GV4ikRNXDRo','CFlpfqnn2sE']
VERSIONS=['result.json','result_manh.json']
HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAIL=[]
def check(ok,msg):
    print(('ok ' if ok else 'FAIL ')+msg)
    if not ok: FAIL.append(msg)

def converter(root):
    sys.path.insert(0,root)
    from roomplan.video_service import result_to_project, read_ply
    return result_to_project, read_ply

def rect(a,b,t):
    a=np.asarray(a,float);b=np.asarray(b,float);L=np.linalg.norm(b-a)
    if L<1e-6: return None
    d=(b-a)/L;n=np.array([-d[1],d[0]])*t/2
    return [a+n,b+n,b-n,a-n]

def blockers(p,joint=False):
    """Wall boxes (joint: + half a thickness past each end, so walls meeting at a corner leave no crack) and openings."""
    byid={w['id']:w for w in p['walls']}
    def ext(w):
        a,b=np.asarray(w['a'],float),np.asarray(w['b'],float);L=np.linalg.norm(b-a);d=(b-a)/max(L,1e-9)*w['thickness']/2
        return (a-d,b+d) if joint else (a,b)
    out=[rect(*ext(w),w['thickness']) for w in p['walls']]
    out+=[rect(o['a'],o['b'],byid.get(o['wallId'],{}).get('thickness',.12)) for o in p['openings']]
    return [r for r in out if r is not None]

class Raster:
    def __init__(self,p,res):
        pts=np.array([w[k] for w in p['walls'] for k in 'ab']+[v for r in p['rooms'] for v in r['polygon']],float)
        self.x0,self.z0=pts.min(0)-1.5;x1,z1=pts.max(0)+1.5;self.res=res
        self.w=int((x1-self.x0)/res)+1;self.h=int((z1-self.z0)/res)+1
    def draw(self,polys):
        """Cells whose centre is inside one of the polygons."""
        import shapely
        from shapely.geometry import Polygon
        g=shapely.union_all([q if hasattr(q,'geom_type') else Polygon(q).buffer(0) for q in polys if hasattr(q,'geom_type') or len(q)>=3]);C=self.centres()
        return shapely.contains_xy(g,C[...,0],C[...,1])
    def centres(self):
        J,I=np.meshgrid(np.arange(self.w),np.arange(self.h));return np.stack([self.x0+(J+.5)*self.res,self.z0+(I+.5)*self.res],-1)

def inside_walls(p,res=.05,dirs=16,reach=30.,max_escape=4):
    R=Raster(p,res);bl=blockers(p,joint=True);W=R.draw(bl)
    sealed=_closed(bl,SEAL)[0]  # gaps <= 2*SEAL m between walls are sealed, as in sample/diag/floordoor.py
    rings=[g.exterior for g in getattr(sealed,'geoms',[sealed])]+[h for g in getattr(sealed,'geoms',[sealed]) for h in g.interiors]
    segs=np.array([(c[k],c[k+1]) for r in rings for c in [np.asarray(r.coords)[:,:2]] for k in range(len(c)-1)])  # M x 2 x 2
    A=segs[:,0];E=segs[:,1]-segs[:,0]
    C=R.centres().reshape(-1,2);todo=~W.ravel();esc=np.zeros(len(C),int)
    idx=np.nonzero(todo)[0]
    for ang in np.arange(dirs)*2*math.pi/dirs:
        d=np.array([math.cos(ang),math.sin(ang)])
        for c in range(0,len(idx),4000):
            P=C[idx[c:c+4000]]
            # p + s d = a + t e  ->  s = cross(a-p, e)/cross(d, e), t = cross(a-p, d)/cross(d, e)
            den=d[0]*E[:,1]-d[1]*E[:,0]
            ap=A[None]-P[:,None]
            s=(ap[...,0]*E[None,:,1]-ap[...,1]*E[None,:,0])/np.where(np.abs(den)<1e-12,np.nan,den)[None]
            t=(ap[...,0]*d[1]-ap[...,1]*d[0])/np.where(np.abs(den)<1e-12,np.nan,den)[None]
            with np.errstate(invalid='ignore'): hit=((s>0)&(s<reach)&(t>=0)&(t<=1)).any(1)
            esc[idx[c:c+4000]]+=~hit
    inside=(esc<=max_escape).reshape(W.shape)&~W
    return R,inside,W,R.draw([sealed])

THIN=.45
SEAL=.5
def _closed(polys,r):
    import shapely
    from shapely.geometry import Polygon
    return [shapely.union_all([Polygon(q) for q in polys]).buffer(r,join_style=2).buffer(-r,join_style=2)]

def floor_metrics(p,res=.05):
    F,inside,_,S=inside_walls(p,res)
    floor=F.draw([r['polygon'] for r in p['rooms']]);W=F.draw(blockers(p))
    Wb=F.draw(_closed(blockers(p),THIN/2))  # wall body: a slot <= THIN m between two scanned faces is the wall, not a room
    cell=res*res;fa=floor.sum()*cell
    neutral=S&~W  # what the sealing added: doorways, corner gaps, notches <= 1 m by the outer face - neither inside nor out
    out=(floor&~inside&~W&~neutral).sum()*cell+(floor&W).sum()*cell  # floor under a wall is not between walls either
    holes=(inside&~Wb&~floor&~neutral).sum()*cell
    return dict(floor=fa,inside=(inside&~W).sum()*cell,neutral=neutral.sum()*cell,out=out,holes=holes,floor_mask=floor,inside_mask=inside,W=W,Wb=Wb,R=F)

def their_metric(p):
    """The orchestrator's sample/diag/floordoor.py metric (closing 0.5 m), for comparison on 2pPW."""
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union
    W=unary_union([LineString([w['a'],w['b']]).buffer(w['thickness']/2,cap_style=2) for w in p['walls']])
    F=unary_union([Polygon(r['polygon']).buffer(0) for r in p['rooms']])
    minx,miny,maxx,maxy=W.bounds;closed=W.buffer(.5).buffer(-.5+1e-3)
    outer=box(minx-1,miny-1,maxx+1,maxy+1).difference(closed)
    ext=max(outer.geoms,key=lambda g:g.area) if outer.geom_type=='MultiPolygon' else outer
    interior=box(minx-1,miny-1,maxx+1,maxy+1).difference(ext).difference(W)
    return dict(floor=F.area,inside=interior.area,out=F.difference(interior.buffer(.05)).area,holes=interior.difference(F).area)

def doors(p): return [o for o in p['openings'] if o['kind']=='door']

def build(root,case,version):
    to_project,read_ply=converter(root)
    d=os.path.join(HERE,'sample','diag',case)
    r=json.load(open(os.path.join(d,version)));cloud=read_ply(open(os.path.join(d,'cloud.ply'),'rb').read())
    p,w=to_project(r,cloud,case,'v.mp4');return r,p,w

def picture(case,version,p,m,path,title):
    import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
    R=m['R'];img=np.ones(m['W'].shape+(3,))
    img[m['Wb']]=(.75,.75,.75);img[m['inside_mask']&~m['Wb']&~m['floor_mask']]=(1,.85,.63);img[m['floor_mask']]=(.44,.66,.86);img[m['floor_mask']&~m['inside_mask']]=(.9,.2,.2);img[m['W']]=(0,0,0)
    fig,ax=plt.subplots(figsize=(9,9));ax.imshow(img,origin='lower',extent=(R.x0,R.x0+R.w*R.res,R.z0,R.z0+R.h*R.res))
    for r in p['rooms']:
        q=np.array(r['polygon']+[r['polygon'][0]]);ax.plot(q[:,0],q[:,1],color='#1f4e79',lw=1)
        ax.text(*np.mean(r['polygon'],0),r['name'].replace(' · ','\n'),fontsize=7,ha='center')
    for o in p['openings']:
        geo=o.get('detection',{}).get('source','').startswith('geometry')
        ax.plot([o['a'][0],o['b'][0]],[o['a'][1],o['b'][1]],color=('#00a000' if geo else 'orange') if o['kind']=='door' else 'deepskyblue',lw=5)
    ax.set_aspect('equal');ax.set_title(title,fontsize=9);fig.savefig(path,dpi=80,bbox_inches='tight');plt.close(fig)

def eval_case(job):
    root,c,v,png,tag,compare=job
    r,p,_=build(root,c,v);m=floor_metrics(p)
    tract=sum(abs(sum(x[0]*y[1]-y[0]*x[1] for x,y in zip(q,q[1:]+q[:1])))/2 for q in ([pt[:2] for pt in rm['poly']] for rm in r['rooms']))
    fa=m['floor'];out=dict(floor=fa,tract=tract,inside=m['inside'],neutral=m['neutral'],out=m['out'],holes=m['holes'],rooms=len(p['rooms']),doors=len(doors(p)))
    if png: picture(c,v,p,m,os.path.join(png,f'{c}_{v.split(".")[0]}_{tag}.png'),f'{c} {v} · {tag}: пол {fa:.1f} м², вне стен {100*m["out"]/fa:.1f}% (красн.), дыры {100*m["holes"]/fa:.1f}% (оранж.; серое — тело стены)')
    if compare: out['their']=their_metric(p)
    return out

def cmd_real(a):
    from concurrent.futures import ProcessPoolExecutor
    jobs=[(a.root,c,v,a.png,a.tag,a.compare and c=='2pPWHjMF8kU') for c in CASES for v in VERSIONS]
    with ProcessPoolExecutor(min(4,os.cpu_count() or 1)) as ex: results=list(ex.map(eval_case,jobs))
    for (_,c,v,*_),m in zip(jobs,results):
        key=f'{c}/{v}';fa=m['floor'];tract=m['tract']
        print(f'   {key}: пол {fa:.1f} м² (контуры {tract:.1f}), внутри стен {m["inside"]:.1f} (нейтр. полоса {m["neutral"]:.1f}), вне стен {m["out"]:.2f} ({100*m["out"]/fa:.1f}%), дыры {m["holes"]:.2f} ({100*m["holes"]/fa:.1f}%), помещений {m["rooms"]}, дверей {m["doors"]}')
        check(m['out']<=.02*fa,f'{key}: пол вне стен {100*m["out"]/fa:.1f}% <= 2%')
        check(m['holes']<=.02*fa,f'{key}: дыры внутри стен {100*m["holes"]/fa:.1f}% <= 2%')
        check(abs(fa-tract)<=.15*tract,f'{key}: площадь пола {fa:.1f} в ±15% от контуров {tract:.1f}')
        if 'their' in m:
            t=m['their']
            print(f'   сверка метрик {key}: моя «внутри стен» {m["inside"]:.1f} м², вне стен {m["out"]:.2f}, дыры {m["holes"]:.2f}; floordoor.py (замыкание 0.5 м): внутри {t["inside"]:.1f}, вне стен {t["out"]:.2f}, дыры {t["holes"]:.2f}')
    return not FAIL

def synth_result(walls,rooms):
    return {'walls':[{'a':list(a),'b':list(b),'z_floor':0.,'z_ceil':2.7} for a,b in walls],'rooms':[{'poly':[list(v) for v in q],'holes':[]} for q in rooms],'objects':[],'doors':[],'windows':[]}

def cmd_synth(a):
    to_project,_=converter(a.root)
    def proj(walls,rooms):
        p,_=to_project(synth_result(walls,rooms),None,'synth','s.mp4')
        al=p['provenance']['alignment'];check(abs(al['rotationRad'])<1e-9,'синтетика без поворота плана')
        ox,oz=al['offset'];back=lambda q:(q[0]+ox,-(q[1]+oz))  # project x/z -> source x/y
        return p,back
    box=lambda x0,y0,x1,y1:[(x0,y0),(x1,y0),(x1,y1),(x0,y1)]
    outer=[((0,0),(8,0)),((8,0),(8,3)),((8,3),(0,3)),((0,3),(0,0))]
    def bbox(p,back,name):
        r=[x for x in p['rooms'] if x['name'].startswith(name+' ')][0];q=np.array([back(v) for v in r['polygon']]);return q.min(0),q.max(0),r
    # 1. Two rooms, 0.9 m gap in the common wall: floor up to every wall face, the rooms meet in the gap, no door is invented
    p,back=proj(outer+[((4,0),(4,1.)),((4,1.9),(4,3))],[box(0,0,4,3),box(4,0,8,3)])
    check(not doors(p),f'зазор 0.9 м: автоматических дверей нет ({len(doors(p))})')
    check(len(p['rooms'])==2,f'зазор 0.9 м: два помещения ({len(p["rooms"])})')
    for name,(x0,x1),(inner,outer_x) in (('Помещение 1',(0,4),(1,0)),('Помещение 2',(4,8),(0,1))):
        lo,hi,r=bbox(p,back,name);far=(lo[0],x0+.06) if outer_x==0 else (hi[0],x1-.06);mid_x=hi[0] if inner else lo[0]
        check(abs(far[0]-far[1])<=.03 and abs(lo[1]-.06)<=.03 and abs(hi[1]-2.94)<=.03 and 3.91<=mid_x<=4.09,f'{name}: пол вплотную к стенам ({lo.round(3)} – {hi.round(3)}; внешние грани x={far[1]:.2f}, y=0.06…2.94, общая стена 3.94…4.06)')
    total=sum(abs(sum(x[0]*y[1]-y[0]*x[1] for x,y in zip(q,q[1:]+q[:1])))/2 for q in (r['polygon'] for r in p['rooms']))
    check(abs(total-(2*3.88*2.88+.12*.9))<=.2,f'зазор 0.9 м: пол {total:.2f} м² = между стенами {2*3.88*2.88+.12*.9:.2f}')
    # 2. 2.0 m gap: an open passage, no door
    p,back=proj(outer+[((4,0),(4,.5)),((4,2.5),(4,3))],[box(0,0,4,3),box(4,0,8,3)])
    check(len(p['rooms'])==2,f'зазор 2.0 м: два помещения ({len(p["rooms"])})')
    # 3. Corridor between walls without a contour
    walls=[((0,0),(4,0)),((4,0),(4,7)),((4,7),(0,7)),((0,7),(0,0)),((0,3),(4,3)),((0,4.2),(4,4.2))]
    p,back=proj(walls,[box(0,0,4,3),box(0,4.2,4,7)])
    cor=[r for r in p['rooms'] if all(3<back(v)[1]<4.2 for v in r['polygon'])]
    print('   коридор: помещения',[(r['name'],round(float(np.mean([back(v)[1] for v in r['polygon']])),2)) for r in p['rooms']])
    check(len(cor)==1 and len(p['rooms'])==3,f'коридор без контура -> отдельное помещение ({len(cor)} из {len(p["rooms"])})')
    if cor:
        q=cor[0]['polygon'];ar=abs(sum(x[0]*y[1]-y[0]*x[1] for x,y in zip(q,q[1:]+q[:1])))/2
        check(abs(ar-3.88*1.08)<.15,f'коридор: пол {ar:.2f} м² (между стенами {3.88*1.08:.2f})')
    # 4. A contour 0.5 m past a wall
    p,back=proj([((0,0),(4,0)),((4,0),(4,3)),((4,3),(0,3)),((0,3),(0,0))],[box(0,0,4.5,3)])
    lo,hi,_=bbox(p,back,'Помещение 1')
    check(hi[0]<=3.94+.025 and len(p['rooms'])==1,f'контур за стеной на 0.5 м: пол до x={hi[0]:.3f} (грань стены 3.94)')
    return not FAIL

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('cmd',choices=['synth','real']);ap.add_argument('--root',default=HERE)
    ap.add_argument('--png');ap.add_argument('--tag',default='after');ap.add_argument('--compare',action='store_true')
    a=ap.parse_args()
    ok=cmd_synth(a) if a.cmd=='synth' else cmd_real(a)
    print('FLOOR DOORS '+a.cmd.upper()+(' OK' if ok else f' FAIL ({len(FAIL)})'));sys.exit(0 if ok else 1)
