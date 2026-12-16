#!/usr/bin/env python3
"""Demo project: walls and rooms from the standard converter, furniture replaced by fitted CAD models.

Usage: build_demo_project.py --result result.json --cad CAD_DIR --video v.mp4 --source-url URL --name NAME --out project.zip [--cloud cloud.ply] [--poses poses.json]

The converter needs the cloud of the run: without it the floor comes from the walls and lands about 25 cm too low. By default
cloud.ply next to result.json is used; a local run has none there, so give --cloud from the branch chosen in combo/combo.json
(field selected): combo/runs/<branch>/work_ls1280_fps30/cloud.ply, or work_ls1280_fps30/cloud.ply for base.
The project archive goes to tools/install_demo.sh <project.zip> <video.mp4> <slug> [--default].

CAD_DIR/cad_objects.json holds T (model -> world of result.json, Z up, metres) per object and a GLB in model
coordinates (Y up, T not baked). The app places a GLB by web/scene.js loadAsset: it centres the Box3 of the file,
scales by axis to o.size, lifts by half the height, then applies o.position and a turn o.rotation about Y. So a T is
expressible when, in project axes, it is R_y(theta)*diag(s) + t; anything else (mirror, shear, tilt) is refused.
The video is referenced by file name only (project.demoVideo): tools/install_demo.sh copies it next to the project.
--poses (scene_<id>/poses.json of the run, roomplan-scene/1) adds project.cameraTrack: per posed tract frame NNNNNN.jpg the
time t=(N-1)/fps in the video, the camera centre p in project axes, the rotation q camera -> project ([x,y,z,w], OpenCV camera
axes) and the intrinsics of the frames. The world of the poses is the world of result.json; it goes to the project by the
converter's own mapping (provenance.alignment, project_matrix). web/camview.js renders the model with this camera beside the video.
"""
import argparse
import base64
import hashlib
import json
import math
import re
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from roomplan.model import validate_project  # noqa: E402
from roomplan.storage import save_project  # noqa: E402
from roomplan.video_service import CLASS_NAME, NOT_FURNITURE, read_ply, result_to_project  # noqa: E402

MAX_ERROR_M=.02
EPS_DIM=1e-7  # same threshold as loadAsset: a flat axis keeps scale 1
MIN_SIZE=.001  # validate_project
MAX_BELOW_FLOOR=.10  # validate_project: a fitted model may sink into the floor by this much, deeper is a bad fit
MATCH_RADIUS_M=.5
MAX_REFUSED=.2  # share of objects with a GLB that may stay without their model before the build fails
CAD_CLASS={'shelf':'bookshelf','trash can':'garbagebin','kitchen counter':'counter'}  # CAD category -> class of result.json
EXTRA_NAME={'nightstand':'Тумбочка'}
PLACEHOLDER_HOSTS={'example.com','example.org','example.net','localhost','127.0.0.1'}
GLB_MIME='model/gltf-binary'
FILE_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,150}')

def project_matrix(al):
    """World of result.json -> project axes, the mapping recorded by the converter in provenance.alignment."""
    phi,(ox,oz),floor=al['rotationRad'],al['offset'],al['floorZ']  # alignment
    c,s=math.cos(phi),math.sin(phi)
    return np.array([[c,s,0.,-ox],[0.,0.,1.,-floor],[s,-c,0.,-oz],[0.,0.,0.,1.]])

def quaternion(R):
    """Rotation matrix -> unit quaternion [x,y,z,w]."""
    t=np.trace(R)
    if t>0: w=math.sqrt(1+t)/2;x,y,z=(R[2,1]-R[1,2])/(4*w),(R[0,2]-R[2,0])/(4*w),(R[1,0]-R[0,1])/(4*w)
    else:
        i=int(np.argmax(np.diag(R)));j,k=(i+1)%3,(i+2)%3;r=math.sqrt(max(0.,1+R[i,i]-R[j,j]-R[k,k]))/2;v=[0.,0.,0.];v[i]=r
        v[j]=(R[j,i]+R[i,j])/(4*r);v[k]=(R[k,i]+R[i,k])/(4*r);w=(R[k,j]-R[j,k])/(4*r);x,y,z=v
    q=np.array([x,y,z,w]);q/=np.linalg.norm(q)
    return q if q[3]>=0 else -q

