"""Chrome check of the video camera marker in the editor's scene (web/camview.js CameraMarker).

Usage: cammarker_ui.py <url of a server with one installed demo> [--no-track] [--shots DIR --tag ID]
 with a track: at t1, t2 and after seeking back to t1, in 3D and in 2D: the marker is there, its centre = track pose (<= 1 mm),
 view direction = camera axis (<= 0.5°); 2D: the dot on screen = toScreen(centre) (±2 px), 3D: frustum, 2D: dot + wedge;
 no marker in the render beside the video; a click on the marker selects as without it; the switch hides and is saved.
 --no-track: no marker, no switch.
"""
import json
import math
import os
import sys

from playwright.sync_api import sync_playwright
from projects_ui import ARGS, LOADED
from camview_ui import READY, SEEK, quat_slerp

STATE = "()=>window.roomPlan.marker?.state()||null"
DOT_SCREEN = """()=>{const s=window.roomPlan.scene,m=window.roomPlan.marker.state(),V=s.camera.position.constructor,r=s.renderer.domElement.getBoundingClientRect();
 const v=new V(...m.dot2d).project(s.activeCamera),c=m.centre;return {dot:[r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height],toScreen:s.toScreen([c[0],c[2]])}}"""
IN_CAMVIEW = "()=>{let n=0;window.roomPlan.camview.rs.scene.traverse(o=>{if(o.userData.cameraMarker||o.name==='video-camera-marker')n++});return n}"
SEL = "()=>JSON.stringify(window.roomPlan.scene.selected||null)"


def fail(msg):
    print('UI FAIL:', msg); sys.exit(1)


def ok(msg):
    print('ok', msg)


def expected(track, t):
    f = track['frames']
    if t <= f[0]['t']: p, q = f[0]['p'], f[0]['q']
    elif t >= f[-1]['t']: p, q = f[-1]['p'], f[-1]['q']
    else:
        i = max(k for k in range(len(f)) if f[k]['t'] <= t); a, b = f[i], f[i + 1]; u = (t - a['t']) / (b['t'] - a['t'])
        p = [x + (y - x) * u for x, y in zip(a['p'], b['p'])]; q = quat_slerp(a['q'], b['q'], u)
    x, y, z, w = q
    axis = [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]  # third column of R: OpenCV z (forward) in the project
    return p, axis


def angle(u, v):
    d = sum(a * b for a, b in zip(u, v)) / math.sqrt(sum(a * a for a in u) * sum(b * b for b in v))
    return math.degrees(math.acos(max(-1, min(1, d))))


