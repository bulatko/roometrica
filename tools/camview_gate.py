"""Camera-track gates (run on x4).

  time-cache --id ID --data DATA --video V --tag TAG [--cache sample/camview]
      cache P1 inputs: 6 tract frames frames_all/NNNNNN.jpg spread over the posed range and the app video frames
      around t=(N-1)/30 (160x90 gray + pts) -> <cache>/<ID>/time_<TAG>.npz. Reads DATA/runs/ID (x4 tree), no network.
  time-check --id ID --tag TAG [--cache ...]
      P1 from the cache only: best-matching app video frame for each tract frame; offset in 30 fps frames must be 0 +-1.
  cloud --id ID --data DATA --cloud PLY --out DIR [--cache ...]
      P2: cloud projected by K*T_cw onto tract frames: share of points in frame, gray correlation point colour vs pixel
      against a control (pose of a far frame), overlay pngs.
"""
import argparse
import json
import os
import re
import subprocess
import sys

import numpy as np
from PIL import Image

W, H = 160, 90
WIN = 0.125  # s, +-3.75 frames of 30 fps


def poses(cache, vid):
    return json.load(open(os.path.join(cache, vid, 'poses.json')))


def frame_no(name):
    return int(name.split('.')[0])


def thumb(img):
    return np.asarray(img.convert('L').resize((W, H), Image.BILINEAR), dtype=np.float32)


def decode(video):
    """All frames of the video as 160x90 gray + pts_time (from showinfo)."""
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'info', '-i', video, '-vf', f'scale={W}:{H}:flags=bilinear,format=gray,showinfo',
                        '-f', 'rawvideo', '-'], capture_output=True, check=True)
    pts = [float(m) for m in re.findall(r'pts_time:\s*([-0-9.e]+)', p.stderr.decode('utf8', 'replace'))]
    fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W)
    if len(pts) != len(fr):
        raise SystemExit(f'decode: {len(fr)} frames, {len(pts)} pts')
    return fr.astype(np.float32), np.array(pts)


def time_cache(a):
    d = poses(a.cache, a.id)
    names = [f['name'] for f in d['frames']]
    pick = [names[int(round(i))] for i in np.linspace(len(names) * 0.03, len(names) * 0.97 - 1, 6)]
    tract = np.stack([thumb(Image.open(os.path.join(a.data, 'runs', a.id, 'work_ls1280_fps30', 'frames_all', n))) for n in pick])
    fr, pts = decode(a.video)
    win_f, win_t, win_n = [], [], []
    for n in pick:
        t = (frame_no(n) - 1) / 30
        sel = np.where(np.abs(pts - t) <= WIN)[0]
        win_f.append(fr[sel]); win_t.append(pts[sel]); win_n.append(np.full(len(sel), frame_no(n)))
    out = os.path.join(a.cache, a.id, f'time_{a.tag}.npz')
    np.savez_compressed(out, names=np.array(pick), tract=tract, app=np.concatenate(win_f), app_t=np.concatenate(win_t),
                        app_n=np.concatenate(win_n), video=os.path.basename(a.video), video_frames=len(pts))
    print(f'cached {out}: {len(pick)} tract frames, {sum(len(x) for x in win_f)} app frames of {len(pts)}')


def nerr(x, y):
    x = (x - x.mean()) / (x.std() + 1e-6); y = (y - y.mean()) / (y.std() + 1e-6)
    return float(np.mean((x - y) ** 2))


def time_check(a):
    z = np.load(os.path.join(a.cache, a.id, f'time_{a.tag}.npz'))
    bad = 0
    for k, n in enumerate(z['names']):
        N = frame_no(str(n)); t = (N - 1) / 30
        sel = np.where(z['app_n'] == N)[0]
        errs = [nerr(z['tract'][k], z['app'][i]) for i in sel]
        b = int(np.argmin(errs)); off = (z['app_t'][sel[b]] - t) * 30
        curve = ' '.join(f'{(z["app_t"][i] - t) * 30:+.1f}:{e:.3f}' for i, e in zip(sel, errs))
        ok = abs(off) <= 1.0 + 1e-6
        bad += not ok
        print(f'{"ok  " if ok else "FAIL"} {a.id} {a.tag} {N:06d} t={t:7.3f}s best {off:+.2f} fr30 err {errs[b]:.4f} | {curve}')
    if bad:
        raise SystemExit(f'TIME {a.id} {a.tag}: {bad} frames off by > 1')
    print(f'TIME {a.id} {a.tag} OK')


