"""A real floor through the real server (tools/oracle_bigserver.sh on x4): install as demo, open, models by url, save, export.
  python tests/test_big_floor.py <floor dir: <slug>.zip + <slug>--<record>.webm> <old project.zip> <old video> <result.json>
Writes raw numbers (sizes, counts, sha256 pairs, status codes) to result.json; tools/check_server_big.sh judges them.
Under unittest/pytest without BIG_FLOOR_DIR it is skipped (the floor lives on x4)."""
import base64
import hashlib
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
OPEN=urllib.request.build_opener(urllib.request.ProxyHandler({})).open
SEED=20261117
sha=lambda b:hashlib.sha256(b).hexdigest()
GLB='model/gltf-binary'

def call(url,body=None,headers=None,raw=False):
    """-> (status, headers, bytes, seconds, request bytes)."""
    data=None if body is None else (body if isinstance(body,bytes) else json.dumps(body).encode())
    req=urllib.request.Request(url,data=data,headers={'Content-Type':'application/json',**(headers or {})});t=time.time()
    try:
        with OPEN(req,timeout=600) as r: out=r.read();return r.status,dict(r.headers),out,time.time()-t,len(data or b'')
    except urllib.error.HTTPError as e: return e.code,dict(e.headers),e.read(),time.time()-t,len(data or b'')

def zip_models(path):
    """{asset id: sha256} of the model files of a portable project, read straight from the zip."""
    with zipfile.ZipFile(path) as z:
        p=json.loads(z.read('project.json'))
        return {a['id']:sha(z.read(a['archivePath'])) for a in p['assets'] if a.get('mime')==GLB and a.get('archivePath')}

def zip_shape(path):
    """Objects, model resources (several objects may share one assetId), objects whose assetId has no resource, entries assets/ of a zip."""
    with zipfile.ZipFile(path) as z:
        p=json.loads(z.read('project.json'));ids={a['id'] for a in p['assets']};models={a['id'] for a in p['assets'] if a.get('mime')==GLB}
        refs=[o['assetId'] for o in p['objects'] if o.get('assetId')]
        return {'objects':len(p['objects']),'withAsset':len(refs),'resources':len(models),'sharedResources':sum(1 for a in models if refs.count(a)>1) if len(refs)<5000 else None,
                'missingRefs':sorted({a for a in refs if a not in ids})[:5],'assetEntries':sum(1 for n in z.namelist() if n.startswith('assets/')),'recordings':len(p.get('recordings') or [])}

def keys_named(value,name):
    """Every value under a key `name`, anywhere in the JSON (in document order)."""
    out=[]
    if isinstance(value,dict):
        for k,v in value.items():
            if k==name: out.append(v)
            out+=keys_named(v,name)
    elif isinstance(value,list):
        for v in value: out+=keys_named(v,name)
    return out

def strip_urls(p):
    return {**p,'assets':[{k:v for k,v in a.items() if k!='url'} for a in p['assets']]}

