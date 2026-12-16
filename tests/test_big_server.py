"""A project the size of a floor (17.11): raised limits, models served by address (url, no base64 in the JSON),
a save that does not send the models back (taken from the current archive by id), the demo installer with several videos."""
import base64
import copy
import hashlib
import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from roomplan.model import demo_project, validate_project
from roomplan.storage import save_project
from server import Handler

OPEN=urllib.request.build_opener(urllib.request.ProxyHandler({})).open
b64=lambda b:base64.b64encode(b).decode()
glb=lambda i:b'glTF'+bytes([2,0,0,0])+hashlib.sha256(str(i).encode()).digest()*(20+i%7)

def project(n=6):
    """The authored demo with n model assets on its first n objects and one non-model asset."""
    p=demo_project();p['assets']=[{'id':f'm{i}','name':f'chair {i}.glb','mime':'model/gltf-binary','data':b64(glb(i))} for i in range(n)]
    p['assets'].append({'id':'res','name':'result.json','mime':'application/json','data':b64(b'{"a":1}')})
    for i,o in enumerate(p['objects'][:n]): o['assetId']=f'm{i}'
    p['levels']=[{'id':2,'name':'2 этаж','elevation':4.3}];p['recordings']=[{'id':'r1','video':{'file':'r1.webm'}}];p['objects'][0]['keepHeight']=True;p['objects'][0]['patch']={'k':1}
    return p

class LimitTests(unittest.TestCase):
    def test_floor_limits(self):
        p=demo_project();o=p['objects'][1];o['assetId']='a';p['assets']=[{'id':'a','name':'a.glb','mime':'model/gltf-binary','data':b64(b'glTF')}]
        o['position'][1]=-.25;validate_project(p)
        o['position'][1]=-.35
        with self.assertRaisesRegex(ValueError,'ниже пола'): validate_project(p)
        q=demo_project();q['assets']=[{'id':f'a{i}','name':'a.glb','mime':'model/gltf-binary','data':''} for i in range(5000)];validate_project(q)
        q['assets'].append({'id':'x','name':'a.glb','mime':'model/gltf-binary','data':''})
        with self.assertRaisesRegex(ValueError,'assets'): validate_project(q)
        q=demo_project();base=q['objects'][0];q['objects']=[{**base,'id':f'o{i}'} for i in range(5000)];validate_project(q)

