"""Chrome check of the video panel with the model by the video's camera (web/camview.js); runs under a python with playwright.

Usage: camview_ui.py <url of a server with one installed demo> <out.json> [--times times.json] [--shots DIR --tag ID] [--cams-only]
  out.json: {cams: [{t, view, proj}] — the camera the app's JS builds for each t of times.json (column-major, project -> clip),
  checks: [...]} ; exit 1 with 'UI FAIL: ...' on the first failed check.
"""
import json
import math
import os
import sys

from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required']
READY = """()=>{const c=window.roomPlan?.camview;return !!(c&&c.track&&!c.stale&&c.rs.pendingAssets.size===0&&c.rs.furniture?.children.length>0)}"""  # synchronous: a Promise would be truthy
WALLTOP = """()=>{const top=rs=>{const r={};rs.architecture.traverse(m=>{const id=m.userData.wallId,h=m.geometry?.parameters?.height;if(id&&h!=null)r[id]=Math.max(r[id]??0,m.position.y+h/2)});return r};
 return {main:top(window.roomPlan.scene),cam:top(window.roomPlan.camview.rs),cut:window.roomPlan.scene.cutaway,walls:Object.fromEntries(window.roomPlan.project.walls.map(w=>[w.id,w.height]))}}"""
SEEK = """async t=>{const v=document.querySelector('#video-panel video'),c=window.roomPlan.camview,n=c.renders;
 if(v.error)return {error:'video: '+v.error.code+' '+(v.error.message||'')};
 await new Promise(r=>{if(v.readyState>=1)r();else v.addEventListener('loadedmetadata',r,{once:true})});
 v.pause();v.currentTime=t;await new Promise(r=>v.addEventListener('seeked',r,{once:true}));
 for(let i=0;i<200&&(c.t!==v.currentTime||c.renders===n);i++)await new Promise(r=>requestAnimationFrame(r));
 const cam=c.rs.camera;return {t:c.t,current:v.currentTime,renders:c.renders-n,view:cam.matrixWorldInverse.toArray(),proj:cam.projectionMatrix.toArray()}}"""
CANVAS = """()=>{const src=window.roomPlan.camview.rs.renderer.domElement,c=document.createElement('canvas');c.width=src.width;c.height=src.height;
 const g=c.getContext('2d');g.drawImage(src,0,0);const d=g.getImageData(0,0,c.width,c.height).data;let s=0,s2=0,n=0;
 for(let i=0;i<d.length;i+=16){const y=.299*d[i]+.587*d[i+1]+.114*d[i+2];s+=y;s2+=y*y;n++}const m=s/n;return {w:c.width,h:c.height,mean:Math.round(m),std:Math.sqrt(Math.max(0,s2/n-m*m))}}"""

checks = []


def fail(msg):
    print('UI FAIL:', msg); sys.exit(1)


def ok(msg):
    checks.append(msg); print('ok', msg)


def quat_slerp(a, b, u):
    d = sum(x * y for x, y in zip(a, b))
    if d < 0: b = [-x for x in b]; d = -d
    if d > 0.9995:
        q = [x + (y - x) * u for x, y in zip(a, b)]
    else:
        th = math.acos(d); s = math.sin(th)
        q = [(math.sin((1 - u) * th) * x + math.sin(u * th) * y) / s for x, y in zip(a, b)]
    n = math.sqrt(sum(x * x for x in q)); return [x / n for x in q]


def expected_view(track, t):
    """Project -> three.js camera (column-major 4x4) at t, computed here from the track independently of the app."""
    f = track['frames']
    if t <= f[0]['t']: p, q = f[0]['p'], f[0]['q']
    elif t >= f[-1]['t']: p, q = f[-1]['p'], f[-1]['q']
    else:
        i = max(k for k in range(len(f)) if f[k]['t'] <= t); a, b = f[i], f[i + 1]; u = (t - a['t']) / (b['t'] - a['t'])
        p = [x + (y - x) * u for x, y in zip(a['p'], b['p'])]; q = quat_slerp(a['q'], b['q'], u)
    x, y, z, w = q
    R = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]  # camera (OpenCV) -> project
    Rc = [[R[0][0], -R[0][1], -R[0][2]], [R[1][0], -R[1][1], -R[1][2]], [R[2][0], -R[2][1], -R[2][2]]]  # three.js camera axes
    Rt = [[Rc[j][i] for j in range(3)] for i in range(3)]
    tt = [-sum(Rt[i][k] * p[k] for k in range(3)) for i in range(3)]
    rows = [Rt[0] + [tt[0]], Rt[1] + [tt[1]], Rt[2] + [tt[2]], [0, 0, 0, 1]]
    return [rows[r][c] for c in range(4) for r in range(4)]


