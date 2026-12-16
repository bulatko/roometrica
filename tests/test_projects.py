"""Local projects on the server: create, list, open, save with an edit, restart the server, open again; the source stays byte for byte;
deleting a local copy leaves the demo archive; a broken project on disk does not break the list. Uses the real CAD of 881309."""
import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from roomplan.storage import save_project
from test_demo_project import ROOT, SAMPLE, tool

CAD=SAMPLE/'real_cad_881309'
PNG=base64.b64encode(bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000'
    '1f15c4890000000d49444154789c6360f8cfc0f01f0005000201a2d1cc6e0000000049454e44ae426082')).decode()
OPEN=urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # loopback: never through an environment proxy
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()

class ProjectStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (CAD/'cad_objects.json').is_file():
            if os.environ.get('DEMO_REQUIRE_SAMPLE'): raise AssertionError('sample/real_cad_881309 отсутствует')
            raise unittest.SkipTest('нет sample/real_cad_881309')
        cls.tmp=tempfile.TemporaryDirectory();cls.dir=Path(cls.tmp.name);cls.data=cls.dir/'data'
        (cls.data/'demo_project').mkdir(parents=True);(cls.data/'demo_videos').mkdir()
        video=SAMPLE/'video_ls1280_fps30.mp4'
        project,_=tool().build(SAMPLE/'result.json',CAD,video,'https://real.host/apt','Квартира 881309',SAMPLE/'cloud.ply')
        cls.demo_zip=cls.data/'demo_project'/'apt.zip';cls.demo_zip.write_bytes(save_project(project));cls.demo_sha=sha(cls.demo_zip)
        cls.proc=None
    @classmethod
    def tearDownClass(cls):
        cls.stop();cls.tmp.cleanup()
    @classmethod
    def start(cls):
        s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
        env={**os.environ,'ROOMPLAN_DATA_DIR':str(cls.data),'PYTHONDONTWRITEBYTECODE':'1'}
        cls.proc=subprocess.Popen([sys.executable,'server.py','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        cls.url=f'http://127.0.0.1:{port}'
        for _ in range(100):
            try: OPEN(cls.url+'/api/catalog',timeout=2);return
            except OSError: time.sleep(.2)
        raise AssertionError('сервер не поднялся')
    @classmethod
    def stop(cls):
        if cls.proc: cls.proc.terminate();cls.proc.wait(10);cls.proc=None
    def call(self,path,body=None,headers=None):
        data=None if body is None else json.dumps(body).encode()
        req=urllib.request.Request(self.url+path,data=data,headers={'Content-Type':'application/json',**(headers or {})})
        try:
            with OPEN(req,timeout=60) as r: raw=r.read();return r.status,(json.loads(raw) if 'json' in r.headers['Content-Type'] else raw)
        except urllib.error.HTTPError as e: return e.code,json.loads(e.read())
    def test_store_lifecycle(self):
        self.start()
        code,lst=self.call('/api/projects');self.assertEqual(code,200)
        self.assertEqual([(p['id'],p['kind']) for p in lst['projects']],[('demo-apt','demo')])
        card=lst['projects'][0];self.assertEqual(card['rooms'],3);self.assertGreater(card['area'],10);self.assertEqual(len(card['walls']),30)
        # create (built-in project) -> listed
        code,made=self.call('/api/projects/create',{});self.assertEqual(code,200,made);new=made['id']
        self.assertIn(new,[p['id'] for p in self.call('/api/projects')[1]['projects']])
        # open the demo, move a wall, save: a local copy appears, the demo card goes, the archive is untouched
        code,opened=self.call('/api/projects/demo-apt');self.assertEqual(code,200)
        p=opened['project'];w=p['walls'][0];orig=[list(w['a']),list(w['b'])]
        w['a'][0]+=.4;w['b'][0]+=.4;edited=[list(w['a']),list(w['b'])]
        code,saved=self.call('/api/projects/demo-apt/save',{'project':p,'thumbnail':'data:image/png;base64,'+PNG});self.assertEqual(code,200,saved)
        local=saved['id'];self.assertRegex(local,r'^[0-9a-f]{12}$')
        self.assertEqual(sha(self.demo_zip),self.demo_sha,'демо-архив изменился при сохранении')
        source_zip=self.data/'projects'/local/'source.zip';self.assertEqual(sha(source_zip),self.demo_sha,'исходник — не байт-в-байт демо-архив')
        ids=[p['id'] for p in self.call('/api/projects')[1]['projects']];self.assertIn(local,ids);self.assertNotIn('demo-apt',ids)
        # a second save from the demo id (another tab) lands in the same copy
        self.assertEqual(self.call('/api/projects/demo-apt/save',{'project':p})[1]['id'],local)
        # restart the server: the edit is there, the source is the original
        self.stop();self.start()
        code,back=self.call('/api/projects/'+local);self.assertEqual(code,200)
        bw=next(x for x in back['project']['walls'] if x['id']==w['id'])
        for got,want in zip([bw['a'],bw['b']],edited): self.assertLess(max(abs(a-b) for a,b in zip(got,want)),1e-6,'правка потерялась после рестарта')
        self.assertEqual(back['project']['demoVideo']['file'],'apt--video_ls1280_fps30.mp4');self.assertEqual(len(back['project']['assets']),len(p['assets']))
        code,src=self.call(f'/api/projects/{local}/source');self.assertEqual(code,200)
        sw=next(x for x in src['project']['walls'] if x['id']==w['id']);self.assertEqual([sw['a'],sw['b']],orig)
        self.assertEqual(src['project']['demoVideo']['file'],'apt--video_ls1280_fps30.mp4')
        back['project']['walls'][1]['thickness']=.2;self.assertEqual(self.call(f'/api/projects/{local}/save',{'project':back['project']})[0],200)
        self.assertEqual(sha(source_zip),self.demo_sha,'исходник переписан вторым сохранением')
        code,thumb=self.call(f'/api/projects/{local}/thumb');self.assertEqual(code,200);self.assertEqual(thumb[:4],b'\x89PNG')
        # invalid project: refused, nothing written
        before=sha(self.data/'projects'/local/'project.zip');bad=json.loads(json.dumps(back['project']));bad['walls'][0]['b']=bad['walls'][0]['a']
        self.assertEqual(self.call(f'/api/projects/{local}/save',{'project':bad})[0],400);self.assertEqual(sha(self.data/'projects'/local/'project.zip'),before)
        # foreign origin, bad id, unknown id
        self.assertEqual(self.call(f'/api/projects/{local}/save',{'project':None},{'Origin':'http://evil.example'})[0],403)
        self.assertEqual(self.call('/api/projects/..%2e%2e')[0],400);self.assertEqual(self.call('/api/projects/0123456789ab')[0],404)
        # a broken project on disk is listed as broken, the rest still open
        junk=self.data/'projects'/'abcdefabcdef';junk.mkdir();(junk/'meta.json').write_text('{not json');(junk/'project.zip').write_bytes(b'PK nope')
        code,lst=self.call('/api/projects');self.assertEqual(code,200)
        byid={p['id']:p for p in lst['projects']};self.assertTrue(byid['abcdefabcdef']['broken']);self.assertFalse(byid[local].get('broken'))
        self.assertIn(self.call('/api/projects/abcdefabcdef')[0],(400,404))
        # delete: the local copy goes, the demo archive stays and is listed again; the demo cannot be deleted
        self.assertEqual(self.call('/api/projects/demo-apt/delete',{})[0],400)
        self.assertEqual(self.call(f'/api/projects/{local}/delete',{})[0],200)
        self.assertFalse((self.data/'projects'/local).exists());self.assertEqual(sha(self.demo_zip),self.demo_sha)
        ids=[p['id'] for p in self.call('/api/projects')[1]['projects']];self.assertIn('demo-apt',ids);self.assertNotIn(local,ids)
        self.assertEqual(self.call('/api/projects/abcdefabcdef/delete',{})[0],200)  # a broken one can be removed too

if __name__=='__main__': unittest.main()
