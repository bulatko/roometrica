"""Floor of projects by video against coordinate outliers (used by tools/oracle_floor_bounds.sh).

  floor_bounds_check.py outlier --root <app dir>   (б) 2pPW + a wall at (1e4, 1e4) and one 200 m away
  floor_bounds_check.py big     --root <app dir>   (в) a 60 x 60 m plan: cell ceiling kept, the floor is built
  floor_bounds_check.py areas   --root <app dir>   -> JSON {case: floor m2} of the 8 sample/diag variants
  floor_bounds_check.py same    --a <areas.json> --b <areas.json>   (г) floor areas equal within 0.1 %
Each conversion runs in its own process, which reports its time and peak memory (ru_maxrss).
"""
import argparse, json, math, os, resource, subprocess, sys, time

HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES=[(c,v) for c in ['2pPWHjMF8kU','JbrOYz25KJI','GV4ikRNXDRo','CFlpfqnn2sE'] for v in ['result.json','result_manh.json']]
FAIL=[]
def check(ok,msg):
    print(('ok ' if ok else 'FAIL ')+msg)
    if not ok: FAIL.append(msg)

def to_source(p,poly):
    """Project x/z -> service x/y (inverse of the converter's alignment)."""
    al=p['provenance']['alignment'];phi=al['rotationRad'];ox,oz=al['offset'];c,s=math.cos(phi),math.sin(phi)
    out=[]
    for x,z in poly:
        u,v=x+ox,-(z+oz);out.append((u*c-v*s,u*s+v*c))
    return out

def child(args):
    """Convert in this process: print JSON with rooms (source frame), warnings, seconds, peak RSS and raster sizes."""
    root,res_path,cloud_path,extra=args.root,args.result,args.cloud,json.loads(args.extra or '[]')
    sys.path.insert(0,root)
    from roomplan import floorplan
    from roomplan.video_service import result_to_project, read_ply
    grids=[];init=floorplan.Grid.__init__
    def spy(self,*a,**k): init(self,*a,**k);grids.append((self.h,self.w,getattr(self,'res',floorplan.RES)))
    floorplan.Grid.__init__=spy
    canv=[];esc=floorplan.escapes
    def spy_esc(bar,*a,**k): canv.append(int(math.ceil(math.hypot(*bar.shape)))+2);return esc(bar,*a,**k)
    floorplan.escapes=spy_esc
    r=json.load(open(res_path)) if res_path.endswith('.json') else json.loads(res_path)
    for a,b in extra: r['walls'].append({'a':a,'b':b,'z_floor':0.,'z_ceil':2.7})
    cloud=read_ply(open(cloud_path,'rb').read()) if cloud_path else None
    t=time.time();p,w=result_to_project(r,cloud,'x','v.mp4');dt=time.time()-t
    print(json.dumps({'rooms':[to_source(p,x['polygon']) for x in p['rooms']],'warnings':w,'sec':dt,'rss_mb':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,'grids':grids,'canvas':canv}))

def run(root,result,cloud=None,extra=None,timeout=600):
    cmd=[sys.executable,os.path.abspath(__file__),'child','--root',root,'--result',result]+(['--cloud',cloud] if cloud else [])+(['--extra',json.dumps(extra)] if extra else [])
    r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
    if r.returncode: print(r.stderr[-2000:]);raise SystemExit(f'конвертация упала: код {r.returncode}')
    return json.loads(r.stdout.strip().splitlines()[-1])

def union(rooms):
    import shapely
    from shapely.geometry import Polygon
    return shapely.union_all([Polygon(q).buffer(0) for q in rooms])

def cmd_outlier(a):
    d=os.path.join(HERE,'sample','diag','2pPWHjMF8kU');res=os.path.join(d,'result.json');cloud=os.path.join(d,'cloud.ply')
    plain=run(a.root,res,cloud)
    extra=[[[1e4,1e4],[1e4+1.,1e4]],[[200.,200.],[200.,201.]]]
    t=time.time();out=run(a.root,res,cloud,extra,timeout=300);wall=time.time()-t
    print(f'   2pPW + стены в (1e4, 1e4) и (200, 200): конвертация {out["sec"]:.1f} с (процесс {wall:.1f} с), пик памяти {out["rss_mb"]:.0f} МБ, растры {out["grids"]}; без выброса: {plain["sec"]:.1f} с, {plain["rss_mb"]:.0f} МБ, растры {plain["grids"]}')
    check(out['sec']<=30,f'конвертация с выбросом {out["sec"]:.1f} с <= 30 с')
    check(out['rss_mb']<=1536,f'пик памяти процесса {out["rss_mb"]:.0f} МБ <= 1536 МБ')
    A,B=union(plain['rooms']),union(out['rooms']);sd=A.symmetric_difference(B).area
    check(A.area>10 and sd<=.01*A.area,f'пол квартиры {B.area:.2f} м² против {A.area:.2f} м² без выброса: симметрическая разность {sd:.3f} м² ({100*sd/max(A.area,1e-9):.2f} %) <= 1 %')
    warn=[w for w in out['warnings'] if w.startswith('Стены далеко от плана')]
    print('   предупреждение:',warn[0] if warn else '—')
    check(len(warn)==1 and warn[0].count(' м)')==2,'в предупреждениях названы обе выбросные стены')
    check(not any(w.startswith('Стены далеко от плана') for w in plain['warnings']),'без выброса предупреждения о дальних стенах нет')
    return not FAIL