class CeilingWarningTests(unittest.TestCase):
    """«<имя> выше потолка»: in a project with levels against the object's own level height; an object kept at its height (keepHeight)
    may reach 0.5 m into a suspended ceiling; a project without these fields warns exactly as before."""
    def warned(self,p): return [w for w in validate_project(p)[1] if 'выше потолка' in w]
    def test_levels_and_keep_height(self):
        p=demo_project();o=p['objects'][1];o['size'][1]=1.;p['ceilingHeight']=2.8
        o['position'][1]=1.75;self.assertEqual(self.warned(p),[])           # top 2.75 under 2.8
        o['position'][1]=1.85;self.assertEqual(self.warned(p),[f'{o["name"]} выше потолка'])  # 2.85: as before
        o['keepHeight']=True;self.assertEqual(self.warned(p),[])            # 0.05 into the ceiling, kept at its height
        o['position'][1]=2.25;self.assertEqual(self.warned(p),[])           # 0.45
        o['position'][1]=2.35;self.assertEqual(len(self.warned(p)),1)       # 0.55 > 0.5
        del o['keepHeight'];o['keepHeight']=False;o['position'][1]=1.85;self.assertEqual(len(self.warned(p)),1)
        q=demo_project();q['ceilingHeight']=2.8;q['levels']=[{'id':1,'height':3.2},{'id':2,'height':2.6}];o=q['objects'][1];o['size'][1]=1.
        o['level']=1;o['position'][1]=2.1;self.assertEqual(self.warned(q),[])   # 3.1 under its level's 3.2 (the project's 2.8 would warn)
        o['level']=2;o['position'][1]=1.55;self.assertEqual(self.warned(q),[])      # 2.55 under its level's 2.6
        o['position'][1]=1.65;self.assertEqual(len(self.warned(q)),1)               # 2.65 over its level's 2.6 (the project's 2.8 would not warn)
    def test_level_ceiling_lower_than_project(self):
        q=demo_project();q['ceilingHeight']=2.8;q['levels']=[{'id':2,'height':2.4}];o=q['objects'][1];o['size'][1]=1.;o['level']=2
        o['position'][1]=1.45;self.assertEqual(len(self.warned(q)),1)    # 2.45 over its level's 2.4 (+1 cm)
        o['level']=7;self.assertEqual(self.warned(q),[])                 # an unknown level: the project's ceiling, 2.45 < 2.8
    def test_old_projects_unchanged(self):
        """No levels, no keepHeight: the warnings are those of the rule before (top > ceilingHeight + 1 cm)."""
        p=demo_project()
        for i,o in enumerate(p['objects']): o['position'][1]=[0,.5,1.2,1.79,1.82,2.3][i%6];o['size'][1]=1.
        old=[f'{o["name"]} выше потолка' for o in p['objects'] if o['position'][1]+o['size'][1]>p['ceilingHeight']+.01]
        self.assertTrue(old);self.assertEqual(self.warned(p),list(dict.fromkeys(old)))

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.data=Path(cls.tmp.name)
        cls.env=patch.dict(os.environ,{'ROOMPLAN_DATA_DIR':cls.tmp.name});cls.env.start()
        (cls.data/'demo_project').mkdir();cls.p=project();cls.zip=cls.data/'demo_project'/'apt.zip';cls.zip.write_bytes(save_project(cls.p))
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=cls.server.serve_forever,daemon=True).start()
        cls.url=f'http://127.0.0.1:{cls.server.server_address[1]}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.env.stop();cls.tmp.cleanup()
    def call(self,path,body=None,headers=None):
        req=urllib.request.Request(self.url+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json',**(headers or {})})
        try:
            with OPEN(req,timeout=30) as r: return r.status,r.headers,r.read()
        except urllib.error.HTTPError as e: return e.code,e.headers,e.read()
    def get_json(self,path):
        s,_,b=self.call(path);self.assertEqual(s,200,b[:300]);return json.loads(b)
    def models_by_url(self,p):
        """Every model asset carries url and no data; the non-model keeps data; each url serves the model's bytes."""
        models=[a for a in p['assets'] if a['mime']=='model/gltf-binary']
        self.assertEqual(len(models),6);self.assertFalse([a for a in models if 'data' in a or not a.get('url')])
        self.assertEqual(base64.b64decode(next(a for a in p['assets'] if a['id']=='res')['data']),b'{"a":1}')
        for a in models:
            s,h,body=self.call(a['url']);self.assertEqual(s,200)
            self.assertEqual(body,glb(int(a['id'][1:])));self.assertEqual(h['Content-Type'],'model/gltf-binary');self.assertEqual(int(h['Content-Length']),len(body))
        return models
    def test_1_demo_by_url_save_without_models(self):
        for path in ['/api/projects/demo-apt','/api/demo-project?slug=apt']:
            p=self.get_json(path)['project'];models=self.models_by_url(p)
        s,h,_=self.call(models[0]['url']);etag=h['ETag'];self.assertTrue(etag)
        s,h,body=self.call(models[0]['url'],headers={'If-None-Match':etag});self.assertEqual((s,body),(304,b''))
        self.assertEqual(self.call('/api/projects/demo-apt/asset/nope')[0],404)
        # first save of the demo: models by url only, one object moved
        p=self.get_json('/api/projects/demo-apt')['project'];p['objects'][2]['position'][0]+=.5
        ghost=copy.deepcopy(p);ghost['assets'].append({'id':'ghost','name':'ghost.glb','mime':'model/gltf-binary','url':'/x'})
        s,_,b=self.call('/api/projects/demo-apt/save',{'project':ghost});self.assertEqual(s,400);self.assertIn('ghost.glb',json.loads(b)['error'])
        s,_,b=self.call('/api/projects/demo-apt/save',{'project':p});self.assertEqual(s,200,b[:300]);pid=json.loads(b)['id']
        q=self.get_json(f'/api/projects/{pid}')['project'];self.models_by_url(q)
        self.assertAlmostEqual(q['objects'][2]['position'][0],p['objects'][2]['position'][0])
        for key in ['levels','recordings']: self.assertEqual(q[key],self.p[key])
        self.assertEqual((q['objects'][0]['keepHeight'],q['objects'][0]['patch']),(True,{'k':1}))
        self.assertEqual((self.data/'projects'/pid/'source.zip').read_bytes(),self.zip.read_bytes())
        self.assertTrue(all(a['url'].startswith(f'/api/projects/{pid}/asset/') for a in q['assets'] if 'url' in a))
        # second save into the copy: a replaced model (with data) and the rest by url
        q['assets'][1]=({**{k:v for k,v in q['assets'][1].items() if k!='url'},'data':b64(glb(1)+b'new')})
        s,_,b=self.call(f'/api/projects/{pid}/save',{'project':q});self.assertEqual(s,200,b[:300])
        r=self.get_json(f'/api/projects/{pid}')['project'];m={a['id']:a for a in r['assets']}
        self.assertEqual(self.call(m['m1']['url'])[2],glb(1)+b'new');self.assertEqual(self.call(m['m2']['url'])[2],glb(2))
        src=self.get_json(f'/api/projects/{pid}/source')['project'];sm={a['id']:a for a in src['assets']}
        self.assertTrue(sm['m1']['url'].startswith(f'/api/projects/{pid}/source/asset/'));self.assertEqual(self.call(sm['m1']['url'])[2],glb(1))
        with zipfile.ZipFile(self.data/'projects'/pid/'project.zip') as z:
            pj=json.loads(z.read('project.json'));self.assertFalse([a for a in pj['assets'] if 'url' in a or 'data' in a])
        # the client's ZIP: validate, then export, both without data — the models are found by their url; the ZIP opens again
        s,_,b=self.call('/api/validate',{'project':r});self.assertEqual(s,200,b[:300]);v=json.loads(b)['project']
        self.assertFalse([a for a in v['assets'] if a['mime']=='model/gltf-binary' and 'data' in a])
        s,_,b=self.call('/api/export/project',{'project':v});self.assertEqual(s,200,b[:300])
        s,_,back=self.call('/api/import/project',{'data':b64(b)});self.assertEqual(s,200);back=json.loads(back);self.assertIs(back['stored'],True);back=back['project']
        self.assertEqual({a['id']:self.call(a['url'])[2] for a in back['assets'] if a['mime']=='model/gltf-binary'},{**{f'm{i}':glb(i) for i in range(6)},'m1':glb(1)+b'new'})
        self.assertEqual(self.call('/api/export/plan',{'project':v})[0],200)
        for route in ['/api/validate','/api/export/project','/api/export/plan']:
            s,_,b=self.call(route,{'project':ghost});self.assertEqual(s,400,route);self.assertIn('ghost.glb',json.loads(b)['error'])

    def test_2_foreign_url_is_never_kept(self):
        """A url from an archive or from the client is dropped: only the server's own route is given; a file with nothing but a foreign url is a ghost."""
        def zip_with(edit,name):
            raw=__import__('io').BytesIO();src=zipfile.ZipFile(self.zip)
            with zipfile.ZipFile(raw,'w') as z:
                for i in src.infolist():
                    if i.filename!='project.json': z.writestr(i,src.read(i))
                pj=json.loads(src.read('project.json'));edit(pj);z.writestr('project.json',json.dumps(pj))
            (self.data/'demo_project'/f'{name}.zip').write_bytes(raw.getvalue())
        def foreign(pj): pj['assets'][0]['url']='https://example.invalid/x.glb';pj['assets'][-1]['url']='https://example.invalid/r.json'
        zip_with(foreign,'furl')
        p=self.get_json('/api/projects/demo-furl')['project'];a={a['id']:a for a in p['assets']}
        self.assertEqual(a['m0']['url'],'/api/projects/demo-furl/asset/m0');self.assertNotIn('url',a['res'])
        self.assertEqual(self.call(a['m0']['url'])[2],glb(0))
        def ghost(pj): g=pj['assets'][0];g.pop('archivePath');g['url']='https://example.invalid/x.glb'
        zip_with(ghost,'fghost')
        s,_,b=self.call('/api/projects/demo-fghost');self.assertEqual(s,400);self.assertIn('chair 0.glb',json.loads(b)['error'])
        # from the client: data with a foreign url -> validate answers without it; a foreign url alone -> 400
        p['assets'][-1]['url']='https://example.invalid/r.json';p['assets'][1]['url']='https://example.invalid/x.glb'
        s,_,b=self.call('/api/validate',{'project':p});self.assertEqual(s,400)
        p['assets'][1]['url']='/api/projects/demo-furl/asset/m1'
        s,_,b=self.call('/api/validate',{'project':p});self.assertEqual(s,200,b[:300]);v={a['id']:a for a in json.loads(b)['project']['assets']}
        self.assertNotIn('url',v['res']);self.assertEqual(v['m1']['url'],'/api/projects/demo-furl/asset/m1')
        for name in ['furl','fghost']: (self.data/'demo_project'/f'{name}.zip').unlink()

class ImportAndRawCopyTests(ServerTests):
    """«Открыть проект ZIP» of an archive whose models do not fit the inline limit: stored as a local project, answered by url;
    one that fits: as before; one too big without its models: refused, nothing stored. A save copies unchanged models as compressed entries."""
    test_1_demo_by_url_save_without_models=test_2_foreign_url_is_never_kept=None  # its own data dir: only the tests below
    def test_3_import_big_archive_is_stored(self):
        raw=save_project(project());small=project(0)  # no models
        before={d.name for d in (self.data/'projects').iterdir()} if (self.data/'projects').is_dir() else set()
        s,_,b=self.call('/api/import/project',{'data':b64(save_project(small))});r=json.loads(b)  # no models: as before
        self.assertEqual(s,200);self.assertNotIn('stored',r);self.assertTrue(all('data' in a for a in r['project']['assets']))
        self.assertEqual(before,{d.name for d in (self.data/'projects').iterdir()} if (self.data/'projects').is_dir() else set())
        with patch('roomplan.projects.MAX_INLINE',3000):  # with models (small ones too): stored; the rest over 3000 bytes: refused
            s,_,b=self.call('/api/import/project',{'data':b64(raw)});r=json.loads(b)
            self.assertEqual(s,200,b[:300]);self.assertIs(r['stored'],True);pid=r['id'];self.assertRegex(pid,'^[0-9a-f]{12}$')
            models=self.models_by_url(r['project'])
            self.assertTrue(all(a['url'].startswith(f'/api/projects/{pid}/asset/') for a in models))
            self.assertEqual((self.data/'projects'/pid/'source.zip').read_bytes(),raw);self.assertEqual((self.data/'projects'/pid/'project.zip').read_bytes(),raw)
            self.assertIn(pid,[p['id'] for p in self.get_json('/api/projects')['projects'] if p['kind']=='local'])
            # too big without the models: refused, nothing written
            bomb=project(1);bomb['assets'][-1]['data']=b64(bytes(4000))
            n=len(list((self.data/'projects').iterdir()))
            s,_,b=self.call('/api/import/project',{'data':b64(save_project(bomb))});self.assertEqual(s,400);self.assertIn('без моделей',json.loads(b)['error'])
            self.assertEqual(len(list((self.data/'projects').iterdir())),n)
    def test_4_save_copies_compressed_entries(self):
        # the models of this demo are stored uncompressed (another tool may write them so): a recompression would deflate them
        src=self.data/'demo_project'/'stored.zip'
        with zipfile.ZipFile(self.zip) as a, zipfile.ZipFile(src,'w') as w:
            for i in a.infolist(): w.writestr(i.filename,a.read(i),compress_type=zipfile.ZIP_STORED if i.filename.endswith('.glb') else zipfile.ZIP_DEFLATED)
        p=self.get_json('/api/projects/demo-stored')['project'];p['objects'][3]['position'][0]+=.2
        s,_,b=self.call('/api/projects/demo-stored/save',{'project':p});self.assertEqual(s,200,b[:300]);pid=json.loads(b)['id']
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(self.data/'projects'/pid/'project.zip') as c:
            pa=json.loads(a.read('project.json'));pc=json.loads(c.read('project.json'))
            for fa in [x for x in pa['assets'] if x['mime']=='model/gltf-binary']:
                fc=next(x for x in pc['assets'] if x['id']==fa['id']);ia,ic=a.getinfo(fa['archivePath']),c.getinfo(fc['archivePath'])
                self.assertEqual((ic.CRC,ic.compress_size,ic.file_size,ic.compress_type),(ia.CRC,ia.compress_size,ia.file_size,ia.compress_type))
                self.assertEqual(c.read(ic),a.read(ia))
            self.assertIsNone(c.testzip())
        r=subprocess.run(['unzip','-tq',str(self.data/'projects'/pid/'project.zip')],capture_output=True,text=True) if __import__('shutil').which('unzip') else None
        if r: self.assertEqual(r.returncode,0,r.stdout+r.stderr)

class ReplacedArchiveTests(ServerTests):
    """Review of 7f16f7d: an export (no LOCK) copies the models of a project that a save replaces meanwhile (os.replace). The bytes must
    come from the file the directory was read from — the old one, still open — never from the path again (the new file, other offsets)."""
    test_1_demo_by_url_save_without_models=test_2_foreign_url_is_never_kept=None
    def local_copy(self):
        p=self.get_json('/api/projects/demo-apt')['project'];s,_,b=self.call('/api/projects/demo-apt/save',{'project':p});self.assertEqual(s,200,b[:300])
        return json.loads(b)['id']
    def check_zip(self,body):
        with zipfile.ZipFile(__import__('io').BytesIO(body)) as z:
            self.assertIsNone(z.testzip());pj=json.loads(z.read('project.json'))
            got={a['id']:z.read(a['archivePath']) for a in pj['assets'] if a['mime']=='model/gltf-binary'}
        self.assertEqual(got,{f'm{i}':glb(i) for i in range(6)})
    def test_5_replaced_between_directory_and_copy(self):
        """Deterministic: the project's zip is replaced (a save with another layout) right after the export has opened it."""
        pid=self.local_copy();q=self.get_json(f'/api/projects/{pid}')['project']
        other=project();other['assets'].insert(0,{'id':'big','name':'aaa.bin','mime':'application/octet-stream','data':b64(os.urandom(70000))})
        repl=self.data/'projects'/pid/'.repl.zip';repl.write_bytes(save_project(other))
        import roomplan.storage as st
        real=st.validate_project;done=[]
        def swap(*a,**k):
            if not done: os.replace(repl,self.data/'projects'/pid/'project.zip');done.append(1)
            return real(*a,**k)
        with patch('roomplan.storage.validate_project',swap):
            s,_,body=self.call('/api/export/project',{'project':q})
        self.assertTrue(done);self.assertEqual(s,200,body[:300]);self.check_zip(body)
    def test_6_exports_while_saving(self):
        """A thread of exports while 20 saves of the same project replace its zip: every exported ZIP is whole."""
        pid=self.local_copy();q=self.get_json(f'/api/projects/{pid}')['project'];stop=[];bodies=[];errors=[]
        def exports():
            while not stop:
                s,_,b=self.call('/api/export/project',{'project':q})
                (bodies if s==200 else errors).append(b)
        t=threading.Thread(target=exports);t.start()
        try:
            for k in range(20):
                p=self.get_json(f'/api/projects/{pid}')['project'];p['objects'][0]['position'][0]+=.01
                if k%2: p['assets'].insert(0,{'id':f'x{k}','name':'x.bin','mime':'application/octet-stream','data':b64(os.urandom(20000))})
                s,_,b=self.call(f'/api/projects/{pid}/save',{'project':p});self.assertEqual(s,200,b[:300])
        finally: stop.append(1);t.join(60)
        self.assertGreater(len(bodies),0);self.assertEqual(errors,[])
        for body in bodies: self.check_zip(body)

class InstallTests(unittest.TestCase):
    def test_several_recordings(self):
        with tempfile.TemporaryDirectory() as t:
            t=Path(t);src=t/'in';src.mkdir();data=t/'data'
            p=project();p['demoVideo']={'file':'r1.webm','durationSec':1.};p['recordings']=[{'id':k,'video':{'file':f'{k}.webm'}} for k in ['r1','r2','r3']]
            (src/'fl.zip').write_bytes(save_project(p))
            for k in ['r1','r2','r3']: (src/f'fl--{k}.webm').write_bytes(k.encode())
            (data/'demo_videos').mkdir(parents=True);(data/'demo_videos'/'fl--old.webm').write_bytes(b'old');(data/'demo_videos'/'other--r1.webm').write_bytes(b'x')
            r=subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(src/'fl.zip'),str(src/'fl--r1.webm'),'fl'],env={**os.environ,'ROOMPLAN_DATA_DIR':str(data)},capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(sorted(f.name for f in (data/'demo_videos').iterdir()),['fl--r1.webm','fl--r2.webm','fl--r3.webm','other--r1.webm'])
            self.assertEqual((data/'demo_videos'/'fl--r3.webm').read_bytes(),b'r3')
            (src/'fl--r3.webm').unlink()
            r=subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(src/'fl.zip'),str(src/'fl--r1.webm'),'fl'],env={**os.environ,'ROOMPLAN_DATA_DIR':str(data)},capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0);self.assertIn('r3.webm',r.stderr)

