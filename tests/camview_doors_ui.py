"""Chrome check: doors (leaf and casing) 75 % transparent in the render beside the video (web/camview.js), the editor's doors as before.

Usage: camview_doors_ui.py <url of a server with one installed demo with a camera track and doors> [shot.png]
 (а) every door mesh of the camview scene: transparent, opacity 0.25; the same doors in the editor's 3D: opaque (transparent false,
     opacity 1); windows and walls: opacity equal in both scenes; survives a rebuild after an edit;
 (б) "+ Дверь" on a wall (as tests/doors_ui.py): the new door 0.25 in the render, 1 in the editor;
 shot: side by side at the track moment that looks at a door most squarely (before (б)).
"""
import ast
import math
import os
import sys

from playwright.sync_api import sync_playwright
from camview_ui import ARGS, READY, SEEK

HERE = os.path.dirname(os.path.abspath(__file__))
FREE_SPOT = next(ast.literal_eval(n.value) for n in ast.parse(open(os.path.join(HERE, 'doors_ui.py')).read()).body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'FREE_SPOT')
PARTS = """()=>{const kinds=Object.fromEntries((window.roomPlan.project.openings||[]).map(o=>[o.id,o.kind]));
 const look=s=>{const r=[];s.architecture.traverse(m=>{if(!m.isMesh)return;let part=null,id=null;
  if(m.userData.doorLeaf){part='leaf';id=m.userData.doorLeaf}else if(m.userData.doorCasingPart){part='casing';id=m.userData.doorCasingPart}
  else if(m.userData.wallId){part='wall';id=m.userData.wallId}
  else{let g=m.parent;while(g&&!g.userData.openingId)g=g.parent;if(g&&kinds[g.userData.openingId]==='window'){part='window';id=g.userData.openingId}}
  if(part)r.push({part,id,opacity:m.material.opacity,transparent:m.material.transparent,uuid:m.material.uuid})});return r};
 return {cam:look(window.roomPlan.camview.rs),main:look(window.roomPlan.scene),mode:window.roomPlan.scene.mode,
  doors:(window.roomPlan.project.openings||[]).filter(o=>o.kind==='door'&&Math.hypot(o.b[0]-o.a[0],o.b[1]-o.a[1])>.2).map(o=>o.id)}}"""


def fail(msg):
    print('UI FAIL:', msg); sys.exit(1)


def check(page, label, new=None):
    r = page.evaluate(PARTS)
    cam = [m for m in r['cam'] if m['part'] in ('leaf', 'casing')]
    main = [m for m in r['main'] if m['part'] in ('leaf', 'casing')]
    if not r['doors']: fail('в проекте нет дверей')
    if sorted({m['id'] for m in cam if m['part'] == 'casing'}) != sorted(r['doors']): fail(f'{label}: коробки в рендере {sorted({m["id"] for m in cam})} != двери {r["doors"]}')
    bad = [m for m in cam if not (m['transparent'] and abs(m['opacity'] - .25) <= 1e-6)]
    if bad: fail(f'{label}: в рендере двери не 0.25: {bad[:3]}')
    if r['mode'] == '3d':
        if sorted({m['id'] for m in main if m['part'] == 'casing'}) != sorted(r['doors']): fail(f'{label}: коробки в редакторе != двери')
        bad = [m for m in main if m['transparent'] or m['opacity'] != 1]
        if bad: fail(f'{label}: в редакторе двери изменились: {bad[:3]}')
        shared = {m['uuid'] for m in cam} & {m['uuid'] for m in main}
        if shared: fail(f'{label}: материалы дверей общие с редактором: {len(shared)}')
    for part in ('wall', 'window'):
        a = sorted((m['id'], m['opacity'], m['transparent']) for m in r['cam'] if m['part'] == part)
        b = sorted((m['id'], m['opacity'], m['transparent']) for m in r['main'] if m['part'] == part)
        ops = {o for _, o, _ in a} | ({o for _, o, _ in b} if r['mode'] == '3d' else set())
        if part == 'wall' and ops != {1}: fail(f'{label}: прозрачность стен изменилась: {ops}')
        if r['mode'] == '3d' and part == 'window' and sorted(set(x[1:] for x in a)) != sorted(set(x[1:] for x in b)): fail(f'{label}: окна различаются: рендер {set(x[1:] for x in a)}, редактор {set(x[1:] for x in b)}')
    if new and new not in {m['id'] for m in cam}: fail(f'{label}: новой двери {new} нет в рендере')
    n_win = len({m['id'] for m in r['cam'] if m['part'] == 'window'})
    print(f'ok {label}: в рендере {len(cam)} мешей {len(r["doors"])} дверей — все transparent, opacity 0.25; '
          + (f'в редакторе {len(main)} мешей — opacity 1, transparent false, материалов общих 0; ' if r['mode'] == '3d' else '')
          + f'стены opacity 1, окон {n_win} как в редакторе' + (f'; новая {new} среди них' if new else ''))


