"""Rehearsal of the release on the owner's Mac (RELEASE_BIG.md), on x4, on a copy of a data directory built as the owner's:
  python tests/test_big_release.py <old app dir (0c74d63)> <inputs dir> <result.json>
inputs: creek-beach-q.zip + creek.mp4 (the demo), pilots/<slug>.zip + <slug>.webm (the faculty's pilots), fac-floor-2.zip (imported).
Steps, each recording which projects open (and with how many models, downloaded and compared byte for byte with the archive):
 S1 the old server: the demos installed by the OLD installer, a local copy of creek-beach-q and of the first pilot saved (old client: data)
 S2 the new server (this checkout) on the same directory: everything opens; release_check.sh; a local copy saved (models without data),
    a pilot's first save, the floor's ZIP imported (stored)
 S3 the rollback: the old server again on the same directory: what opens, what can be saved again.
Without RELEASE_OLD_APP it is skipped under unittest (x4 only, tools/x4_bigserver.sh release)."""
import base64, hashlib, json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
sha = lambda b: hashlib.sha256(b).hexdigest()

def call(url, body=None, headers=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with OPEN(req, timeout=600) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

class Server:
    def __init__(self, app, data, log):
        s = socket.socket(); s.bind(('127.0.0.1', 0)); self.port = s.getsockname()[1]; s.close(); assert self.port != 8765
        self.proc = subprocess.Popen([sys.executable, 'server.py', '--port', str(self.port)], cwd=app, env={**os.environ, 'ROOMPLAN_DATA_DIR': str(data), 'PYTHONDONTWRITEBYTECODE': '1'},
                                     stdout=open(log, 'ab'), stderr=subprocess.STDOUT)
        self.url = f'http://127.0.0.1:{self.port}'
        for _ in range(150):
            try: OPEN(self.url + '/api/catalog', timeout=2); return
            except OSError: time.sleep(.2)
        raise RuntimeError('сервер не поднялся')
    def stop(self): self.proc.terminate(); self.proc.wait(20)

def archive_of(data, pid):
    return data / 'demo_project' / f'{pid[5:]}.zip' if pid.startswith('demo-') else data / 'projects' / pid / 'project.zip'

def zip_files(path):
    """{asset id: sha256} of every asset of a portable project."""
    with zipfile.ZipFile(path) as z:
        p = json.loads(z.read('project.json'))
        return {a['id']: sha(z.read(a['archivePath'])) for a in p.get('assets', []) if a.get('archivePath')}

def survey(srv, data):
    """-> {project id: {status, error, objects, models, byUrl, same}}: every project of the list opened; models compared with the archive."""
    s, b = call(srv.url + '/api/projects'); lst = json.loads(b)['projects'] if s == 200 else []
    out = {'_list': {'status': s, 'ids': [p['id'] for p in lst], 'broken': [p['id'] for p in lst if p.get('broken')]}}
    for item in lst:
        pid = item['id']; s, b = call(f'{srv.url}/api/projects/{pid}'); r = {'status': s}
        if s != 200: r['error'] = json.loads(b).get('error', '')[:200]; out[pid] = r; continue
        p = json.loads(b)['project']; want = zip_files(archive_of(data, pid)); got = {}
        for a in p['assets']:
            if 'data' in a: got[a['id']] = sha(base64.b64decode(a['data']))
            elif a.get('url'):
                s2, b2 = call(srv.url + a['url']); got[a['id']] = sha(b2) if s2 == 200 else None
        r.update(objects=len(p['objects']), assets=len(p['assets']), byUrl=sum(1 for a in p['assets'] if a.get('url')), same=got == want, name=p.get('name'))
        out[pid] = r
    return out

def save(srv, pid, strip_models, move=True):
    s, b = call(f'{srv.url}/api/projects/{pid}')
    if s != 200: return {'status': s, 'error': json.loads(b).get('error', '')[:200]}
    p = json.loads(b)['project']
    if move and p['objects']: p['objects'][0]['position'][0] += .25
    if strip_models: p['assets'] = [{k: v for k, v in a.items() if not (k == 'data' and a.get('url'))} for a in p['assets']]
    t = time.time(); s, b = call(f'{srv.url}/api/projects/{pid}/save', {'project': p})
    return {'status': s, 'sec': round(time.time() - t, 2), 'id': json.loads(b).get('id') if s == 200 else None, 'error': '' if s == 200 else json.loads(b).get('error', '')[:200]}

def run(old_app, inputs, out):
    inputs = Path(inputs); tmp = Path(tempfile.mkdtemp(prefix='rp_server_big_rel_')); data = tmp / 'data'; log = tmp / 'servers.log'
    R = {'sha': os.environ.get('RPSB_SHA', ''), 'old': os.environ.get('RELEASE_OLD_SHA', ''), 'steps': {}}
    try:
        # S0: the demos by the OLD installer (as the owner's data were made)
        inst = {}
        pilots = sorted(p.stem for p in (inputs / 'pilots').glob('*.zip'))
        for zp, video, slug in [(inputs / 'creek-beach-q.zip', inputs / 'creek.mp4', 'creek-beach-q')] + [(inputs / 'pilots' / f'{s}.zip', inputs / 'pilots' / f'{s}.webm', s) for s in pilots]:
            r = subprocess.run(['sh', str(Path(old_app) / 'tools' / 'install_demo.sh'), str(zp), str(video), slug], env={**os.environ, 'ROOMPLAN_DATA_DIR': str(data)}, capture_output=True, text=True)
            inst[slug] = {'rc': r.returncode, 'err': r.stderr[-300:]}
        R['install'] = inst
        # S1: the old server, copies saved the old way
        srv = Server(old_app, data, log)
        try:
            S = {'survey': survey(srv, data), 'saved': {}}
            for pid in ['demo-creek-beach-q', f'demo-{pilots[0]}']: S['saved'][pid] = save(srv, pid, strip_models=False)
            S['after'] = survey(srv, data)
        finally: srv.stop()
        R['steps']['S1 old'] = S
        shutil.copytree(data, tmp / 'data_before_new')
        # S2: the new server on the same directory
        srv = Server(ROOT, data, log)
        try:
            S = {'survey': survey(srv, data), 'saved': {}}
            chk = subprocess.run(['sh', str(ROOT / 'tools' / 'release_check.sh'), srv.url + '/', 'demo-creek-beach-q', f'demo-{pilots[0]}'], capture_output=True, text=True)
            S['releaseCheck'] = {'rc': chk.returncode, 'out': chk.stdout[-1500:]}
            locals_ = [p for p in S['survey']['_list']['ids'] if not p.startswith('demo-')]
            for pid in locals_ + [f'demo-{pilots[1]}']: S['saved'][pid] = save(srv, pid, strip_models=True)
            fz = (inputs / 'fac-floor-2.zip').read_bytes(); t = time.time()
            s, b = call(srv.url + '/api/import/project', {'data': base64.b64encode(fz).decode()}); j = json.loads(b) if s in (200, 400) else {}
            S['importFloor'] = {'status': s, 'stored': j.get('stored'), 'id': j.get('id'), 'sec': round(time.time() - t, 2), 'error': j.get('error', '')[:200]}
            S['after'] = survey(srv, data)
        finally: srv.stop()
        R['steps']['S2 new'] = S
        # S3: the rollback
        srv = Server(old_app, data, log)
        try:
            S = {'survey': survey(srv, data), 'saved': {}}
            for pid in [p for p in S['survey']['_list']['ids'] if not p.startswith('demo-')]: S['saved'][pid] = save(srv, pid, strip_models=False, move=False)
            S['after'] = survey(srv, data)
        finally: srv.stop()
        R['steps']['S3 rollback'] = S
        R['floorImportId'] = R['steps']['S2 new'].get('importFloor', {}).get('id')
    except Exception:
        import traceback; R['error'] = traceback.format_exc()[-1500:]
    finally:
        R['serverLog'] = log.read_text(errors='replace')[-3000:] if log.is_file() else ''
        Path(out).write_text(json.dumps(R, ensure_ascii=False, indent=1)); shutil.rmtree(tmp, ignore_errors=True)
    return R

class Release(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('RELEASE_OLD_APP'), 'x4 only (tools/x4_bigserver.sh release)')
    def test_release(self): run(os.environ['RELEASE_OLD_APP'], os.environ['RELEASE_INPUTS'], os.environ.get('RELEASE_OUT', '/dev/null'))

if __name__ == '__main__':
    if len(sys.argv) == 4: R = run(*sys.argv[1:]); print('RELEASE REHEARSAL DONE' if not R.get('error') else 'RELEASE REHEARSAL ERROR')
    else: unittest.main()