class Server:
    def __init__(self,data):
        s=socket.socket();s.bind(('127.0.0.1',0));self.port=s.getsockname()[1];s.close()
        assert self.port!=8765
        self.proc=subprocess.Popen([sys.executable,'server.py','--port',str(self.port)],cwd=ROOT,env={**os.environ,'ROOMPLAN_DATA_DIR':str(data),'PYTHONDONTWRITEBYTECODE':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.url=f'http://127.0.0.1:{self.port}'
        for _ in range(150):
            try: OPEN(self.url+'/api/catalog',timeout=2);return
            except OSError: time.sleep(.2)
        raise RuntimeError('сервер не поднялся')
    def peak_mb(self):
        """VmHWM: the process's peak resident memory so far."""
        for line in Path(f'/proc/{self.proc.pid}/status').read_text().splitlines():
            if line.startswith('VmHWM:'): return int(line.split()[1])/1024
    def rss_mb(self):
        for line in Path(f'/proc/{self.proc.pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'): return int(line.split()[1])/1024
    def stop(self): self.proc.terminate();self.proc.wait(20)

def install(data,zip_path,video,slug):
    r=subprocess.run(['sh',str(ROOT/'tools'/'install_demo.sh'),str(zip_path),str(video),slug],env={**os.environ,'ROOMPLAN_DATA_DIR':str(data),'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True)
    return {'rc':r.returncode,'out':(r.stdout+r.stderr)[-600:]}

def run(floor_dir,old_zip,old_video,out):
    floor_dir=Path(floor_dir);slug=next(floor_dir.glob('*.zip')).stem;fzip=floor_dir/f'{slug}.zip'
    R={'floor':{'zip':str(fzip),'zipBytes':fzip.stat().st_size,'sha256':sha(fzip.read_bytes())}}
    tmp=Path(tempfile.mkdtemp(prefix='rp_server_big_'));data=tmp/'data'
    zm=zip_models(fzip);R['floor']['modelsInZip']=len(zm);R['floor']['shape']=zip_shape(fzip)
    with zipfile.ZipFile(fzip) as z: pz=json.loads(z.read('project.json'))
    R['floor']['glbBytes']=sum(i.file_size for i in zipfile.ZipFile(fzip).infolist() if i.filename.startswith('assets/'))
    demo_video=floor_dir/f'{slug}--{pz["demoVideo"]["file"]}'
    # (3) install into an empty data dir
    t=time.time();R['install']={**install(data,fzip,demo_video,slug),'sec':round(time.time()-t,2)}
    R['install']['videos']=sorted(f.name for f in (data/'demo_videos').iterdir()) if (data/'demo_videos').is_dir() else []
    R['install']['recordings']=sorted(f'{slug}--{r["video"]["file"]}' for r in pz.get('recordings',[]))
    srv=Server(data);rng=random.Random(SEED);pick=sorted(rng.sample(sorted(zm),30))
    try:
        R['floor']['rssBeforeOpenMB']=round(srv.rss_mb(),1)
        s,h,b,sec,_=call(f'{srv.url}/api/projects/demo-{slug}')
        R['open']={'status':s,'jsonBytes':len(b),'sec':round(sec,3),'peakMB':round(srv.peak_mb(),1)}
        p=json.loads(b)['project'] if s==200 else {'assets':[]}
        models=[a for a in p['assets'] if a.get('mime')==GLB]
        R['open']['warnings']=json.loads(b).get('warnings') if s==200 else None
        st=[]
        for rec in p.get('recordings') or []:
            fn=((rec.get('video') or {}).get('file')) if isinstance(rec,dict) else None
            if fn: st.append([fn,call(f'{srv.url}/api/demo-video/{slug}--{fn}',headers={'Range':'bytes=0-1023'})[0]])
        R['videos']={'recordings':len(p.get('recordings') or []),'checked':st}
        R['open'].update(objects=len(p.get('objects',[])),refsMissing=sorted({o['assetId'] for o in p.get('objects',[]) if o.get('assetId')}-{a['id'] for a in p['assets']})[:5])
        R['open'].update(models=len(models),withUrl=sum(1 for a in models if isinstance(a.get('url'),str) and a['url'].startswith('/api/')),withData=sum(1 for a in models if 'data' in a))
        s2,_,b2,sec2,_=call(f'{srv.url}/api/demo-project?slug={slug}')
        dp=json.loads(b2)['project'] if s2==200 else {'assets':[]}
        R['open']['demoRoute']={'status':s2,'jsonBytes':len(b2),'sec':round(sec2,3),'withUrl':sum(1 for a in dp['assets'] if a.get('url')),'withData':sum(1 for a in dp['assets'] if a.get('mime')==GLB and 'data' in a)}
        url={a['id']:a.get('url') for a in models}
        got=[];t=time.time()
        for aid in pick:
            if not url.get(aid): got.append([aid,zm[aid],None,None]);continue
            s,h,b,_,_=call(srv.url+url[aid]);got.append([aid,zm[aid],sha(b) if s==200 else None,h.get('Content-Type')])
        R['download']={'seed':SEED,'pairs':got,'sec':round(time.time()-t,3)}
        if url.get(pick[0]):
            s,h,b,_,_=call(srv.url+url[pick[0]]);etag=h.get('ETag')
            s304,_,b304,_,_=call(srv.url+url[pick[0]],headers={'If-None-Match':etag or ''})
            R['download'].update(etag=etag,contentLength=int(h.get('Content-Length',-1)),bodyLength=len(b),status304=s304,body304=len(b304))
        R['open']['peakAfterDownloadsMB']=round(srv.peak_mb(),1)
        # (4) save the first copy: one object moved, no data for models
        moved=rng.randrange(len(p['objects'])) if p.get('objects') else 0
        q=json.loads(json.dumps(p))
        if q.get('objects'): q['objects'][moved]['position'][0]+=.37
        ghost=json.loads(json.dumps(q));ghost['assets'].append({'id':'ghost-model','name':'ghost.glb','mime':GLB,'url':f'/api/projects/demo-{slug}/asset/ghost-model'})
        s,_,b,sec,size=call(f'{srv.url}/api/projects/demo-{slug}/save',{'project':q})
        R['save']={'status':s,'requestBytes':size,'sec':round(sec,2),'dataInRequest':sum(1 for a in q['assets'] if a.get('mime')==GLB and 'data' in a),'peakMB':round(srv.peak_mb(),1)}
        pid=json.loads(b).get('id') if s==200 else None;R['save']['id']=pid
        if pid and (data/'projects'/pid/'project.zip').is_file(): R['save']['shape']=zip_shape(data/'projects'/pid/'project.zip')  # the saved file itself, before any reading
        sg,_,bg,_,_=call(f'{srv.url}/api/projects/demo-{slug}/save',{'project':ghost});R['save']['ghost']={'status':sg,'error':json.loads(bg).get('error','')[:200]}
        if pid:
            s,_,b,sec,_=call(f'{srv.url}/api/projects/{pid}');r=json.loads(b)['project']
            rm=[a for a in r['assets'] if a.get('mime')==GLB];ru={a['id']:a.get('url') for a in rm}
            pairs=[]
            for aid in pick:
                if not ru.get(aid): pairs.append([aid,zm[aid],None]);continue
                s3,_,b3,_,_=call(srv.url+ru[aid]);pairs.append([aid,zm[aid],sha(b3) if s3==200 else None])
            src=data/'projects'/pid/'source.zip'
            R['reread']={'status':s,'models':len(rm),'withData':sum(1 for a in rm if 'data' in a),'movedId':q['objects'][moved]['id'],
                         'movedX':[q['objects'][moved]['position'][0],r['objects'][moved]['position'][0]],'movedXBefore':p['objects'][moved]['position'][0],
                         'pairs':pairs,'sourceSha':sha(src.read_bytes()) if src.is_file() else None,'shape':zip_shape(data/'projects'/pid/'project.zip'),'allModels':(lambda m:{'count':len(m),'same':m==zm,'differ':sorted(k for k in zm if m.get(k)!=zm[k])[:5]})(zip_models(data/'projects'/pid/'project.zip')),
                         'sameExceptUrls':strip_urls(r)==strip_urls(q)}
            for key in ['levels','recordings','keepHeight','patch','baseLevel','level']:
                R['reread'][key]=[len(keys_named(q,key)),len(keys_named(r,key)),keys_named(q,key)==keys_named(r,key),len(keys_named(pz,key))]
            # (7) the client's ZIP: validate then export, both without data; the ZIP opens again
            s,_,b,sec,size=call(f'{srv.url}/api/validate',{'project':r});v=json.loads(b).get('project') if s==200 else None
            R['export']={'validateStatus':s,'validateSec':round(sec,2),'validateRequestBytes':size,'validateWithData':sum(1 for a in (v or {}).get('assets',[]) if a.get('mime')==GLB and 'data' in a)}
            s,h,b,sec,size=call(f'{srv.url}/api/export/project',{'project':v or r});R['export'].update(status=s,sec=round(sec,2),requestBytes=size,zipBytes=len(b))
            if s==200:
                ez=tmp/'export.zip';ez.write_bytes(b);em=zip_models(ez)
                R['export'].update(shape=zip_shape(ez),models=len(em),pairs=[[aid,zm[aid],em.get(aid)] for aid in pick])
                sys.path.insert(0,str(ROOT));from roomplan.storage import read_archive
                try:  # the loader of stored projects (install, open): models by url, read from the zip directory
                    os.environ['ROOMPLAN_DATA_DIR']=str(tmp/'loader');lp,_=read_archive(ez,lambda f:'/api/projects/x/asset/'+f['id'])
                    R['export']['reopen']={'ok':True,'loader':'read_archive','models':sum(1 for a in lp['assets'] if a.get('mime')==GLB and a.get('url')),'objects':len(lp['objects'])};del lp
                except Exception as e: R['export']['reopen']={'ok':False,'error':str(e)[:200]}
                # «Открыть проект ZIP» of the floor's ZIP: too big to inline (models ~272 MB) -> stored as a local project, models by url
                si,_,bi,isec,isize=call(f'{srv.url}/api/import/project',{'data':base64.b64encode(b).decode()})
                ij=json.loads(bi) if si in (200,400) else {}
                R['export']['importRoute']={'status':si,'error':ij.get('error','')[:200],'stored':ij.get('stored'),'id':ij.get('id'),'sec':round(isec,2),'requestBytes':isize,'answerBytes':len(bi)}
                if ij.get('stored') and ij.get('id'):
                    ip=ij['project'];im=[a for a in ip['assets'] if a.get('mime')==GLB];iu={a['id']:a.get('url') for a in im}
                    lst=json.loads(call(f'{srv.url}/api/projects')[2])['projects']
                    R['export']['importRoute'].update(models=len(im),withUrl=sum(1 for a in im if isinstance(a.get('url'),str) and a['url'].startswith(f'/api/projects/{ij["id"]}/asset/')),
                        withData=sum(1 for a in im if 'data' in a),listedLocal=any(x['id']==ij['id'] and x['kind']=='local' for x in lst),
                        pairs=[[aid,zm[aid],sha(call(srv.url+iu[aid])[2]) if iu.get(aid) else None] for aid in pick],
                        sourceSameAsZip=sha((data/'projects'/ij['id']/'source.zip').read_bytes())==sha(b),shape=zip_shape(data/'projects'/ij['id']/'project.zip'),
                        objects=len(ip['objects']),refsMissing=sorted({o['assetId'] for o in ip['objects'] if o.get('assetId')}-{a['id'] for a in ip['assets']})[:5])
            for route in ['/api/validate','/api/export/project']:
                sg,_,bg,_,_=call(srv.url+route,{'project':ghost});R['export'][f'ghost {route}']=sg
        # (5) the old project
        R['old']={'install':install(data,old_zip,old_video,'creek-beach-q')}
        om=zip_models(old_zip)
        s,_,b,_,_=call(f'{srv.url}/api/projects/demo-creek-beach-q');o=json.loads(b)['project'] if s==200 else {'assets':[],'objects':[]}
        ou={a['id']:a.get('url') for a in o['assets'] if a.get('mime')==GLB}
        with zipfile.ZipFile(old_zip) as z:
            oj=json.loads(z.read('project.json'));other={a['id']:sha(z.read(a['archivePath'])) for a in oj['assets'] if a.get('mime')!=GLB}
        R['old'].update(status=s,models=len(ou),modelsInZip=len(om),withUrl=sum(1 for u in ou.values() if u),
                        pairs=[[aid,om[aid],sha(call(srv.url+ou[aid])[2]) if ou.get(aid) else None] for aid in sorted(om)],
                        otherData=[[a['id'],other.get(a['id']),sha(base64.b64decode(a['data'])) if 'data' in a else None] for a in o['assets'] if a.get('mime')!=GLB])
        if o.get('objects'): o['objects'][0]['position'][2]+=.1
        s,_,b,_,_=call(f'{srv.url}/api/projects/demo-creek-beach-q/save',{'project':o});opid=json.loads(b).get('id') if s==200 else None
        R['old']['saveStatus']=s
        if opid:
            s,_,b,_,_=call(f'{srv.url}/api/projects/{opid}');o2=json.loads(b)['project']
            u2={a['id']:a.get('url') for a in o2['assets'] if a.get('mime')==GLB}
            R['old']['reread']={'status':s,'pairs':[[aid,om[aid],sha(call(srv.url+u2[aid])[2]) if u2.get(aid) else None] for aid in sorted(om)],
                                'otherData':[[a['id'],other.get(a['id']),sha(base64.b64decode(a['data'])) if 'data' in a else None] for a in o2['assets'] if a.get('mime')!=GLB],
                                'sameExceptUrls':strip_urls(o2)==strip_urls(o)}
        # (6) limits and the floor threshold, the client's url never kept
        lim={}
        base=json.loads(json.dumps(o));i=next(k for k,x in enumerate(base['objects']) if x.get('assetId'))
        for y in [-.25,-.35]:
            t=json.loads(json.dumps(base));t['objects'][i]['position'][1]=y;lim[str(y)]=call(f'{srv.url}/api/validate',{'project':t})[0]
        for n in [5000,5001]:
            t=json.loads(json.dumps(base));t['assets']+=[{'id':f'f{k}','name':'f.bin','mime':'application/octet-stream','data':'AA=='} for k in range(n-len(t['assets']))]
            lim[f'assets {n}']=call(f'{srv.url}/api/validate',{'project':t})[0]
        t=json.loads(json.dumps(base));fa=next(a for a in t['assets'] if a.get('mime')==GLB)
        fa.pop('url');fa['data']=base64.b64encode(b'glTF'+bytes(16)).decode();fa['url']='https://example.invalid/x.glb'
        s,_,b,_,_=call(f'{srv.url}/api/projects/create',{'project':t});cid=json.loads(b).get('id') if s==200 else None
        c=json.loads(call(f'{srv.url}/api/projects/{cid}')[2])['project'] if cid else {'assets':[]}
        lim['foreignUrl']={'create':s,'url':next((a.get('url') for a in c['assets'] if a['id']==fa['id']),None),'expect':f'/api/projects/{cid}/asset/{fa["id"]}'}
        t=json.loads(json.dumps(base));ga=next(a for a in t['assets'] if a.get('mime')==GLB);ga['url']='https://example.invalid/x.glb'
        lim['foreignUrlOnly']=call(f'{srv.url}/api/validate',{'project':t})[0]
        # an archive whose model has only a foreign url (no data, no file): refused on install and on open
        with zipfile.ZipFile(old_zip) as z:
            gz=tmp/'ghost.zip'
            with zipfile.ZipFile(gz,'w') as w:
                for info in z.infolist():
                    if info.filename!='project.json': w.writestr(info,z.read(info))
                gj=json.loads(z.read('project.json'));g=next(a for a in gj['assets'] if a.get('mime')==GLB);g.pop('archivePath');g['url']='https://example.invalid/x.glb'
                w.writestr('project.json',json.dumps(gj))
        lim['ghostArchiveInstall']=install(data,gz,old_video,'ghostarch')['rc']
        (data/'demo_project'/'ghostarch2.zip').write_bytes(gz.read_bytes())
        lim['ghostArchiveOpen']=call(f'{srv.url}/api/projects/demo-ghostarch2')[0]
        R['limits']=lim
    except Exception as e:  # a half-done run is still written: the judge sees what was reached
        import traceback;R['error']=traceback.format_exc()[-1500:]
    finally:
        srv.stop();Path(out).write_text(json.dumps(R,ensure_ascii=False,indent=1))
    return R

class BigFloor(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('BIG_FLOOR_DIR'),'the floor is on x4 (tools/oracle_bigserver.sh)')
    def test_floor(self):
        R=run(os.environ['BIG_FLOOR_DIR'],os.environ['BIG_OLD_ZIP'],os.environ['BIG_OLD_VIDEO'],os.environ.get('BIG_OUT','/dev/null'))
        self.assertEqual(R['open']['withUrl'],R['floor']['modelsInZip'])

if __name__=='__main__':
    if len(sys.argv)==5: run(*sys.argv[1:]);print('BIG FLOOR DONE')
    else: unittest.main()