def camera_track(poses,M,fps=30.):
    """poses.json (T_cw: world of result.json -> OpenCV camera) -> project.cameraTrack in project axes via M (project_matrix)."""
    cam=poses.get('camera') or {};K=cam.get('K');W,H=cam.get('width'),cam.get('height')
    if not (isinstance(K,list) and len(K)==3 and isinstance(W,int) and isinstance(H,int) and W>0 and H>0): raise ValueError('--poses: нет camera.K / width / height')
    fx,fy,cx,cy=float(K[0][0]),float(K[1][1]),float(K[0][2]),float(K[1][2])
    if not all(map(math.isfinite,(fx,fy,cx,cy))) or fx<=0 or fy<=0: raise ValueError('--poses: неверные интринсики')
    Mi=np.linalg.inv(M);frames=[]
    for f in poses.get('frames') or []:
        m=re.fullmatch(r'(\d+)\.jpg',str(f.get('name','')));T=np.asarray(f.get('T_cw'),dtype=np.float64)
        if not m or T.shape!=(4,4) or not np.isfinite(T).all(): raise ValueError(f'--poses: кадр {f.get("name")!r} без позы T_cw 4x4')
        Tcp=T@Mi;R=Tcp[:3,:3].T;c=-R@Tcp[:3,3]  # project -> camera; R: camera -> project; c: camera centre in the project
        frames.append({'t':round((int(m[1])-1)/fps,6),'p':[round(float(v),5) for v in c],'q':[round(float(v),7) for v in quaternion(R)]})
    if not frames: raise ValueError('--poses: нет кадров с позой')
    frames.sort(key=lambda f:f['t'])
    return {'version':1,'source':f'poses.json {poses.get("format","")} {poses.get("job","")} {poses.get("work","")}'.strip(),
            'convention':'frames[].t — секунды видео (кадр NNNNNN.jpg тракта: (N-1)/fps); p — центр камеры в осях проекта (x/z — план, y вверх, м); q — поворот камера -> проект [x,y,z,w], оси камеры OpenCV (x вправо, y вниз, z вперёд)',
            'fps':fps,'intrinsics':{'width':W,'height':H,'fx':round(fx,4),'fy':round(fy,4),'cx':round(cx,4),'cy':round(cy,4)},
            'worldToProject':[[round(float(v),7) for v in row] for row in M],'frames':frames}

def _glb_json(raw):
    if len(raw)<20 or raw[:4]!=b'glTF': raise ValueError('не GLB')
    length,kind=struct.unpack('<I4s',raw[12:20])
    if kind!=b'JSON': raise ValueError('в GLB нет JSON-блока')
    return json.loads(raw[20:20+length])