def door_moment(track, doors):
    """Track time whose camera sees a door centre most squarely at 1-5 m."""
    best = None
    for f in track['frames']:
        x, y, z, w = f['q']
        R = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
             [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        K = track['intrinsics']
        for d in doors:
            c = [(d['a'][0] + d['b'][0]) / 2 - f['p'][0], 1.0 - f['p'][1], (d['a'][1] + d['b'][1]) / 2 - f['p'][2]]
            cx = [sum(R[k][i] * c[k] for k in range(3)) for i in range(3)]  # project -> OpenCV camera
            if not 1 < cx[2] < 5: continue
            u = K['fx'] * cx[0] / cx[2] + K['cx']; v = K['fy'] * cx[1] / cx[2] + K['cy']
            score = abs(u - K['width'] / 2) + abs(v - K['height'] / 2)
            if best is None or score < best[0]: best = (score, f['t'], d['id'])
    return best


def main():
    url = sys.argv[1]; shot = sys.argv[2] if len(sys.argv) > 2 else None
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
            check(page, '(а) открыт проект')
            if shot:
                track = page.evaluate('()=>window.roomPlan.project.cameraTrack')
                doors = page.evaluate("()=>window.roomPlan.project.openings.filter(o=>o.kind==='door')")
                b = door_moment(track, doors)
                if not b: fail('нет момента трека, где камера смотрит на дверь')
                page.evaluate(SEEK, b[1]); page.wait_for_timeout(400)
                path = shot.replace('{t}', f'{b[1]:.2f}'); page.locator('#video-panel .video-pair').screenshot(path=path)
                print(f'ok снимок {path}: дверь {b[2]} в центре кадра (отклонение {b[0]:.0f} px)')
            # survives a rebuild after an edit
            page.evaluate("()=>{const w=window.roomPlan.project.walls[0];w.height+=.01;window.roomPlan.scene.rebuild();w.height-=.01;window.roomPlan.scene.rebuild()}")
            page.wait_for_function(READY, timeout=300000, polling=500)
            check(page, '(а) после пересборки (правка стены)')
            # (б) "+ Дверь"
            known = set(page.evaluate("()=>window.roomPlan.project.openings.map(o=>o.id)"))
            page.click('#view-2d'); page.wait_for_timeout(800)
            walls = page.evaluate("()=>window.roomPlan.project.walls.map(w=>({id:w.id,len:Math.hypot(w.b[0]-w.a[0],w.b[1]-w.a[1])}))")
            spot = None
            for w in sorted(walls, key=lambda w: -w['len']):
                if w['len'] < 2.6: break
                spot = page.evaluate(FREE_SPOT, [w['id'], 1.3])
                if spot: break
            if not spot: fail('нет стены со свободным местом под дверь')
            page.click('#add-door'); page.mouse.click(spot['x'], spot['y']); page.wait_for_timeout(400)
            new = [o for o in page.evaluate("()=>window.roomPlan.project.openings.map(o=>({id:o.id,kind:o.kind}))") if o['id'] not in known]
            if len(new) != 1 or new[0]['kind'] != 'door': fail(f'«+ Дверь»: новых проёмов {new}')
            page.keyboard.press('Escape'); page.click('#view-3d'); page.wait_for_timeout(800)
            page.wait_for_function(READY, timeout=300000, polling=500)
            check(page, '(б) после «+ Дверь»', new[0]['id'])
        finally:
            browser.close()


if __name__ == '__main__':
    main()
