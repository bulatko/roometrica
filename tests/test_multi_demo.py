"""Several installed demo projects: list, served by slug, default, replacing on reinstall. Uses the real CAD of 881309 twice."""
import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from roomplan.storage import save_project
from server import Handler
from test_demo_project import ROOT, SAMPLE, fake_mp4, tool

CAD=SAMPLE/'real_cad_881309'

class MultiDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (CAD/'cad_objects.json').is_file():
            if os.environ.get('DEMO_REQUIRE_SAMPLE'): raise AssertionError('sample/real_cad_881309 отсутствует')
            raise unittest.SkipTest('нет sample/real_cad_881309')
        cls.tmp=tempfile.TemporaryDirectory();cls.dir=Path(cls.tmp.name);cls.data=cls.dir/'data'
        cls.env=patch.dict(os.environ,{'ROOMPLAN_DATA_DIR':str(cls.data)});cls.env.start()
        for name,seconds in (('a',3.),('b',7.)):
            (cls.dir/name).mkdir();fake_mp4(cls.dir/name/'video.mp4',seconds=seconds)  # same file name, different content
        cls.video_a=(cls.dir/'a'/'video.mp4').read_bytes();cls.video_b=(cls.dir/'b'/'video.mp4').read_bytes()
        for slug,title in (('apt-a','Квартира А'),('apt-b','Квартира Б'),('apt-a2','Квартира А новая')):
            project,_=tool().build(SAMPLE/'result.json',CAD,cls.dir/('b' if slug=='apt-b' else 'a')/'video.mp4','https://real.host/'+slug,title,SAMPLE/'cloud.ply')
            (cls.dir/f'{slug}.zip').write_bytes(save_project(project))
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.env.stop();cls.tmp.cleanup()
    def get(self,path):
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.url+path) as r: return r.status,r.read()
        except urllib.error.HTTPError as e: return e.code,e.read()
    def install(self,zip_name,video_dir,slug,*flags):
        return subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(self.dir/zip_name),str(self.dir/video_dir/'video.mp4'),slug,*flags],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    def listing(self): return json.loads(self.get('/api/demo-projects')[1])['projects']
    def project(self,slug=None):
        status,body=self.get('/api/demo-project'+('?slug='+urllib.parse.quote(slug) if slug else ''));return status,json.loads(body)

    def test_install_list_serve_default_replace(self):
        self.assertEqual(self.listing(),[]);self.assertIsNone(self.project()[1]['project'])
        self.assertEqual(self.install('apt-a.zip','a','apt-a').returncode,0)
        self.assertEqual([p['slug'] for p in self.listing()],['apt-a']);self.assertTrue(self.listing()[0]['default'],'the only project is the default')
        self.assertEqual(self.project()[1]['project']['name'],'Квартира А')
        out=self.install('apt-b.zip','b','apt-b');self.assertEqual(out.returncode,0,out.stderr)
        self.assertEqual({(p['slug'],p['name'],p['default']) for p in self.listing()},{('apt-a','Квартира А',True),('apt-b','Квартира Б',False)},'install without --default keeps the default')
        status,got=self.project('apt-b');self.assertEqual(status,200);p=got['project']
        self.assertEqual(p['name'],'Квартира Б','wrong project for slug');self.assertEqual(p['demoSlug'],'apt-b');self.assertEqual(p['demoVideo']['url'],'https://real.host/apt-b','wrong project for slug')
        self.assertEqual(self.project('apt-a')[1]['project']['name'],'Квартира А','wrong project for slug')
        self.assertEqual(self.project()[1]['project']['name'],'Квартира А','no slug means the default')
        # Same file name in both zips: each slug serves its own video bytes.
        fa,fb=self.project('apt-a')[1]['project']['demoVideo']['file'],p['demoVideo']['file'];self.assertNotEqual(fa,fb)
        self.assertEqual(self.get('/api/demo-video/'+fa),(200,self.video_a));self.assertEqual(self.get('/api/demo-video/'+fb),(200,self.video_b))
        # --default moves the default; reinstalling a slug replaces it, no third entry, no stale video.
        self.assertEqual(self.install('apt-b.zip','b','apt-b','--default').returncode,0)
        self.assertEqual(self.project()[1]['project']['name'],'Квартира Б');self.assertEqual([p['default'] for p in self.listing() if p['slug']=='apt-b'],[True])
        self.assertEqual(self.install('apt-a2.zip','a','apt-a').returncode,0)
        listed=self.listing();self.assertEqual(len(listed),2,'reinstall adds nothing');self.assertEqual({p['name'] for p in listed},{'Квартира А новая','Квартира Б'})
        self.assertEqual(self.project('apt-a')[1]['project']['name'],'Квартира А новая');self.assertEqual(self.project()[1]['project']['name'],'Квартира Б','reinstall keeps the default')
        self.assertEqual(sorted(f.name for f in (self.data/'demo_videos').iterdir()),sorted({fa,fb}),'one video per slug')
        self.assertEqual(self.project('nope')[0],404);self.assertEqual(self.project('../x')[0],400);self.assertEqual(self.install('apt-a.zip','a','bad--slug').returncode!=0,True)

if __name__=='__main__': unittest.main()
