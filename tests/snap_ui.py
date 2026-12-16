"""Chrome check of snapping while editing walls in 2D (web/editing.js snapEdit) on a demo project with a camera track.

Usage: snap_ui.py <url of a server with one installed demo> [shot.png]
 corner drag 3 px from the x of another corner: the guide is in the scene during the drag, gone after; x equals exactly;
 the edit reaches the render beside the video; Undo restores; "+ Стена" at ~88° -> exactly vertical (equal x);
 with Alt held and with the switch «Привязка» off -> not snapped.
"""
import math
import os
import sys

from playwright.sync_api import sync_playwright
from projects_ui import ARGS, GRAB, LOADED, SCREEN, STATE
from camview_ui import READY

GUIDES = "()=>(window.roomPlan.scene.snapGuides?.children||[]).filter(c=>c.userData.snapGuide).length"
CAM_WALL = """([id,a,b])=>{const c=window.roomPlan.camview;if(!c||c.stale)return null;const dx=b[0]-a[0],dz=b[1]-a[1],l=Math.hypot(dx,dz);let best=1e9;
 c.rs.architecture.traverse(m=>{if(m.userData.wallId!==id||!(m.geometry?.parameters?.height>.1))return;const px=m.position.x-a[0],pz=m.position.z-a[1];best=Math.min(best,Math.abs(px*dz-pz*dx)/l)});return best}"""


def fail(msg):
    print('UI FAIL:', msg); sys.exit(1)


def ok(msg):
    print('ok', msg)


def wall(st, wid): return next(w for w in st['walls'] if w['id'] == wid)


def visible(page, q):
    x, y = page.evaluate(SCREEN, q)
    return page.evaluate("([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement", [x, y]), x, y


def draw(page, a, b, alt=False):
    """'+ Стена' from a to b (plan points), mouse in 12 steps; -> the new wall."""
    known = {w['id'] for w in page.evaluate(STATE)['walls']}
    page.click('#add-wall')
    (_, ax, ay), (_, bx, by) = visible(page, a), visible(page, b)
    if alt: page.keyboard.down('Alt')
    page.mouse.move(ax, ay); page.mouse.down(); page.mouse.move(bx, by, steps=12); page.mouse.up()
    if alt: page.keyboard.up('Alt')
    page.wait_for_timeout(300)
    if page.evaluate("()=>window.roomPlan.scene.tool") == 'wall': page.click('#add-wall')
    new = [w for w in page.evaluate(STATE)['walls'] if w['id'] not in known]
    if len(new) != 1: fail(f'«+ Стена»: новых стен {len(new)}')
    return new[0]