class BombTests(unittest.TestCase):
    """Review of c7d1d28: 2 GB is for stored models read one by one; what is unpacked into memory and inlined (import of a ZIP)
    keeps 250 MB. A small zip of zeros (3 × 99 MB, a few hundred KB packed) is refused before unpacking, the server stays small."""
    def test_zip_bomb_import(self):
        import socket,time
        with tempfile.TemporaryDirectory() as t:
            p=demo_project();p['assets']=[{'id':f'z{i}','name':f'zero{i}.bin','mime':'application/octet-stream','archivePath':f'assets/{i:03d}-zero{i}.bin'} for i in range(3)]
            raw=__import__('io').BytesIO()
            with zipfile.ZipFile(raw,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for i in range(3):
                    with z.open(f'assets/{i:03d}-zero{i}.bin','w') as w:
                        for _ in range(99): w.write(bytes(1024*1024))
                z.writestr('project.json',json.dumps(p))
            body=json.dumps({'data':b64(raw.getvalue())}).encode();self.assertLess(len(body),3*1024*1024)
            s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
            proc=subprocess.Popen([sys.executable,'server.py','--port',str(port)],cwd=ROOT,env={**os.environ,'ROOMPLAN_DATA_DIR':t,'PYTHONDONTWRITEBYTECODE':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                for _ in range(150):
                    try: OPEN(f'http://127.0.0.1:{port}/api/catalog',timeout=2);break
                    except OSError: time.sleep(.2)
                req=urllib.request.Request(f'http://127.0.0.1:{port}/api/import/project',data=body,headers={'Content-Type':'application/json'})
                try:
                    with OPEN(req,timeout=300) as r: status,answer=r.status,r.read()[:300]
                except urllib.error.HTTPError as e: status,answer=e.code,e.read()
                peak=next(int(l.split()[1]) for l in Path(f'/proc/{proc.pid}/status').read_text().splitlines() if l.startswith('VmHWM:'))/1024
            finally: proc.terminate();proc.wait(20)
            self.assertEqual(status,400,answer[:300]);self.assertIn('МБ',json.loads(answer)['error'])
            self.assertLess(peak,300,f'peak memory of the server {peak:.0f} MB')

if __name__=='__main__': unittest.main()