def main():
    url = sys.argv[1]; opt = sys.argv[2:]
    get = lambda k: opt[opt.index(k) + 1] if k in opt else None
    shots, tag = get('--shots'), get('--tag') or 'project'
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
            if '--no-track' in opt:
                page.wait_for_timeout(1500)
                st = page.evaluate(STATE)
                if st and st['visible']: fail(f'проект без трека: маркер виден {st}')
                if page.locator('#cam-marker').is_visible(): fail('проект без трека: переключатель «Камера видео» виден')
                n = page.evaluate("()=>{let n=0;window.roomPlan.scene.scene.traverse(o=>{if(o.userData.cameraMarker&&o.visible)n++});return n}")
                if n: fail(f'проект без трека: видимых маркеров {n}')
                ok('проект без трека: маркера и переключателя нет'); return
            page.wait_for_function(READY, timeout=300000, polling=500)
            if not page.locator('#cam-marker').is_visible() or not page.is_checked('#cam-marker'): fail('переключатель «Камера видео» не виден или выключен')
            track = page.evaluate('()=>window.roomPlan.project.cameraTrack'); f = track['frames']
            t1 = (f[len(f) // 4]['t'] + f[len(f) // 4 + 1]['t']) / 2; t2 = f[3 * len(f) // 4]['t'] * .4 + f[3 * len(f) // 4 + 1]['t'] * .6
            centres = []
            for t in (t1, t2, t1):
                r = page.evaluate(SEEK, t)
                if r.get('error'): fail(r['error'])
                for mode in ('3d', '2d'):
                    page.click(f'#view-{mode}'); page.wait_for_timeout(400)
                    st = page.evaluate(STATE)
                    if not st or not st['visible']: fail(f'{mode} t={t:.3f}: маркера нет: {st}')
                    if abs(st['t'] - r['t']) > 1e-9: fail(f'маркер не на времени видео: {st["t"]} != {r["t"]}')
                    if (mode == '3d') != st['frustum'] or (mode == '2d') != st['flat']: fail(f'{mode}: показаны части flat={st["flat"]} frustum={st["frustum"]}')
                    pe, ax = expected(track, r['t'])
                    dc = math.dist(st['centre'], pe); da = angle(st['dir'], ax)
                    if dc > 1e-3: fail(f'{mode} t={r["t"]:.3f}: центр {st["centre"]} != трек {pe} ({dc * 1000:.2f} мм)')
                    if da > .5: fail(f'{mode} t={r["t"]:.3f}: направление расходится с осью камеры на {da:.3f}°')
                    msg = f'{mode} t={r["t"]:.3f}: центр = трек ({dc * 1000:.3f} мм), направление = ось камеры ({da:.4f}°)'
                    if mode == '2d':
                        sc = page.evaluate(DOT_SCREEN); dp = math.dist(sc['dot'], sc['toScreen'])
                        if dp > 2: fail(f'2D: точка на экране {sc["dot"]} != toScreen(центра) {sc["toScreen"]} ({dp:.2f} px)')
                        msg += f', точка на экране = toScreen(центра) ({dp:.2f} px)'
                    ok(msg)
                centres.append(st['centre'])
            if math.dist(centres[0], centres[1]) < .05: fail(f'маркер не сдвинулся между t1 и t2: {centres[:2]}')
            if math.dist(centres[0], centres[2]) > 1e-6: fail(f'после перемотки назад маркер не вернулся: {centres[0]} vs {centres[2]}')
            ok(f'следует за перемоткой: t1 -> t2 сдвиг {math.dist(centres[0], centres[1]):.2f} м, назад к t1 — то же место')
            if page.evaluate(IN_CAMVIEW): fail('маркер есть в сцене рендера у видео')
            ok('в сцене рендера у видео маркера нет')
            if shots:
                os.makedirs(shots, exist_ok=True)
                page.screenshot(path=os.path.join(shots, f'marker_{tag}_2d.png'))
                page.click('#view-3d'); page.wait_for_timeout(800); page.screenshot(path=os.path.join(shots, f'marker_{tag}_3d.png'))
                page.click('#view-2d'); page.wait_for_timeout(400); ok(f'снимки marker_{tag}_2d.png, marker_{tag}_3d.png')
            # a click on the marker selects as without it (a moment whose dot is on the canvas)
            spot = None
            for k in range(5, 95, 3):
                t = f[len(f) * k // 100]['t']; page.evaluate(SEEK, t); page.wait_for_timeout(100)
                x, y = page.evaluate(DOT_SCREEN)['dot']
                if page.evaluate("([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement", [x, y]): spot = (x, y, t); break
            if not spot: fail('нет момента, где точка маркера на холсте')
            x, y, t = spot
            empty = page.evaluate("()=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect();return [r.left+12,r.top+r.height-12]}")
            sels = []
            for on in (True, False):
                if page.is_checked('#cam-marker') != on: page.click('#cam-marker'); page.wait_for_timeout(200)
                page.mouse.click(*empty); page.wait_for_timeout(200); page.mouse.click(x, y); page.wait_for_timeout(300)
                sels.append(page.evaluate(SEL)); page.keyboard.press('Escape')
            if sels[0] != sels[1]: fail(f'щелчок по маркеру: выбор {sels[0]} != без маркера {sels[1]}')
            ok(f'щелчок в точку маркера ({x:.0f}, {y:.0f}) при t={t:.2f}: выбор как без маркера ({sels[0][:60]})')
            # the switch hides and is saved in the project settings
            st = page.evaluate(STATE)
            if page.is_checked('#cam-marker') or st['visible']: fail(f'переключатель выкл., а маркер виден: {st}')
            if page.evaluate("()=>window.roomPlan.project.settings?.camMarker") is not False: fail('выкл. не сохранился в settings.camMarker')
            page.click('#cam-marker'); page.wait_for_timeout(200)
            if not page.evaluate(STATE)['visible'] or page.evaluate("()=>window.roomPlan.project.settings?.camMarker") is not True: fail('вкл.: маркер не вернулся или не сохранился')
            ok('переключатель «Камера видео»: выкл. скрывает (settings.camMarker=false), вкл. возвращает (true)')
            if errors: fail(f'ошибки страницы: {errors[:3]}')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