def read_ply(path):
    raw = open(path, 'rb').read()
    end = raw.index(b'end_header\n') + len(b'end_header\n')
    head = raw[:end].decode()
    n = int(re.search(r'element vertex (\d+)', head).group(1))
    props = re.findall(r'property (\w+) (\w+)', head)
    tp = {'float': 'f4', 'double': 'f8', 'uchar': 'u1', 'int': 'i4', 'uint': 'u4'}
    dt = np.dtype([(nm, '<' + tp[t]) for t, nm in props])
    v = np.frombuffer(raw, dt, n, end)
    return np.stack([v['x'], v['y'], v['z']], 1).astype(np.float64), np.stack([v['red'], v['green'], v['blue']], 1).astype(np.float32)


def project(K, T, X):
    c = X @ T[:3, :3].T + T[:3, 3]
    z = c[:, 2]
    uv = c[:, :2] / np.maximum(z, 1e-9)[:, None] * [K[0][0], K[1][1]] + [K[0][2], K[1][2]]
    return uv, z


def cloud(a):
    d = poses(a.cache, a.id)
    K = d['camera']['K']; w, h = d['camera']['width'], d['camera']['height']
    X, C = read_ply(a.cloud)
    rng = np.random.default_rng(0)
    i = rng.choice(len(X), min(len(X), 300000), replace=False); X, C = X[i], C[i]
    g = C @ [0.299, 0.587, 0.114]
    fr = d['frames']; os.makedirs(a.out, exist_ok=True)
    rows = []
    for j in np.linspace(len(fr) * 0.1, len(fr) * 0.9, 8).astype(int):
        f = fr[j]; ctrl = fr[(j + len(fr) // 2) % len(fr)]
        img = np.asarray(Image.open(os.path.join(a.data, 'runs', a.id, 'work_ls1280_fps30', 'frames_all', f['name'])).convert('RGB'))
        gi = img.astype(np.float32) @ [0.299, 0.587, 0.114]
        res = []
        for T in (np.array(f['T_cw']), np.array(ctrl['T_cw'])):
            uv, z = project(K, T, X)
            m = (z > 0.1) & (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
            u = uv[m].astype(int)
            res.append((m.mean(), float(np.corrcoef(g[m], gi[u[:, 1], u[:, 0]])[0, 1]) if m.sum() > 50 else float('nan'), m, uv, z))
        rows.append((f['name'], res[0][0], res[0][1], res[1][1]))
        print(f'{a.id} {f["name"]}: in frame {res[0][0]:.3f}, corr point/pixel {res[0][1]:+.3f} (control pose {ctrl["name"]}: {res[1][1]:+.3f})')
        if len(rows) <= 2:
            m, uv, z = res[0][2], res[0][3], res[0][4]
            o = img.copy()
            u = uv[m].astype(int); zz = z[m]
            col = np.stack([255 * (1 - np.clip(zz / 6, 0, 1)), 255 * np.clip(zz / 6, 0, 1), np.full(len(zz), 60)], 1).astype(np.uint8)
            o[u[:, 1], u[:, 0]] = (0.4 * o[u[:, 1], u[:, 0]] + 0.6 * col).astype(np.uint8)
            Image.fromarray(np.concatenate([img, o], 1)).resize((1280, 360)).save(os.path.join(a.out, f'p2_{a.id}_{f["name"][:-4]}.png'))
    r = np.array([[x[2], x[3]] for x in rows])
    print(f'CLOUD {a.id}: median corr {np.nanmedian(r[:, 0]):+.3f} vs control {np.nanmedian(r[:, 1]):+.3f}, '
          f'median in-frame {np.median([x[1] for x in rows]):.3f}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['time-cache', 'time-check', 'cloud'])
    ap.add_argument('--id', required=True)
    ap.add_argument('--cache', default='sample/camview')
    ap.add_argument('--data'); ap.add_argument('--video'); ap.add_argument('--tag', default='app')
    ap.add_argument('--cloud'); ap.add_argument('--out')
    a = ap.parse_args()
    {'time-cache': time_cache, 'time-check': time_check, 'cloud': cloud}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
