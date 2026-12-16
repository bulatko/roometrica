#!/usr/bin/env python3
"""Layout of the editor (Bulat 17.11): the library open and the inspector closed by default, the video a column of the layout
(never over the scene), «Дверь» and «Окно» in the library, the replay landing in the video column. In Chrome, plus shots.

  layout_ui.py URL SLUG [SHOTS_DIR]

Л1 on opening: library shown, inspector hidden, video column shown; the scene canvas meets none of the panels (also with the inspector open)
Л2 «Параметры» opens / closes the inspector, the scene narrows by exactly its width; a click on an object with the inspector closed marks
   the button and does not open it; «Библиотека» closes / opens the library by the same rule
Л3 «Свернуть» removes the video column (the scene widens by its width), «Видео» brings it back; the video and the model seen by its
   camera are as wide, one under the other, at the same moment after a seek; a project without a video has neither
Л4 «Дверь» / «Окно» are in the library (not above the scene): the tool, a click on a wall of the plan adds an opening, Undo removes it
Л5 the replay: in act 1 no video column but its place kept (the canvas as wide as after the replay); the video lands on its place in
   the column (<= 2 px) and is not clipped on the way (the centre of its rectangle is the video); the layout after it as before it
Л6 a reload brings the defaults back
Л7 no description under the video: #video-panel-info empty and 0 px high, the header, the video and the model in place; no «Длительность:», «Источник:»
Shots: default_3d, inspector_open, video_collapsed, library_doors, plan_2d, replay_act1, replay_landing (.png)
"""
import os, sys, time
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
RSTATE = "()=>window.roomPlan.replay?window.roomPlan.replay.state():null"
LAYOUT = """()=>{const vis=e=>{if(!e||!e.isConnected)return false;const r=e.getBoundingClientRect();if(!r.width||!r.height)return false;
    return e.checkVisibility?e.checkVisibility({opacityProperty:true,visibilityProperty:true}):getComputedStyle(e).visibility!=='hidden'};
  const R=e=>{const r=e.getBoundingClientRect();return {x:r.left,y:r.top,w:r.width,h:r.height}},q=s=>document.querySelector(s);
  const c=R(q('#scene canvas')),meets=s=>{const e=q(s);if(!vis(e))return false;const r=R(e);return r.x<c.x+c.w-.5&&r.x+r.w>c.x+.5&&r.y<c.y+c.h-.5&&r.y+r.h>c.y+.5};
  return {library:vis(q('.library')),inspector:vis(q('.inspector')),video:vis(q('#video-panel')),canvas:c,
    widths:{library:vis(q('.library'))?R(q('.library')).w:0,video:vis(q('#video-panel'))?R(q('#video-panel')).w:0,inspector:vis(q('.inspector'))?R(q('.inspector')).w:0},
    meets:['.library','#video-panel','.inspector'].filter(meets),
    pressed:[...document.querySelectorAll('[aria-pressed]')].filter(e=>e.id).map(e=>e.id+'='+e.getAttribute('aria-pressed')).sort(),
    mark:vis(q('#inspector-toggle .toggle-mark')),videoToggle:vis(q('#video-toggle'))}}"""
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
FLIGHT = """()=>{const v=document.querySelector('.replay-video');if(!v)return null;const r=v.getBoundingClientRect(),s=window.roomPlan.replay?.state();
  return {t:s?.t,act:s?.act,rect:[r.left,r.top,r.width,r.height],centre:document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===v}}"""
SEEK = """async t=>{const v=document.querySelector('#video-panel video'),c=window.roomPlan.camview;
  const done=new Promise(r=>{v.addEventListener('seeked',r,{once:true});setTimeout(r,10000)});v.currentTime=t;await done;await new Promise(r=>setTimeout(r,400));
  return {video:v.currentTime,camview:c.t,ready:v.readyState}}"""
OPENINGS = "()=>(window.roomPlan.project.openings||[]).length"


def fail(msg):
    print('LAYOUT UI FAIL: ' + msg); sys.exit(1)


def ok(msg):
    print('ok ' + msg)