def _node_matrix(node):
    if 'matrix' in node: return np.array(node['matrix'],dtype=np.float64).reshape(4,4).T
    x,y,z,w=node.get('rotation',[0.,0.,0.,1.]);S=np.diag([*node.get('scale',[1.,1.,1.]),1.]);M=np.eye(4)
    M[:3,:3]=[[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]
    M[:3,3]=node.get('translation',[0.,0.,0.])
    return M@S

def glb_bounds(raw):
    """Box3.setFromObject(gltf.scene) of three.js: per primitive, the accessor box through the node matrix, joined."""
    gltf=_glb_json(raw);lo,hi=np.full(3,np.inf),np.full(3,-np.inf)
    def walk(index,parent):
        nonlocal lo,hi
        node=gltf['nodes'][index];M=parent@_node_matrix(node)
        if 'mesh' in node:
            for prim in gltf['meshes'][node['mesh']]['primitives']:
                acc=gltf['accessors'][prim['attributes']['POSITION']]
                if 'min' not in acc or 'max' not in acc or acc.get('componentType')!=5126: raise ValueError('POSITION без min/max или не float')
                a,b=np.array(acc['min'],dtype=np.float64),np.array(acc['max'],dtype=np.float64)
                corners=np.array([[x,y,z,1.] for x in (a[0],b[0]) for y in (a[1],b[1]) for z in (a[2],b[2])])
                pts=(M@corners.T).T[:,:3];lo=np.minimum(lo,pts.min(0));hi=np.maximum(hi,pts.max(0))
        for child in node.get('children',[]): walk(child,M)
    for root in gltf['scenes'][gltf.get('scene',0)]['nodes']: walk(root,np.eye(4))
    if not np.isfinite(lo).all(): raise ValueError('в GLB нет геометрии')
    return lo,hi

def place_object(T,lo,hi,M):
    """-> position, rotation, size for loadAsset so that its result equals M*T*v; plus the worst leftover in metres."""
    Tp=M@np.asarray(T,dtype=np.float64)
    if Tp.shape!=(4,4) or not np.isfinite(Tp).all(): raise ValueError('T — не конечная матрица 4×4')
    L=Tp[:3,:3];s=np.linalg.norm(L,axis=0)
    if (s<1e-9).any(): raise ValueError('вырожденный масштаб в T')
    if np.linalg.det(L)<=0: raise ValueError('T зеркальна: приложение масштабирует только положительно')
    theta=math.atan2(L[0,2]/s[2]-L[2,0]/s[0],L[0,0]/s[0]+L[2,2]/s[2])
    rotation=theta  # rotation sign
    dims=hi-lo;centre=(lo+hi)/2
    size=np.maximum(dims*s,MIN_SIZE)
    used=np.array([size[i]/dims[i] if dims[i]>EPS_DIM else 1. for i in range(3)])  # what loadAsset will apply
    height=dims[1]*used[1]
    # Residual against the true theta: what R_y*diag cannot express (shear, tilt) over the corners of the model.
    R=np.array([[math.cos(theta),0.,math.sin(theta)],[0.,1.,0.],[-math.sin(theta),0.,math.cos(theta)]])
    corners=np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])-centre
    error=float(np.linalg.norm(L@corners.T-R@np.diag(used)@corners.T,axis=0).max())
    if error>MAX_ERROR_M: raise ValueError(f'T не сводится к повороту вокруг вертикали и масштабу по осям модели: остаток {error*100:.1f} см')
    x,y,z=(Tp@np.append(centre,1.))[:3]
    y-=height/2
    if y<-MAX_BELOW_FLOOR: raise ValueError(f'модель ниже пола на {-y*100:.0f} см')
    return dict(position=[round(float(x),4),round(float(y),4),round(float(z),4)],rotation=round(float(rotation),5),size=[round(float(v),4) for v in size]),error,max(0.,-y)

def mp4_duration(path):
    """Seconds from moov/mvhd, or None. Top-level boxes only need their headers, so a large file is not read."""
    with open(path,'rb') as f:
        size=f.seek(0,2);pos=0
        while pos+8<=size:
            f.seek(pos);n,kind=struct.unpack('>I4s',f.read(8));head=8
            if n==1: n=struct.unpack('>Q',f.read(8))[0];head=16
            elif n==0: n=size-pos
            if n<head: return None
            if kind==b'moov':
                body=f.read(n-head);i=body.find(b'mvhd')
                if i<0 or i+24>len(body): return None
                version=body[i+4]
                scale,dur=struct.unpack('>IQ',body[i+24:i+36]) if version==1 else struct.unpack('>II',body[i+16:i+24])
                return round(dur/scale,2) if scale else None
            pos+=n
    return None

def cad_class(item):
    name=str(item.get('category','')).strip().lower();return CAD_CLASS.get(name,name)

def item_centre(item):
    box=item.get('box') if isinstance(item.get('box'),dict) else {}
    if box.get('center'): return np.array(box['center'],dtype=np.float64)
    return np.array(item['T'],dtype=np.float64)[:3,3] if item.get('T') else None