def main():
    url = sys.argv[1]; shot = sys.argv[2] if len(sys.argv) > 2 else None
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector('#projects-screen:not([hidden]) [data-open]', timeout=60000)
            page.click('#projects-screen [data-open] >> nth=0'); page.wait_for_function(LOADED, timeout=120000)
            # the inspector is closed by default (Bulat 17.11): open it before using its fields; a mutation may pair an old app.js with
            # the new page (the button is there, nothing handles it) -> open it the way the button does (the button: tests/layout_ui.py)
            if page.locator('#inspector-toggle').count() and not page.locator('.inspector').is_visible():
                page.click('#inspector-toggle'); page.wait_for_timeout(400)
                if not page.locator('.inspector').is_visible():
                    page.evaluate("()=>document.querySelector('.workspace').classList.remove('inspector-closed')"); print('note: the «Параметры» button did not open the inspector; opened as the button does'); page.wait_for_timeout(400)
            page.wait_for_function(READY, timeout=300000, polling=500)
            if not page.is_checked('#snap'): fail('«Привязка» по умолчанию выключена')
            page.click('#view-2d'); page.wait_for_timeout(800)
            mpp = page.evaluate('()=>window.roomPlan.scene.metresPerPx()')
            st = page.evaluate(STATE); corners = [(w['id'], k, w[k]) for w in st['walls'] for k in 'ab']
            # 1. corner drag: a target 3 px off the x of a foreign corner R, away from other references and from 0/45/90°
            plan = None
            for V in sorted(st['walls'], key=lambda w: -math.dist(w['a'], w['b'])):
                if not page.evaluate(GRAB, [V['id'], .3]): continue
                A, F = V['a'], V['b']
                own = [c for c in corners if math.dist(c[2], A) < 1e-3 or math.dist(c[2], F) < 1e-3]
                refs = [c[2] for c in corners if c not in own]
                for R in refs:
                    x = R[0] + 3 * mpp
                    if any(abs(r[0] - x) < 12 * mpp and r is not R and abs(r[0] - R[0]) > 1e-6 for r in refs): continue
                    if abs(x - A[0]) > 1.2 or abs(x - A[0]) < .1: continue
                    for dz in (.35, -.35, .6, -.6, .2, -.2):
                        z = A[1] + dz; q = [x, z]
                        ang = math.degrees(math.atan2(z - F[1], x - F[0])) % 45
                        if not 12 < ang < 33: continue
                        if any(abs(r[1] - z) < 15 * mpp for r in refs) or min(math.dist(r, q) for r in refs + [F]) < .4: continue
                        if not visible(page, q)[0] or not visible(page, A)[0]: continue
                        plan = (V, R, q); break
                    if plan: break
                if plan: break
            if not plan: fail('нет угла и опоры для проверки переноса')
            V, R, q = plan
            g = page.evaluate(GRAB, [V['id'], .3]); page.mouse.click(g['x'], g['y']); page.wait_for_timeout(200)
            src = page.evaluate(SCREEN, V['a']); dst = page.evaluate(SCREEN, q)
            page.mouse.move(src[0], src[1]); page.mouse.down(); page.mouse.move(dst[0], dst[1], steps=12); page.wait_for_timeout(200)
            during = page.evaluate(GUIDES)
            if shot: page.locator('#scene').screenshot(path=shot)
            page.mouse.up(); page.wait_for_timeout(300)
            after = page.evaluate(GUIDES)
            v1 = wall(page.evaluate(STATE), V['id'])
            if during < 1: fail(f'во время переноса направляющих нет (опора {R}, цель {q})')
            if after: fail(f'после отпускания осталось направляющих {after}')
            if abs(v1['a'][0] - R[0]) >= 1e-9: fail(f'угол {V["id"]}.a x={v1["a"][0]!r}, опора x={R[0]!r} (цель {q}, {mpp:.4f} м/px)')
            if math.dist(v1['b'], V['b']) > 1e-9: fail('второй конец сдвинулся')
            ok(f'перенос угла {V["id"]}.a в 3 px от x опоры {R}: x={v1["a"][0]} ровно; направляющих во время {during}, после {after}' + (f'; снимок {shot}' if shot else ''))
            try: page.wait_for_function(f"([f,a])=>{{const d=(eval(f))(a);return d!==null&&d<1e-3}}", arg=[CAM_WALL, [V['id'], v1['a'], v1['b']]], timeout=60000, polling=300)
            except Exception: fail(f'правка {V["id"]} не видна в рендере у видео: {page.evaluate(CAM_WALL, [V["id"], v1["a"], v1["b"]])}')
            ok(f'правка видна в рендере у видео: стена {V["id"]} рендера на новой линии')
            page.click('#undo'); page.wait_for_timeout(300)
            v0 = wall(page.evaluate(STATE), V['id'])
            if v0['a'] != V['a'] or v0['b'] != V['b']: fail(f'Undo: {v0} != {V}')
            ok('Undo вернул угол как было')
            # 2. "+ Стена" at ~88°: exactly vertical; Alt and the switch off: not snapped
            xs = [c[2][0] for c in corners]; zs = [c[2][1] for c in corners]
            base = None
            for ax in (max(xs) + 1.0, min(xs) - 1.0, max(xs) + .6):
                for az in (sum(zs) / len(zs), min(zs) + 1, max(zs) - 3):
                    a, b = [ax, az], [ax + 2 * math.cos(math.radians(88)), az + 2 * math.sin(math.radians(88))]
                    if visible(page, a)[0] and visible(page, b)[0] and min(math.dist(c[2], a) for c in corners) > .5: base = (a, b); break
                if base: break
            if not base: fail('нет свободного места под «+ Стена»')
            a, b = base
            w = draw(page, a, b)
            if w['b'][0] != w['a'][0]: fail(f'«+ Стена» под 88°: не вертикальна {w}')
            ok(f'«+ Стена» под 88° -> ровно вертикальна: {w["a"]} -> {w["b"]}')
            page.click('#undo'); page.wait_for_timeout(300)
            w = draw(page, a, b, alt=True)
            if w['b'][0] == w['a'][0]: fail(f'с Alt привязка сработала: {w}')
            ok(f'с Alt без привязки: {w["a"]} -> {w["b"]}')
            page.click('#undo'); page.wait_for_timeout(300)
            page.click('#snap'); page.wait_for_timeout(200)
            if page.is_checked('#snap'): fail('переключатель не выключился')
            w = draw(page, a, b)
            if w['b'][0] == w['a'][0]: fail(f'«Привязка» выкл., а привязка сработала: {w}')
            ok(f'«Привязка» выкл. -> без привязки: {w["a"]} -> {w["b"]}; в настройках проекта snap={page.evaluate("()=>window.roomPlan.project.settings?.snap")}')
            page.click('#undo'); page.click('#snap')
            if errors: fail(f'ошибки страницы: {errors[:3]}')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