def main():
    url, out = sys.argv[1], sys.argv[2]
    opt = sys.argv[3:]
    get = lambda k: opt[opt.index(k) + 1] if k in opt else None
    times = json.load(open(get('--times'))) if get('--times') else []
    shots, tag = get('--shots'), get('--tag') or 'project'
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            page.on('pageerror', lambda e: print('pageerror:', e))
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector('#projects-screen:not([hidden]) [data-open]', timeout=60000)
            page.click('#projects-screen [data-open] >> nth=0')
            # the opening click plays the replay (web/replay.js) first: it takes the panel's <video> into #scene-loading.replay -> wait for its end
            page.wait_for_function("window.roomPlan&&window.roomPlan.project&&!document.querySelector('#video-panel').hidden&&(document.querySelector('#scene-loading')?.hidden??true)", timeout=120000)
            page.wait_for_function(READY, timeout=300000, polling=500)
            track = page.evaluate('()=>window.roomPlan.project.cameraTrack')
            cams = [dict(t=t, **page.evaluate('t=>window.roomPlan.camview.cameraAt(t)', t)) for t in times]
            res = dict(cams=cams, checks=checks)
            if get('--peek'):  # diagnostics: shots and canvas stats at given times, no checks
                os.makedirs(shots or '.', exist_ok=True)
                for t in map(float, get('--peek').split(',')):
                    r = page.evaluate(SEEK, t); page.wait_for_timeout(300); st = page.evaluate(CANVAS)
                    cam = page.evaluate("()=>{const c=window.roomPlan.camview.rs.camera;return {pos:c.position.toArray(),dir:c.getWorldDirection(new c.position.constructor()).toArray()}}")
                    print(f'peek t={r.get("t")} canvas {st} camera {cam}')
                    page.locator('#video-panel .video-pair').screenshot(path=os.path.join(shots or '.', f'peek_{tag}_{t:.2f}.png'))
                return
            if '--cams-only' in opt:
                json.dump(res, open(out, 'w')); print(f'ok камер {len(cams)}'); return
            # (в) layout: no examples list, video and render side by side, equal size
            if page.locator('#video-panel-projects, #video-panel [data-demo-slug]').count(): fail('в окне видео остался список примеров')
            v = page.locator('#video-panel video').bounding_box(); c = page.locator('#camview').bounding_box()
            if not v or not c: fail(f'нет видео или рендера: {v} {c}')
            if abs(v['width'] - c['width']) > 2 or abs(v['height'] - c['height']) > 2: fail(f'размеры не равны: видео {v}, рендер {c}')
            # next to each other, not overlapping, in either layout: side by side (before 17.11) or one under the other (the video column)
            side = abs(v['y'] - c['y']) <= 2 and c['x'] >= v['x'] + v['width'] - 2
            under = abs(v['x'] - c['x']) <= 2 and c['y'] >= v['y'] + v['height'] - 2
            if not (side or under): fail(f'не рядом: видео {v}, рендер {c}')
            ok(f'списка примеров нет; видео {v["width"]:.0f}x{v["height"]:.0f} и рендер {c["width"]:.0f}x{c["height"]:.0f} {"бок о бок" if side else "одно под другим"}')
            # (в) camera follows the video time; equals the track
            f = track['frames']; t1 = (f[len(f) // 3]['t'] + f[len(f) // 3 + 1]['t']) / 2; t2 = (f[2 * len(f) // 3]['t'] * .3 + f[2 * len(f) // 3 + 1]['t'] * .7)
            views, stats = [], []
            for t in (t1, t2):
                r = page.evaluate(SEEK, t)
                if r.get('error'): fail(f'видео не декодируется в этом Chrome: {r["error"]}')
                if abs(r['t'] - t) > .02 or r['renders'] < 1: fail(f'рендер не пошёл за временем {t:.3f}: {r}')
                d = max(abs(a - b) for a, b in zip(r['view'], expected_view(track, r['t'])))
                if d > 1e-4: fail(f'матрица камеры при t={r["t"]:.4f} расходится с треком на {d:.2e}')
                views.append(r['view']); ok(f't={r["t"]:.4f}: камера рендера = трек (макс. разница {d:.1e}), кадров рендера {r["renders"]}')
                st = page.evaluate(CANVAS); stats.append(st)
            ch = max(abs(a - b) for a, b in zip(*views))
            if ch < 1e-3: fail(f'камера не меняется между t1 и t2: {ch}')
            ok(f'камера меняется между t1 и t2 (макс. разница {ch:.3f})')
            s = stats[0]  # at t1; at t2 the camera may face a wall of the model point-blank (a flat canvas is then right)
            if s['std'] < 3: fail(f'холст рендера при t1 однотонный: {s}')
            ok(f'холст рендера {s["w"]}x{s["h"]} при t1 не однотонный (std {s["std"]:.1f}; при t2 std {stats[1]["std"]:.1f})')
            # (в) walls full height in the render whatever «Срез стен» is
            # the inspector is closed by default (Bulat 17.11): open it before using its fields; a mutation may pair an old app.js with
            # the new page (the button is there, nothing handles it) -> open it the way the button does (the button: tests/layout_ui.py)
            if page.locator('#inspector-toggle').count() and not page.locator('.inspector').is_visible():
                page.click('#inspector-toggle'); page.wait_for_timeout(400)
                if not page.locator('.inspector').is_visible():
                    page.evaluate("()=>document.querySelector('.workspace').classList.remove('inspector-closed')"); print('note: the «Параметры» button did not open the inspector; opened as the button does'); page.wait_for_timeout(400)
            if not page.is_checked('#cutaway'): page.click('#cutaway')
            page.wait_for_function('()=>window.roomPlan.scene.cutaway===true'); page.wait_for_function(READY, timeout=300000, polling=500)
            w = page.evaluate(WALLTOP)
            low = [k for k, h in w['walls'].items() if h > 1.3 and w['cam'].get(k, 0) < h - .01]
            if low or not w['cam']: fail(f'стены рендера ниже полной высоты при «Срез стен»: {low[:5]}')
            if not any(w['main'][k] < 1.3 for k in w['main']): fail(f'«Срез стен» не включился в 3D: {list(w["main"].values())[:5]}')
            ok(f'«Срез стен» включён: в 3D стены до {max(w["main"].values()):.2f} м, в рендере все {len(w["cam"])} стен в полную высоту (до {max(w["cam"].values()):.2f} м)')
            # (в) an edit in the editor reaches the render
            wid = max(w['walls'], key=w['walls'].get)
            page.evaluate("id=>{const p=window.roomPlan.project;p.walls.find(w=>w.id===id).height+=.4;window.roomPlan.scene.rebuild()}", wid)
            try: page.wait_for_function(f"([f,id,h])=>(eval(f)()).cam[id]>h", arg=[WALLTOP, wid, w['cam'][wid] + .39], timeout=60000, polling=200)
            except Exception: pass
            w2 = page.evaluate(WALLTOP)
            if not w2['cam'][wid] > w['cam'][wid] + .39: fail(f'правка стены {wid} не дошла до рендера за 60 с: {w["cam"][wid]} -> {w2["cam"][wid]}, stale={page.evaluate("()=>window.roomPlan.camview.stale")}')
            ok(f'правка стены {wid} (+0.4 м) видна в рендере: {w["cam"][wid]:.2f} -> {w2["cam"][wid]:.2f} м')
            page.evaluate("id=>{const p=window.roomPlan.project;p.walls.find(w=>w.id===id).height-=.4;window.roomPlan.scene.rebuild()}", wid)
            page.wait_for_function(READY, timeout=300000, polling=500)
            # side-by-side shots at 3 moments
            if shots:
                os.makedirs(shots, exist_ok=True)
                for k in (.12, .5, .85):
                    t = round(f[0]['t'] + (f[-1]['t'] - f[0]['t']) * k, 2); page.evaluate(SEEK, t); page.wait_for_timeout(300)
                    path = os.path.join(shots, f'{tag}_{t:.2f}.png'); page.locator('#video-panel .video-pair').screenshot(path=path)
                    ok(f'снимок {path}')
            json.dump(res, open(out, 'w'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