def main():
    url, slug = sys.argv[1], sys.argv[2]; shots = sys.argv[3] if len(sys.argv) > 3 else None
    if shots: os.makedirs(shots, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900}); errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            failed = []; page.on('response', lambda r: failed.append(f'{r.status} {r.url}') if r.status >= 400 else None)

            def shot(name, **kw):
                if shots: page.screenshot(path=os.path.join(shots, name), **kw)

            def L(): return page.evaluate(LAYOUT)

            def settle():
                page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
                page.mouse.move(5, 5); page.wait_for_timeout(800)

            def near(a, b, tol=2): return abs(a - b) <= tol

            # ---- Л5 (first part): the replay of «Открыть» — act 1, the flight, the landing
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.click(f'[data-open="demo-{slug}"]')
            page.wait_for_function(f"()=>!!window.roomPlan.replay||({LOADED})()", timeout=120000)
            if page.evaluate('()=>!window.roomPlan.replay'): fail('Л5: проект открылся без повтора')
            a1 = L()
            if a1['video']: fail('Л5 акт 1: колонка видео видна')
            flights = []; landing = None; t_end = time.time() + 30
            while time.time() < t_end:
                f = page.evaluate(FLIGHT); s = page.evaluate(RSTATE)
                if s is None: break
                if f and s['act'] == 1 and s['t'] > 1.75: flights.append(f)
                if s.get('landing'): landing = s['landing']; break  # the landing ends the run of act 1 (then its hold)
                page.wait_for_timeout(60)
            if not flights: fail('Л5: не застал ни одного замера полёта ролика')
            if not all(f['centre'] for f in flights): fail(f'Л5: ролик в полёте закрыт или обрезан: {[f for f in flights if not f["centre"]][:2]}')
            if not landing: fail('Л5: нет данных о приземлении')
            d = max(abs(a - b) for a, b in zip(landing['flown'], landing['home']))
            if d > 2: fail(f'Л5: ролик приземлился в {landing["flown"]}, место видео в колонке {landing["home"]} (расхождение {d:.1f} px)')
            settle(); end = L()
            if not near(a1['canvas']['w'], end['canvas']['w'], 1): fail(f'Л5: ширина холста в акте 1 {a1["canvas"]["w"]} px, после повтора {end["canvas"]["w"]} px')
            ok(f'Л5 повтор «Открыть»: в акте 1 колонки видео нет, холст {a1["canvas"]["w"]:.0f} px — как после повтора; {len(flights)} замеров полёта, '
               f'центр ролика всегда его; приземление {landing["flown"]} против места в колонке {landing["home"]} (≤ {d:.1f} px)')

            # ---- Л1 defaults
            st = end
            if not st['library'] or st['inspector'] or not st['video']: fail(f'Л1: при открытии библиотека {st["library"]}, инспектор {st["inspector"]}, видео {st["video"]}')
            if st['meets']: fail(f'Л1: холст сцены пересекается с {st["meets"]}')
            shot('default_3d.png')
            w = st['widths']; cw0 = st['canvas']['w']
            ok(f'Л1 при открытии: библиотека {w["library"]:.0f} px | сцена {cw0:.0f} px | видео {w["video"]:.0f} px, инспектор закрыт; холст ни с чем не пересекается')

            # ---- Л7 no description under the video (Bulat 17.11)
            d7 = page.evaluate("""()=>{const i=document.querySelector('#video-panel-info'),r=e=>e?e.getBoundingClientRect().height:0,t=document.body.innerText;
              return {html:i?i.innerHTML.trim():null,h:r(i),header:r(document.querySelector('#video-panel>header')),video:r(document.querySelector('#video-panel video')),
                model:r(document.querySelector('#camview')),dur:t.includes('Длительность:'),src:t.includes('Источник:')}}""")
            if d7['html'] != '' or d7['h'] != 0 or d7['dur'] or d7['src'] or min(d7['header'], d7['video'], d7['model']) <= 0: fail(f'Л7: описание видео осталось или колонка неполная: {d7}')
            ok(f'Л7 под видео нет описания: #video-panel-info пуст, высота 0; шапка {d7["header"]:.0f} px, видео {d7["video"]:.0f} px, модель {d7["model"]:.0f} px; «Длительность:» и «Источник:» на странице нет')

            # ---- Л2 the inspector and the library
            page.click('#inspector-toggle'); page.wait_for_timeout(700); si = L()
            if not si['inspector'] or si['meets'] or not near(cw0 - si['canvas']['w'], si['widths']['inspector']):
                fail(f'Л2: «Параметры» — инспектор {si["inspector"]}, холст {cw0} -> {si["canvas"]["w"]}, инспектор {si["widths"]["inspector"]}, пересечения {si["meets"]}')
            shot('inspector_open.png'); wi = si['widths']['inspector']
            page.click('#inspector-toggle'); page.wait_for_timeout(700); sc = L()
            if sc['inspector'] or not near(sc['canvas']['w'], cw0): fail(f'Л2: «Параметры» не закрыл инспектор: {sc["inspector"]}, холст {sc["canvas"]["w"]}')
            ok(f'Л1 с открытым инспектором: холст {si["canvas"]["w"]:.0f} px ни с чем не пересекается')
            objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)'); picked = None
            for o in sorted(objs, key=lambda o: -o['size'][0] * o['size'][2])[:10]:
                pt = page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .9, o['position'][2]]); pt = [round(pt[0]), round(pt[1])]
                if not page.evaluate(FREE, pt): continue
                page.mouse.click(*pt); page.wait_for_timeout(400)
                sel = page.evaluate('()=>window.roomPlan.scene.selected')
                if sel and sel.get('type') == 'object': picked = o['name']; break
            if not picked: fail('Л2: кликом не выделился ни один предмет')
            sm = L()
            if sm['inspector'] or not sm['mark']: fail(f'Л2: выделение при закрытом инспекторе — инспектор {sm["inspector"]}, отметка {sm["mark"]}')
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            page.click('#library-toggle'); page.wait_for_timeout(700); sl = L()
            if sl['library'] or not near(sl['canvas']['w'] - cw0, w['library']): fail(f'Л2: «Библиотека» закрыла не так: {sl["library"]}, холст {cw0} -> {sl["canvas"]["w"]}, библиотека {w["library"]}')
            page.click('#library-toggle'); page.wait_for_timeout(700); so = L()
            if not so['library'] or not near(so['canvas']['w'], cw0): fail(f'Л2: «Библиотека» не вернула библиотеку: {so["library"]}, холст {so["canvas"]["w"]}')
            ok(f'Л2 «Параметры»: инспектор {wi:.0f} px, холст {cw0:.0f} -> {si["canvas"]["w"]:.0f} -> {sc["canvas"]["w"]:.0f} px; клик по «{picked}» — отметка на кнопке, '
               f'инспектор закрыт; «Библиотека»: холст {cw0:.0f} -> {sl["canvas"]["w"]:.0f} -> {so["canvas"]["w"]:.0f} px')

            # ---- Л3 the video column
            v = page.locator('#video-panel video').bounding_box(); c = page.locator('#camview').bounding_box()
            if not v or not c or not near(v['width'], c['width']) or not near(v['x'], c['x']) or c['y'] < v['y'] + v['height'] - 2:
                fail(f'Л3: видео {v} и «модель с камеры» {c} не одной ширины одно под другим')
            frames = page.evaluate('()=>window.roomPlan.project.cameraTrack.frames.map(f=>f.t)'); t = frames[len(frames) // 2] + .013
            sk = page.evaluate(SEEK, t)
            if abs(sk['video'] - t) > .05 or sk['camview'] is None or abs(sk['camview'] - sk['video']) > .01: fail(f'Л3: после перемотки на {t:.3f} с видео и модель в разные моменты: {sk}')
            page.click('#video-panel-toggle'); page.wait_for_timeout(700); sv = L()
            if sv['video'] or not sv['videoToggle'] or not near(sv['canvas']['w'] - cw0, w['video']): fail(f'Л3: «Свернуть» — колонка {sv["video"]}, холст {cw0} -> {sv["canvas"]["w"]}, колонка {w["video"]}')
            shot('video_collapsed.png')
            page.click('#video-toggle'); page.wait_for_timeout(700); sb = L()
            if not sb['video'] or not near(sb['canvas']['w'], cw0): fail(f'Л3: «Видео» не вернуло колонку: {sb["video"]}, холст {sb["canvas"]["w"]}')
            ok(f'Л3 видео {v["width"]:.0f}×{v["height"]:.0f} над моделью {c["width"]:.0f}×{c["height"]:.0f}; после перемотки на {t:.2f} с видео {sk["video"]:.3f}, модель {sk["camview"]:.3f}; '
               f'«Свернуть»: холст {cw0:.0f} -> {sv["canvas"]["w"]:.0f} px, «Видео» вернуло {sb["canvas"]["w"]:.0f} px')

            # ---- Л4 «Дверь» and «Окно» in the library
            where = page.evaluate("()=>['#add-door','#add-window'].map(s=>{const e=document.querySelector(s);return {lib:!!e?.closest('.library'),top:!!e?.closest('.scene-top')}})")
            if not all(x['lib'] and not x['top'] for x in where) or not page.locator('#add-door').is_visible() or not page.locator('#add-window').is_visible():
                fail(f'Л4: «Дверь»/«Окно» не в библиотеке или не видны: {where}')
            heading = page.evaluate("()=>document.querySelector('.openings-block .library-heading')?.textContent.trim()")
            for btn, kind, word in (('#add-door', 'door', 'дверь'), ('#add-window', 'window', 'окно')):
                page.click(btn); page.wait_for_timeout(900)
                if page.evaluate('()=>window.roomPlan.scene.tool') != kind or page.evaluate('()=>window.roomPlan.scene.mode') != '2d': fail(f'Л4: {btn} не включил инструмент {kind} на плане')
                spot = page.evaluate("""()=>{const p=window.roomPlan.project,busy=new Set((p.openings||[]).map(o=>o.wallId));
                  const w=p.walls.filter(w=>!busy.has(w.id)).map(w=>({w,l:Math.hypot(w.b[0]-w.a[0],w.b[1]-w.a[1])})).filter(x=>x.l>=2).sort((a,b)=>b.l-a.l)[0]?.w;
                  return w?[(w.a[0]+w.b[0])/2,.12,(w.a[1]+w.b[1])/2]:null}""")
                if not spot: fail('Л4: нет свободной стены длиной ≥ 2 м')
                pt = page.evaluate(PROJ, spot); pt = [round(pt[0]), round(pt[1])]
                if not page.evaluate(FREE, pt): fail(f'Л4: середина стены {pt} закрыта не холстом')
                n0 = page.evaluate(OPENINGS); page.mouse.click(*pt); page.wait_for_timeout(600); n1 = page.evaluate(OPENINGS)
                if n1 != n0 + 1: fail(f'Л4: клик по стене с инструментом {kind}: проёмов {n0} -> {n1}')
                if kind == 'door': shot('library_doors.png'); shot('plan_2d.png')
                page.keyboard.press('Escape'); page.click('#undo'); page.wait_for_timeout(600); n2 = page.evaluate(OPENINGS)
                if n2 != n0: fail(f'Л4: Undo после «{word}»: проёмов {n1} -> {n2}, было {n0}')
                ok(f'Л4 «{word.capitalize()}» из библиотеки (блок «{heading}»): инструмент на плане, клик по стене — проёмов {n0} -> {n1}, Undo -> {n2}')
            page.keyboard.press('Escape'); page.click('#view-3d'); page.wait_for_timeout(1200)
            ok('Л4 «Дверь» и «Окно» лежат в .library и видны, в .scene-top их нет')

            # ---- Л5 (second part): «↻ Повтор» — the shots, the layout after it as before it
            if page.evaluate('()=>window.roomPlan.scene.selected'): page.keyboard.press('Escape')
            settle(); before = L()
            page.click('#replay-button'); page.wait_for_function('()=>!!window.roomPlan.replay', timeout=10000)
            shot('replay_act1.png')
            t_end = time.time() + 15
            while time.time() < t_end:
                s = page.evaluate(RSTATE)
                if not s or s['act'] > 1: break
                if s['t'] > 3.0: shot('replay_landing.png'); break  # the flight is in the hold after act 1 (2.5–3.7 s)
                page.wait_for_timeout(50)
            settle(); after = L()
            keys = ('library', 'inspector', 'video', 'pressed', 'widths')
            if any(before[k] != after[k] for k in keys) or not near(before['canvas']['w'], after['canvas']['w'], 1):
                fail(f'Л5: раскладка после повтора не та: {[(k, before[k], after[k]) for k in keys if before[k] != after[k]]}')
            ok(f'Л5 «↻ Повтор»: раскладка после повтора та же (панели, нажатые кнопки, ширины, холст {after["canvas"]["w"]:.0f} px)')

            # ---- Л6 a reload brings the defaults back
            page.click('#library-toggle'); page.click('#inspector-toggle'); page.click('#video-panel-toggle'); page.wait_for_timeout(500)
            ch = L()
            if ch['library'] or not ch['inspector'] or ch['video']: fail(f'Л6: раскладку не удалось поменять перед перезагрузкой: {ch}')
            page.reload(wait_until='domcontentloaded'); settle(); rl = L()
            if not rl['library'] or rl['inspector'] or not rl['video'] or rl['meets'] or not near(rl['canvas']['w'], cw0, 1):
                fail(f'Л6: после перезагрузки не умолчания: библиотека {rl["library"]}, инспектор {rl["inspector"]}, видео {rl["video"]}, холст {rl["canvas"]["w"]}')
            ok(f'Л6 перезагрузка: библиотека открыта, инспектор закрыт, видео показано, холст {rl["canvas"]["w"]:.0f} px')

            # ---- Л3 (end): a project without a video
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector('#new-project', timeout=60000)
            page.click('#new-project'); page.wait_for_function(LOADED, timeout=60000); page.wait_for_timeout(500); nv = L()
            if nv['video'] or nv['videoToggle']: fail(f'Л3: у проекта без видео колонка {nv["video"]} или «Видео» {nv["videoToggle"]}')
            ok(f'Л3 новый проект без видео: ни колонки, ни кнопки «Видео»; холст {nv["canvas"]["w"]:.0f} px')

            if errors: fail(f'ошибки страницы: {errors[:3]}')
            if failed: fail(f'не загрузилось: {failed[:5]}')
            ok('ошибок страницы и ответов ≥ 400 нет')
            print('LAYOUT UI OK')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