def match_cad(items,objects):
    """CAD objects -> result.json objects by geometry: same class, nearest centre in plan within 0.5 m, one to one.
    CAD idx numbers its own output after its rules, so it says nothing about the object's id. -> {idx: result id}."""
    pairs=[]
    for item in items:
        c=item_centre(item)
        if c is None: continue
        for k,o in enumerate(objects):
            if isinstance(o,dict) and o.get('class')==cad_class(item) and isinstance(o.get('center'),list):
                d=float(np.hypot(*(c[:2]-np.array(o['center'][:2],dtype=np.float64))))
                if d<=MATCH_RADIUS_M: pairs.append((d,item['idx'],o.get('id',k)))
    out,used={},set()
    for _,idx,oid in sorted(pairs,key=lambda p:p[0]):
        if idx not in out and oid not in used: out[idx]=oid;used.add(oid)
    return out

def box_object(item,M,al,oid,source):
    """A CAD object that has neither a usable model nor converter furniture: its fitted box, so it is not lost."""
    b=item.get('box')
    if not isinstance(b,dict) or not b.get('center') or not b.get('size'): return None
    cx,cy,cz=b['center'];sx,sy,sz=b['size']
    X,Y,Z=(M@np.array([cx,cy,cz-sz/2,1.]))[:3]
    cls=cad_class(item)
    return dict(id=oid,name=f'{EXTRA_NAME.get(cls,CLASS_NAME.get(cls,cls))} · габарит',color='#a7aca0',catalogId='custom',kind='custom',mount='floor',
                position=[round(float(X),4),round(float(max(Y,0.)),4),round(float(Z),4)],rotation=round(float(b.get('yaw') or 0.)-al['rotationRad'],5),
                size=[round(max(float(v),.01),4) for v in (sx,sz,sy)],detection={'class':cls,'score':item.get('score'),'source':'CAD','sourceId':source})

