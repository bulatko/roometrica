"""Checks of the camera track (oracle tools/oracle_camview.sh).

  times --poses poses.json --n 24 --out times.json
      times t=(N-1)/30 of n posed frames spread over the track.
  geom --project project.zip --poses poses.json --cloud cloud.ply --cams cams.json [--points 200] [--max-px 1]
      per frame: points of the cloud seen by K*T_cw (world of result.json) against the same points taken to the project by
      the converter's provenance.alignment and projected by the camera the app's JS built for t (cams.json from
      tests/camview_ui.py); max pixel error in 1280x720 must be <= --max-px.
  q-build --q Q --id ID --poses poses.json --out project.zip [--tool tools/build_demo_project.py]
      the -q project again by the build tool, name/url/video file of Q/ID/after/project.zip, with --poses.
  q-same --a new.zip --b after.zip --poses poses.json
      everything equal (every archive entry, project.json without cameraTrack); the track has every posed frame.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from camview_gate import read_ply  # noqa: E402


def project_matrix(al):  # converter mapping world of result.json -> project (tools/build_demo_project.py project_matrix)
    phi, (ox, oz), floor = al['rotationRad'], al['offset'], al['floorZ']
    c, s = math.cos(phi), math.sin(phi)
    return np.array([[c, s, 0., -ox], [0., 0., 1., -floor], [s, -c, 0., -oz], [0., 0., 0., 1.]])


def times(a):
    fr = json.load(open(a.poses))['frames']
    pick = [fr[int(i)] for i in np.linspace(0, len(fr) - 1, a.n)]
    json.dump([round((int(f['name'][:-4]) - 1) / 30, 6) for f in pick], open(a.out, 'w'))


def geom(a):
    proj = json.loads(zipfile.ZipFile(a.project).read('project.json'))
    poses = json.load(open(a.poses)); K = np.array(poses['camera']['K']); W, H = poses['camera']['width'], poses['camera']['height']
    by_t = {round((int(f['name'][:-4]) - 1) / 30, 6): f for f in poses['frames']}
    M = project_matrix(proj['provenance']['alignment'])
    X, _ = read_ply(a.cloud)
    rng = np.random.default_rng(1); X = X[rng.choice(len(X), min(len(X), 400000), replace=False)]
    Xh = np.c_[X, np.ones(len(X))]; Xp = Xh @ M.T
    cams = json.load(open(a.cams))['cams']
    worst = 0.; n = 0
    for c in cams:
        f = by_t[round(c['t'], 6)]; T = np.array(f['T_cw'])
        xc = Xh @ T.T; z = xc[:, 2]
        uv = (xc[:, :3] @ K.T)[:, :2] / np.maximum(z, 1e-9)[:, None]
        m = np.where((z > .3) & (uv[:, 0] >= 0) & (uv[:, 0] < W) & (uv[:, 1] >= 0) & (uv[:, 1] < H))[0]
        if len(m) < a.points: print(f'FAIL {f["name"]}: в кадре {len(m)} точек < {a.points}'); sys.exit(1)
        m = rng.choice(m, a.points, replace=False)
        V = np.array(c['view']).reshape(4, 4).T; P = np.array(c['proj']).reshape(4, 4).T  # column-major from three.js
        clip = Xp[m] @ (P @ V).T
        ndc = clip[:, :2] / clip[:, 3:4]
        js = np.c_[(ndc[:, 0] + 1) / 2 * W, (1 - ndc[:, 1]) / 2 * H]
        err = np.linalg.norm(js - uv[m], axis=1)
        worst = max(worst, float(err.max())); n += 1
        print(f'{"ok  " if err.max() <= a.max_px else "FAIL"} {f["name"]} t={c["t"]:.3f}: {a.points} точек, ошибка макс {err.max():.4f} px, медиана {np.median(err):.4f} px')
    if n < 20: print(f'FAIL кадров {n} < 20'); sys.exit(1)
    if worst > a.max_px: print(f'GEOM FAIL: максимум {worst:.4f} px > {a.max_px}'); sys.exit(1)
    print(f'GEOM OK: {n} кадров x {a.points} точек, максимум {worst:.4f} px')


def q_build(a):
    z = zipfile.ZipFile(os.path.join(a.q, a.id, 'after', 'project.zip')); p = json.loads(z.read('project.json'))
    d = tempfile.mkdtemp()
    try:
        video = os.path.join(d, p['demoVideo']['file']); os.symlink(os.path.abspath(os.path.join(a.q, a.id, 'src', 'video.mp4')), video)
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        cmd = [sys.executable, a.tool, '--result', os.path.join(a.q, a.id, 'after', 'result.json'), '--cad', os.path.join(a.q, a.id, 'after', 'cad'),
               '--cloud', os.path.join(a.q, a.id, 'src', 'cloud.ply'), '--video', video, '--source-url', p['demoVideo']['url'], '--name', p['name'],
               '--poses', a.poses, '--out', a.out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode: print(r.stdout[-2000:], r.stderr[-2000:]); sys.exit(f'q-build {a.id}: код {r.returncode}')
        print(f'built {a.out}: {p["name"]}')
    finally:
        shutil.rmtree(d)


def q_same(a):
    A, B = zipfile.ZipFile(a.a), zipfile.ZipFile(a.b)
    na, nb = sorted(A.namelist()), sorted(B.namelist())
    if na != nb: print(f'FAIL состав архива: {set(na) ^ set(nb)}'); sys.exit(1)
    diff = [n for n in na if n != 'project.json' and A.read(n) != B.read(n)]
    if diff: print(f'FAIL файлы различаются: {diff}'); sys.exit(1)
    ta, tb = A.read('project.json').decode(), B.read('project.json').decode()
    # The converter gives the result.json asset a random uuid on every build: map ids of assets equal by position, name and bytes.
    ida = json.loads(ta)['assets']; idb = json.loads(tb)['assets']; mapped = 0
    if len(ida) != len(idb): print(f'FAIL ассетов {len(ida)} != {len(idb)}'); sys.exit(1)
    for x, y in zip(ida, idb):
        if x['id'] != y['id'] and x['name'] == y['name'] and x.get('archivePath') == y.get('archivePath') and A.read(x['archivePath']) == B.read(y['archivePath']):
            ta = ta.replace(json.dumps(x['id']), json.dumps(y['id'])); mapped += 1
    pa, pb = json.loads(ta), json.loads(tb)
    tr = pa.pop('cameraTrack', None)
    if tr is None: print('FAIL нет cameraTrack'); sys.exit(1)
    if pa != pb:
        keys = [k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k)]; print(f'FAIL project.json различается (кроме трека): {keys}'); sys.exit(1)
    n = len(json.load(open(a.poses))['frames'])
    if len(tr['frames']) != n: print(f'FAIL кадров трека {len(tr["frames"])} != поз {n}'); sys.exit(1)
    print(f'SAME OK {os.path.basename(os.path.dirname(a.a))}: {len(na)} файлов совпали, project.json совпал без трека; трек {n} кадров, '
          f'K {tr["intrinsics"]}; случайных id ассетов сопоставлено {mapped}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['times', 'geom', 'q-build', 'q-same'])
    for k in ('poses', 'out', 'project', 'cloud', 'cams', 'q', 'id', 'a', 'b'): ap.add_argument('--' + k)
    ap.add_argument('--tool', default='tools/build_demo_project.py')
    ap.add_argument('--n', type=int, default=24); ap.add_argument('--points', type=int, default=200); ap.add_argument('--max-px', type=float, default=1.)
    a = ap.parse_args()
    {'times': times, 'geom': geom, 'q-build': q_build, 'q-same': q_same}[a.cmd](a)


if __name__ == '__main__':
    main()