def cmd_big(a):
    n,s=6,10.;L=n*s
    walls=[[[0,k*s],[L,k*s]] for k in range(n+1)]+[[[k*s,0],[k*s,L]] for k in range(n+1)]
    rooms=[{'poly':[[i*s,j*s],[(i+1)*s,j*s],[(i+1)*s,(j+1)*s],[i*s,(j+1)*s]],'holes':[]} for i in range(n) for j in range(n)]
    r={'walls':[{'a':a_,'b':b_,'z_floor':0.,'z_ceil':2.7} for a_,b_ in walls],'rooms':rooms,'objects':[],'doors':[],'windows':[]}
    t=time.time();out=run(a.root,json.dumps(r),timeout=600);wall=time.time()-t
    cells=[h*w for h,w,_ in out['grids']];expect=n*n*(s-.12)**2;got=union(out['rooms']).area
    print(f'   план {L:.0f} × {L:.0f} м: растры {out["grids"]} (клеток до {max(cells) if cells else 0:,}), {out["sec"]:.1f} с, {out["rss_mb"]:.0f} МБ; помещений {len(out["rooms"])}, пол {got:.1f} м² (между стенами {expect:.1f})')
    check(cells and max(cells)<=6_000_000,f'потолок клеток соблюдён: {max(cells) if cells else 0:,} <= 6 000 000')
    check(cells and all(res>.02 for _,_,res in out['grids']),'шаг растра крупнее 2 см, а не отказ')
    check(len(out['rooms'])==n*n and abs(got-expect)<=.01*expect,f'пол построен: {len(out["rooms"])} помещений, {got:.1f} м² в 1 % от {expect:.1f}')
    return not FAIL

def box_result(walls,rooms):
    return json.dumps({'walls':[{'a':a_,'b':b_,'z_floor':0.,'z_ceil':2.7} for a_,b_ in walls],'rooms':[{'poly':q,'holes':[]} for q in rooms],'objects':[],'doors':[],'windows':[]})

def cmd_long(a):
    for L in (150.,400.):
        walls=[[[0,0],[L,0]],[[L,0],[L,2]],[[L,2],[0,2]],[[0,2],[0,0]]]
        out=run(a.root,box_result(walls,[[[0,0],[L,0],[L,2],[0,2]]]),timeout=300);got=union(out['rooms']).area if out['rooms'] else 0;expect=(L-.12)*1.88
        print(f'   план {L:.0f} × 2 м: {out["sec"]:.1f} с, пик памяти {out["rss_mb"]:.0f} МБ, растр {out["grids"]}, повёрнутый холст {out["canvas"]}²; пол {got:.1f} м² (между стенами {expect:.1f})')
        check(out['rss_mb']<=1536,f'{L:.0f} × 2 м: пик памяти {out["rss_mb"]:.0f} МБ <= 1536 МБ')
        check(out['sec']<=60,f'{L:.0f} × 2 м: {out["sec"]:.1f} с <= 60 с')
        check(len(out['rooms'])==1 and abs(got-expect)<=.03*expect,f'{L:.0f} × 2 м: пол построен, {got:.1f} м² в 3 % от {expect:.1f}')
    return not FAIL

def cmd_few(a):
    walls=[[[0,0],[4,0]],[[4,0],[4,3]],[[1e4,1e4],[1e4+1.,1e4]]]
    t=time.time();out=run(a.root,box_result(walls,[[[0,0],[4,0],[4,3],[0,3]]]),timeout=120);wall=time.time()-t
    warn=[w for w in out['warnings'] if w.startswith('Стены далеко от плана')]
    print(f'   3 стены, одна в (1e4, 1e4): {out["sec"]:.1f} с (процесс {wall:.1f} с), пик памяти {out["rss_mb"]:.0f} МБ, растр {out["grids"]}; помещений {len(out["rooms"])}; предупреждение: {warn[0] if warn else "—"}')
    check(wall<=30,f'3 стены: {wall:.1f} с <= 30 с, без исключения')
    check(out['rss_mb']<=1536,f'3 стены: пик памяти {out["rss_mb"]:.0f} МБ <= 1536 МБ')
    check(len(warn)==1 and warn[0].count(' м)')==1,'выбросная стена названа в предупреждении')
    check(all(h*w<=6_000_000 and res<=.0201 for h,w,res in out['grids']),f'растр по двум настоящим стенам, шаг 2 см: {out["grids"]}')
    return not FAIL

def cmd_areas(a):
    out={}
    for c,v in CASES:
        d=os.path.join(HERE,'sample','diag',c);r=run(a.root,os.path.join(d,v),os.path.join(d,'cloud.ply'))
        out[f'{c}/{v}']=sum(abs(sum(x[0]*y[1]-y[0]*x[1] for x,y in zip(q,q[1:]+q[:1])))/2 for q in r['rooms'])
    print(json.dumps(out))

def cmd_same(a):
    A,B=json.load(open(a.a)),json.load(open(a.b))
    for k in A:
        check(k in B and abs(B[k]-A[k])<=.001*A[k],f'{k}: пол {B.get(k,0):.3f} м² как в 1d15b75 {A[k]:.3f} (разница {100*abs(B.get(k,0)-A[k])/A[k]:.3f} %)')
    return not FAIL

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('cmd',choices=['outlier','big','long','few','areas','same','child']);ap.add_argument('--root',default=HERE)
    for k in ('result','cloud','extra','a','b'): ap.add_argument('--'+k)
    a=ap.parse_args()
    if a.cmd=='child': child(a);sys.exit(0)
    if a.cmd=='areas': cmd_areas(a);sys.exit(0)
    ok={'outlier':cmd_outlier,'big':cmd_big,'long':cmd_long,'few':cmd_few,'same':cmd_same}[a.cmd](a)
    print('FLOOR BOUNDS '+a.cmd.upper()+(' OK' if ok else f' FAIL ({len(FAIL)})'));sys.exit(0 if ok else 1)