def build(result_path,cad_dir,video,url,name,cloud_path=None,poses_path=None):
    """-> (project, report). Raises ValueError naming the object when a model cannot be placed."""
    if not re.match(r'https?://[^\s]+$',url,re.I): raise ValueError('--source-url: нужен адрес http(s)')
    if len(name.strip())<3 or not re.search(r'\w',name): raise ValueError('--name: нужно осмысленное название проекта, не короче 3 символов')
    result=json.loads(Path(result_path).read_text(encoding='utf-8'))
    ply=Path(cloud_path) if cloud_path else Path(result_path).parent/'cloud.ply'
    if cloud_path and not ply.is_file(): raise ValueError(f'нет облака: {ply}')
    cloud=read_ply(ply.read_bytes()) if ply.is_file() else None
    p,warnings=result_to_project(result,cloud,job_id='',video_name=Path(video).name)
    al=p['provenance']['alignment'];M=project_matrix(al)
    cad=json.loads((Path(cad_dir)/'cad_objects.json').read_text(encoding='utf-8'))
    items=cad.get('objects') or []
    by_source={o['detection'].get('sourceId'):o for o in p['objects']}
    match=match_cad(items,[o for o in result.get('objects') or []])
    report=dict(models=0,withoutModel=0,notFurniture=[],belowFloor=[],added=[],refused=[],maxErrorM=0.,warnings=[])
    assets={};with_glb=0
    for item in items:
        idx=item['idx'];source=match.get(idx);target=by_source.get(source) if source is not None else None;cls=cad_class(item)
        if cls in NOT_FURNITURE: report['notFurniture'].append(idx);continue
        model=None
        if item.get('glb'):
            with_glb+=1
            try:
                raw=(Path(cad_dir)/item['glb']).read_bytes();lo,hi=glb_bounds(raw);model=(raw,*place_object(item['T'],lo,hi,M))
            except (ValueError,KeyError,IndexError,TypeError,OSError,struct.error) as e:
                reason=f'объект {idx} ({item.get("glb")}): {e}';report['refused'].append(reason)
                report['warnings'].append(f'CAD: {reason} — '+('оставлена мебель конвертера' if target is not None else 'показан габарит'))
        if model is None:
            if item.get('glb') is None: report['withoutModel']+=1
            if target is None:
                obj=box_object(item,M,al,f'cad{idx}',source)
                if obj: p['objects'].append(obj)
                else: report['warnings'].append(f'CAD: объект {idx} ({cls}) без модели и габарита пропущен')
            continue
        raw,placed,error,below=model
        added=source is None
        if target is None:  # a class the converter has no furniture for (nightstand), or a detection only the CAD stage has
            target=dict(id=f'cad{idx}',name=cls,color='#a7aca0',detection={'class':cls,'score':item.get('score'),'source':'CAD' if added else 'TUN3D','sourceId':source});p['objects'].append(target)
        sha=hashlib.sha256(raw).hexdigest()[:16]
        assets.setdefault(sha,{'id':f'cad-{sha}','name':f'cad-{idx:03d}.glb','mime':GLB_MIME,'data':base64.b64encode(raw).decode()})
        # 'custom' has no catalog size: a catalog entry would scale the group a second time (makeFurniture).
        title=EXTRA_NAME.get(target['detection']['class'],CLASS_NAME.get(target['detection']['class'],target['detection']['class']))
        target.update(placed,catalogId='custom',kind='custom',mount='floor',assetId=f'cad-{sha}',name=title+' · CAD-модель',
                      cad={'idx':idx,'modelId':item.get('model_id'),'source':item.get('source'),'category':item.get('category'),'fitChamfer':item.get('fit_chamfer'),'added':added})
        report['models']+=1;report['maxErrorM']=max(report['maxErrorM'],round(error,5))
        if added: report['added'].append(idx)
        if below>.001: report['belowFloor'].append({'idx':idx,'m':round(float(below),3)})
    if with_glb and len(report['refused'])>MAX_REFUSED*with_glb: raise ValueError(f'не поставлено {len(report["refused"])} из {with_glb} моделей: '+'; '.join(report['refused']))
    p['assets']+=list(assets.values())
    p['name']=name
    file=re.sub(r'[^A-Za-z0-9._-]','_',Path(video).name).lstrip('._-')
    if not FILE_NAME.fullmatch(file): file='video.mp4'
    p['demoVideo']={'file':file,'url':url,'durationSec':mp4_duration(video)}
    p['provenance']['cad']={'models':report['models'],'withoutModel':report['withoutModel'],'note':'мебель — ближайшие модели из библиотеки, подобраны автоматически'}
    if poses_path: p['cameraTrack']=camera_track(json.loads(Path(poses_path).read_text(encoding='utf-8')),M)
    p,more=validate_project(p)
    report['warnings']=report['warnings']+list(warnings)+more
    host=(re.match(r'https?://([^/:?#]+)',url,re.I) or [None,''])[1].lower()
    if host in PLACEHOLDER_HOSTS or host.endswith('.example.com'): report['warnings'].insert(0,f'--source-url: {url} похож на заглушку — на демо будет видна эта ссылка')
    return p,report

def main():
    a=argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ('result','cad','video','source-url','name','out'): a.add_argument('--'+name,required=True)
    a.add_argument('--cloud',help='cloud.ply выбранной ветки (combo/combo.json selected), если не лежит рядом с result.json')
    a.add_argument('--poses',help='poses.json прогона (scene_<id>/poses.json): трек камеры видео для окна рендера рядом с видео')
    args=a.parse_args()
    try:
        project,report=build(args.result,args.cad,args.video,args.source_url,args.name,args.cloud,args.poses)
        Path(args.out).write_bytes(save_project(project))
    except (ValueError,OSError) as e: sys.exit(f'build_demo_project: {e}')
    print(json.dumps({'out':args.out,**report},ensure_ascii=False))

if __name__=='__main__': main()
