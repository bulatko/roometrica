"""Demo project: CAD models landing where T says, checked through the app's own loadAsset (tests/demo_place.mjs)."""
import base64
import importlib.util
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import numpy as np
import trimesh
from roomplan.model import CATALOG, validate_project
from roomplan.storage import load_project
from server import Handler

ROOT=Path(__file__).resolve().parent.parent
SAMPLE=ROOT/'sample'
GLB_MIME='model/gltf-binary'
ACCEPT_M=.02

def tool():
    spec=importlib.util.spec_from_file_location('build_demo_project',os.environ.get('DEMO_TOOL') or ROOT/'tools'/'build_demo_project.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def l_shape():
    """Asymmetric on every axis: a wrong turn or swapped axis cannot map it onto itself."""
    a=trimesh.creation.box(extents=(1.,.5,.4));b=trimesh.creation.box(extents=(.3,1.,.2));b.apply_translation((.35,.75,.1))
    return trimesh.util.concatenate([a,b])

def glb(transform=None):
    if transform is None: return l_shape().export(file_type='glb')
    scene=trimesh.Scene();scene.add_geometry(l_shape(),transform=transform);return scene.export(file_type='glb')

def rz(a):
    c,s=math.cos(a),math.sin(a);return np.array([[c,-s,0.,0.],[s,c,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]])

Y_UP=np.array([[1.,0.,0.,0.],[0.,0.,-1.,0.],[0.,1.,0.,0.],[0.,0.,0.,1.]])  # model Y up -> world Z up

def model_to_world(centre,yaw,scale):
    T=rz(yaw)@Y_UP@np.diag([*scale,1.]);T[:3,3]=centre;return T

def result_json():
    """A room turned by 0.3 rad, away from the origin, floor at z=0.25: the converter's correction is far from zero."""
    c,s=math.cos(.3),math.sin(.3)
    corners=[(5+6*u*c-4*v*s,-3+6*u*s+4*v*c) for u,v in ((0,0),(1,0),(1,1),(0,1))]
    walls=[dict(id=i,a=list(corners[i]),b=list(corners[(i+1)%4]),z_floor=.25,z_ceil=2.95,length_m=6.) for i in range(4)]
    objects=[dict(id=0,**{'class':'sofa'},score=.9,center=[7.,-1.,.7],z_bottom=.3,size=[1.8,.9,.8],yaw=.3,r1_deg=0.),
             dict(id=1,**{'class':'table'},score=.8,center=[8.,0.,.7],z_bottom=.3,size=[1.,1.,.7],yaw=-.4,r1_deg=0.),
             dict(id=2,**{'class':'door'},score=.7,center=[5.,-1.,1.],z_bottom=.3,size=[.9,.1,2.],yaw=0.,r1_deg=0.),
             dict(id=3,**{'class':'nightstand'},score=.6,center=[9.,1.,.5],z_bottom=.3,size=[.5,.5,.5],yaw=.1,r1_deg=0.)]
    return {'meta':{'area_m2':24.},'rooms':[{'poly':[list(p) for p in corners]}],'walls':walls,'objects':objects,'doors':[],'windows':[]}

def write_cad(folder,items,result=None):
    """items: {result.json object id: (T, GLB bytes or None)}. idx is numbered apart from the id, as the CAD stage does."""
    (folder/'glb').mkdir(exist_ok=True);objects=[];by_id={o['id']:o for o in (result or result_json())['objects']}
    for k,(oid,(T,raw)) in enumerate(items.items()):
        idx=100+k;name=None;o=by_id[oid]
        if raw is not None: name=f'glb/{idx:03d}.glb';(folder/name).write_bytes(raw)
        objects.append(dict(idx=idx,category=o['class'],score=.5,source='test',model_id=f'm{idx}',T=T.tolist() if T is not None else None,glb=name,fit_chamfer=.01,
                            box=dict(center=list(o['center']),size=list(o['size']),yaw=o['yaw'])))
    (folder/'cad_objects.json').write_text(json.dumps({'scene':'t','world':'мир result.json, Z вверх, метры','objects':objects}),encoding='utf-8')

def fake_mp4(path,seconds=2.5,version=0):
    body=b'\0'*11+struct.pack('>II',1000,int(seconds*1000)) if version==0 else b'\0'*19+struct.pack('>IQ',1000,int(seconds*1000))
    mvhd=struct.pack('>I4sB',9+len(body),b'mvhd',version)+body
    moov=struct.pack('>I4s',8+len(mvhd),b'moov')+mvhd
    Path(path).write_bytes(struct.pack('>I4s',16,b'ftyp')+b'isom\0\0\0\0'+moov+struct.pack('>I4s',16,b'mdat')+b'01234567')

def app_placement(project):
    """Vertices as the app itself puts them (makeFurniture + loadAsset of web/), in GLB order."""
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'in.json';path.write_text(json.dumps({'project':project,'catalog':CATALOG}),encoding='utf-8')
        out=subprocess.run(['node',str(ROOT/'tests'/'demo_place.mjs'),str(path)],capture_output=True,text=True,timeout=120,env={**os.environ,'NODE_NO_WARNINGS':'1'})
    if out.returncode: raise AssertionError(out.stderr[-2000:])
    return {o['id']:o for o in json.loads(out.stdout)}

def to_project(al,points):
    """The mapping the converter documents in provenance.alignment; written out here apart from the tool under test."""
    c,s=math.cos(al['rotationRad']),math.sin(al['rotationRad']);x,y,z=points.T
    return np.stack([x*c+y*s-al['offset'][0],z-al['floorZ'],x*s-y*c-al['offset'][1]],1)

class PlacementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.video=self.dir/'clip.mp4';fake_mp4(self.video)
        (self.dir/'job').mkdir();(self.dir/'job'/'result.json').write_text(json.dumps(result_json()),encoding='utf-8')
        (self.dir/'cad').mkdir()
    def tearDown(self): self.tmp.cleanup()
    def build(self,items):
        write_cad(self.dir/'cad',items)
        return tool().build(self.dir/'job'/'result.json',self.dir/'cad',self.video,'https://example.com/v','Демо')

    def check(self,T,raw):
        project,report=self.build({0:(T,raw)})
        al=project['provenance']['alignment']
        self.assertGreater(abs(al['rotationRad']),.1);self.assertGreater(min(abs(v) for v in al['offset']),.1);self.assertGreater(abs(al['floorZ']),.1)  # the correction under test is real
        o=next(o for o in project['objects'] if o.get('assetId'))
        got=app_placement(project)[o['id']]
        model=np.array(got['model']);placed=np.array(got['placed']);self.assertGreater(len(model),8)
        world=(T@np.c_[model,np.ones(len(model))].T).T[:,:3]
        errors=np.linalg.norm(placed-to_project(al,world),axis=1)
        self.assertLessEqual(float(errors.max()),ACCEPT_M,f'placement error {errors.max():.4f} m')
        self.assertEqual(report['models'],1)
        return project,o

    def test_placement_anisotropic_turned(self):
        project,o=self.check(model_to_world([7.,-1.,.9],1.1,(1.7,.8,1.3)),glb())
        self.assertEqual(o['catalogId'],'custom');self.assertFalse(any(c['id']==o['catalogId'] for c in CATALOG))  # a catalog id would scale the group twice
        self.assertEqual(o['kind'],'custom');self.assertEqual(o['mount'],'floor')

    def test_placement_other_quadrant(self):
        self.check(model_to_world([8.2,.4,1.1],-2.6,(.6,1.4,2.1)),glb())

    def test_placement_glb_with_node_transform(self):
        node=rz(.7);node[:3,3]=[.4,.2,-.3];self.check(model_to_world([7.,-1.,1.2],.5,(1.,1.2,.9)),glb(node))

    def test_object_without_model_stays_converter_furniture(self):
        project,report=self.build({0:(model_to_world([7.,-1.,.9],1.1,(1.,1.,1.)),glb()),1:(None,None)})
        sofa,table=[o for o in project['objects']]
        self.assertTrue(sofa.get('assetId'));self.assertNotIn('assetId',table);self.assertNotEqual(table['kind'],'custom');self.assertEqual(report['withoutModel'],1)

    def test_same_glb_shares_one_asset(self):
        raw=glb();project,_=self.build({0:(model_to_world([7.,-1.,.9],1.1,(1.,1.,1.)),raw),1:(model_to_world([8.,0.,.9],.2,(1.,1.,1.)),raw)})
        ids={o['assetId'] for o in project['objects']};self.assertEqual(len(ids),1);self.assertEqual(sum(a['mime']==GLB_MIME for a in project['assets']),1)

    def test_class_the_converter_skips_still_gets_its_model(self):
        project,_=self.build({3:(model_to_world([9.,1.,1.2],.1,(.5,.5,.5)),glb())})
        o=next(o for o in project['objects'] if o.get('assetId'));self.assertEqual(o['id'],'cad100');self.assertEqual(o['detection']['sourceId'],3);self.assertFalse(o['cad']['added'])

    def test_door_is_not_replaced(self):
        project,report=self.build({2:(model_to_world([5.,-1.,1.],0.,(1.,1.,1.)),glb())})
        self.assertEqual(report['notFurniture'],[100]);self.assertFalse(any(o.get('assetId') for o in project['objects']))

    def test_refuses_what_the_app_cannot_show(self):
        mirrored=model_to_world([7.,-1.,.9],1.1,(1.,1.,1.))@np.diag([-1.,1.,1.,1.])
        tilted=model_to_world([7.,-1.,.9],1.1,(1.,1.,1.));tilted[:3,:3]=tilted[:3,:3]@trimesh.transformations.rotation_matrix(.5,[1,0,0])[:3,:3]
        for T,word in ((mirrored,'зеркальна'),(tilted,'остаток')):
            with self.assertRaisesRegex(ValueError,'объект 100.*'+word): self.build({0:(T,glb())})

    def test_slightly_below_floor_stays_true_deep_is_refused(self):
        T=model_to_world([7.,-1.,.55],1.1,(1.,1.,1.))  # bottom about 5 cm under the floor plane z=0.25 (model centre is 0.5 up, half height 0.75)
        T[2,3]=.25+.25-.05
        project,report=self.build({0:(T,glb())})
        o=next(o for o in project['objects'] if o.get('assetId'));self.assertLess(o['position'][1],-.03);self.assertEqual(report['belowFloor'][0]['idx'],100)
        validate_project(project)
        deep=T.copy();deep[2,3]-=.3
        with self.assertRaisesRegex(ValueError,'ниже пола'): self.build({0:(deep,glb())})

    def test_matches_by_geometry_not_idx(self):
        T0=model_to_world([7.,-1.,.9],1.1,(1.,1.,1.));T1=model_to_world([8.,0.,.9],.2,(1.,1.,1.))
        project,_=self.build({1:(T1,glb()),0:(T0,glb())})  # idx 100 is the table (id 1), idx 101 the sofa (id 0)
        cls={o['detection']['class']:o for o in project['objects'] if o.get('assetId')}
        self.assertEqual({o['cad']['idx'] for o in cls.values()},{100,101});self.assertEqual(cls['table']['cad']['idx'],100);self.assertEqual(cls['sofa']['cad']['idx'],101)

    def test_vocabulary_and_radius_and_added(self):
        result=result_json();result['objects'].append(dict(id=4,**{'class':'bookshelf'},score=.7,center=[9.,-1.,1.],z_bottom=.3,size=[1.,.3,2.],yaw=.3,r1_deg=0.))
        (self.dir/'job'/'result.json').write_text(json.dumps(result),encoding='utf-8')
        T=model_to_world([9.,-1.,.9],.3,(1.,1.,1.));write_cad(self.dir/'cad',{0:(T,glb())},result)
        cad=json.loads((self.dir/'cad'/'cad_objects.json').read_text(encoding='utf-8'));item=cad['objects'][0]
        item['category']='shelf';item['box']['center']=[9.,-1.,1.];(self.dir/'cad'/'cad_objects.json').write_text(json.dumps(cad),encoding='utf-8')
        project,_=tool().build(self.dir/'job'/'result.json',self.dir/'cad',self.video,'https://e.com/v','Проект')
        self.assertEqual(next(o for o in project['objects'] if o.get('assetId'))['detection']['sourceId'],4)
        item['box']['center']=[9.,-1.,1.];item['category']='chair';(self.dir/'cad'/'cad_objects.json').write_text(json.dumps(cad),encoding='utf-8')  # nothing of that class within 0.5 m
        project,report=tool().build(self.dir/'job'/'result.json',self.dir/'cad',self.video,'https://e.com/v','Проект')
        o=next(o for o in project['objects'] if o.get('assetId'));self.assertTrue(o['cad']['added']);self.assertIsNone(o['detection']['sourceId']);self.assertEqual(report['added'],[100])

    def test_one_bad_T_does_not_sink_the_build(self):
        good=model_to_world([7.,-1.,.9],1.1,(1.,1.,1.));bad=good@np.diag([-1.,1.,1.,1.])
        result=result_json();result['objects']+=[dict(id=10+k,**{'class':'chair'},score=.5,center=[5.5+k*.7,-1.+k*.2,.7],z_bottom=.3,size=[.5,.5,.9],yaw=.1,r1_deg=0.) for k in range(6)]
        (self.dir/'job'/'result.json').write_text(json.dumps(result),encoding='utf-8')
        items={0:(bad,glb())};items.update({10+k:(model_to_world([5.5+k*.7,-1.+k*.2,1.],.1,(1.,1.,1.)),glb()) for k in range(6)})
        write_cad(self.dir/'cad',items,result)
        project,report=tool().build(self.dir/'job'/'result.json',self.dir/'cad',self.video,'https://e.com/v','Проект')
        self.assertEqual(report['models'],6);self.assertEqual(len(report['refused']),1);self.assertTrue(any('зеркальна' in w for w in report['warnings']))
        sofa=next(o for o in project['objects'] if o['detection']['class']=='sofa');self.assertNotIn('assetId',sofa);self.assertNotEqual(sofa['kind'],'custom')
        items={k:(bad,glb()) if k in (0,10,11) else v for k,v in items.items()};write_cad(self.dir/'cad',items,result)
        with self.assertRaisesRegex(ValueError,'не поставлено 3 из 7'): tool().build(self.dir/'job'/'result.json',self.dir/'cad',self.video,'https://e.com/v','Проект')

class ToolTests(unittest.TestCase):
    def test_mp4_duration_both_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            for version in (0,1):
                path=Path(tmp)/f'v{version}.mp4';fake_mp4(path,seconds=12.5,version=version)
                self.assertEqual(tool().mp4_duration(path),12.5)
            bad=Path(tmp)/'x.mp4';bad.write_bytes(b'not a movie at all');self.assertIsNone(tool().mp4_duration(bad))

    def test_name_must_mean_something_and_example_url_is_flagged(self):
        holder=tempfile.TemporaryDirectory();self.addCleanup(holder.cleanup);d=Path(holder.name)
        (d/'job').mkdir();(d/'cad').mkdir();(d/'job'/'result.json').write_text(json.dumps(result_json()),encoding='utf-8');fake_mp4(d/'v.mp4')
        write_cad(d/'cad',{0:(model_to_world([7.,-1.,.9],1.1,(1.,1.,1.)),glb())})
        for bad in ('','  ','x','--'):
            with self.assertRaisesRegex(ValueError,'--name'): tool().build(d/'job'/'result.json',d/'cad',d/'v.mp4','https://real.host/v',bad)
        _,report=tool().build(d/'job'/'result.json',d/'cad',d/'v.mp4','https://example.com/v','Квартира');self.assertIn('заглушк',report['warnings'][0])
        _,report=tool().build(d/'job'/'result.json',d/'cad',d/'v.mp4','https://www.youtube.com/watch?v=1','Квартира');self.assertFalse([w for w in report['warnings'] if 'заглушк' in w])

    def test_rejects_non_http_source(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError,'source-url'):
            tool().build(Path(tmp)/'r.json',tmp,Path(tmp)/'v.mp4','javascript:alert(1)','x')

class SampleBuildTests(unittest.TestCase):
    def test_sample_881309_builds_a_loadable_project(self):
        if not (SAMPLE/'result.json').is_file():
            if os.environ.get('DEMO_REQUIRE_SAMPLE'): self.fail('sample/result.json отсутствует')
            self.skipTest('нет sample/')
        result=json.loads((SAMPLE/'result.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);(tmp/'cad').mkdir();raw=glb();items={}
            for k,o in enumerate(result['objects']):
                sx,sy,sz=o['size']
                items[o['id']]=(None,None) if k==0 else (model_to_world([o['center'][0],o['center'][1],3.],o['yaw'],(sx,sz,sy)),raw)  # z=3: well above the floor, no lifting to account for
            write_cad(tmp/'cad',items,result)
            out=subprocess.run([sys.executable,str(ROOT/'tools'/'build_demo_project.py'),'--result',str(SAMPLE/'result.json'),'--cad',str(tmp/'cad'),'--video',str(SAMPLE/'video_ls1280_fps30.mp4'),
                                '--source-url','https://example.com/room','--name','Демо по видео','--out',str(tmp/'p.zip')],capture_output=True,text=True,timeout=300,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
            self.assertEqual(out.returncode,0,out.stderr[-1500:])
            archive=(tmp/'p.zip').read_bytes()
            with zipfile.ZipFile(tmp/'p.zip') as z:
                names=z.namelist()
                self.assertIn('project.json',names);self.assertIn('README.txt',names)
                self.assertFalse([n for n in names if n.lower().endswith(('.mp4','.mov','.webm'))])
                self.assertFalse([n for n in names if n.startswith('sources/')])
                raw_json=z.read('project.json')
            self.assertLess(len(raw_json),30*1024*1024)
            with patch.dict(os.environ,{'ROOMPLAN_DATA_DIR':str(tmp/'data')}):
                p,_=load_project(base64.b64encode(archive).decode())
        placed=[o for o in p['objects'] if o.get('assetId')]
        assets={a['id']:a for a in p['assets']}
        furniture=[o for o in p['objects']]
        self.assertGreater(len(placed),5)
        self.assertEqual(len(placed),len(furniture)-1,'every furniture object except the glb=null one carries a model')
        for o in placed:
            self.assertEqual(assets[o['assetId']]['mime'],GLB_MIME)
            self.assertEqual(base64.b64decode(assets[o['assetId']]['data'])[:4],b'glTF')
        self.assertFalse([a for a in p['assets']+p['sources'] if a['mime'].startswith('video/')])
        self.assertEqual(p['demoVideo']['file'],'video_ls1280_fps30.mp4');self.assertAlmostEqual(p['demoVideo']['durationSec'],result['meta']['input']['source']['duration_s'],delta=1.)
        self.assertGreater(len(p['walls']),3);self.assertGreater(len(p['pointCloud']),1000)
        # The same landing check on the real alignment of this job (floor from the cloud, real wall angle).
        al=p['provenance']['alignment'];got=app_placement(p);worst=0.
        for o in placed:
            T=items[o['detection']['sourceId']][0];model=np.array(got[o['id']]['model']);world=(T@np.c_[model,np.ones(len(model))].T).T[:,:3]
            worst=max(worst,float(np.linalg.norm(np.array(got[o['id']]['placed'])-to_project(al,world),axis=1).max()))
        self.assertLessEqual(worst,ACCEPT_M,f'placement error {worst:.4f} m')

class PanelTests(unittest.TestCase):
    def test_page_has_the_video_panel(self):
        html=(ROOT/'web'/'index.html').read_text(encoding='utf-8');js=(ROOT/'web'/'app.js').read_text(encoding='utf-8')
        self.assertIn('id="video-panel"',html);self.assertIn('id="video-panel-toggle"',html)  # 17.11: no «Построено только по видео» in the header (Bulat)
        i=js.index('function renderVideoPanel');body=js[i:js.index('\n',i)]
        for text in ('<video ','controls','/api/demo-video/','project.demoVideo'):  # 17.11: the description under the video is gone (Bulat): no text checks
            self.assertIn(text,body)
        self.assertIn('renderVideoPanel();',js[js.index('function setProject'):]);self.assertIn("api('/api/projects/'+encodeURIComponent(id))",js)  # installed demos open as projects (roomplan/projects.py)
        self.assertNotIn('Длительность',body);self.assertNotIn('Источник',body)  # 17.11: no description, so no source link either
        self.assertNotIn('video-panel-projects',html);self.assertNotIn('data-demo-slug',js)  # 12.11: no examples list in the panel, only the video (and the model by its camera); projects are switched on the projects screen
        self.assertIn("api('/api/projects')",js);self.assertIn('id="projects-link"',html)

class InstalledDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.dir=Path(cls.tmp.name);cls.data=cls.dir/'data'
        cls.env=patch.dict(os.environ,{'ROOMPLAN_DATA_DIR':str(cls.data)});cls.env.start()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.env.stop();cls.tmp.cleanup()
    def get(self,path,headers=None):
        req=urllib.request.Request(self.url+path,headers=headers or {})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r: return r.status,r.headers,r.read()
        except urllib.error.HTTPError as e: return e.code,e.headers,e.read()

    def test_install_then_open(self):
        status,_,body=self.get('/api/demo-project');self.assertEqual((status,json.loads(body)['project']),(200,None))
        self.assertEqual(json.loads(self.get('/api/demo-projects')[2])['projects'],[])
        (self.dir/'job').mkdir();(self.dir/'cad').mkdir();(self.dir/'job'/'result.json').write_text(json.dumps(result_json()),encoding='utf-8')
        video=self.dir/'my clip.mp4';fake_mp4(video);payload=video.read_bytes()
        write_cad(self.dir/'cad',{0:(model_to_world([7.,-1.,.9],1.1,(1.,1.,1.)),glb())})
        from roomplan.storage import save_project
        project,_=tool().build(self.dir/'job'/'result.json',self.dir/'cad',video,'https://example.com/v','Демо');zip_path=self.dir/'p.zip';zip_path.write_bytes(save_project(project))
        self.assertEqual(project['demoVideo']['file'],'my_clip.mp4')
        out=subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(zip_path),str(video),'main'],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        self.assertEqual(out.returncode,0,out.stderr)
        status,_,body=self.get('/api/demo-project');opened=json.loads(body)['project']
        self.assertEqual(status,200);self.assertEqual(opened['name'],'Демо');self.assertEqual(opened['demoVideo']['file'],'main--my_clip.mp4');self.assertEqual(opened['demoSlug'],'main')
        self.assertTrue(any(o.get('assetId') for o in opened['objects']))
        status,headers,body=self.get('/api/demo-video/main--my_clip.mp4');self.assertEqual((status,body,headers['Accept-Ranges']),(200,payload,'bytes'))
        status,headers,body=self.get('/api/demo-video/main--my_clip.mp4',{'Range':'bytes=4-9'})
        self.assertEqual((status,body,headers['Content-Range']),(206,payload[4:10],f'bytes 4-9/{len(payload)}'))
        status,headers,body=self.get('/api/demo-video/main--my_clip.mp4',{'Range':'bytes=-3'});self.assertEqual((status,body),(206,payload[-3:]))
        self.assertEqual(self.get('/api/demo-video/main--my_clip.mp4',{'Range':f'bytes={len(payload)+5}-'})[0],416)
        self.assertEqual(self.get('/api/demo-video/nope.mp4')[0],404);self.assertEqual(self.get('/api/demo-video/..%2Fp.zip')[0],400)

    def test_installer_refuses_foreign_zip(self):
        bad=self.dir/'bad.zip'
        with zipfile.ZipFile(bad,'w') as z: z.writestr('x.txt','x')
        video=self.dir/'v.mp4';fake_mp4(video)
        out=subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(bad),str(video),'bad'],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        self.assertNotEqual(out.returncode,0);self.assertIn('Не удалось открыть',out.stderr)  # refused by the app's own loader, not by a missing script
        self.assertFalse((self.data/'demo_videos'/'bad--v.mp4').exists())

if __name__=='__main__': unittest.main()
