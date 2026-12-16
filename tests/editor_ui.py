#!/usr/bin/env python3
"""The owner's editor remarks of 17.11 13:05–13:40 in Chrome (Э1–Э6), on the demo SLUG.

  editor_ui.py URL SLUG [SHOTS_DIR]

Э1 one wheel event on the canvas (and one with ctrlKey, the Mac's pinch), nothing else: the camera changed AND a frame was drawn; 3D and plan
Э2 a press and release on an object without a move: its position unchanged to the millimetre, no history entry; a drag: the object goes by
   the pointer's displacement on its base plane (no jump), one history entry, Ctrl+Z returns it
Э3 a library tile dragged into the scene: an object added at the drop, one history entry; dropped outside the scene or Esc — nothing;
   a plain click on a tile — nothing
Э4 «Импорт», «Задачи», «Исходник», «Скачать проект ZIP» in #tab-project, not in the header; each does its thing
Э5 no #pan-view, no #custom-button; the page loads without console errors
Э7 «Дорисовать пол»: a zone outlined on the plan becomes a patch of floor and ceiling; undo / redo, save / reopen, ✕
Э6 the frame window of the replay: the depth colours from the AIRI palette only (the legend's gradient), the flash --neon-teal
EDITOR_COLLECT=1: an item's failure does not stop the test, every failure is printed (the oracle's mutation on b82aee6)
"""
import os, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
# the point of the plane y under a screen point (the base plane of a dragged object)
ONPLANE = """([x,y,h])=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),T=s.camera.position.constructor,
  v=new T((x-r.left)/r.width*2-1,-(y-r.top)/r.height*2+1,.5).unproject(s.activeCamera),o=s.activeCamera.position.clone();
  if(s.activeCamera.isOrthographicCamera){o.copy(new T((x-r.left)/r.width*2-1,-(y-r.top)/r.height*2+1,-1).unproject(s.activeCamera))}
  const d=v.sub(o).normalize(),t=(h-o.y)/d.y;return [o.x+d.x*t,o.z+d.z*t]}"""
FRAMES = """()=>{const s=window.roomPlan.scene;if(!s.__frames){s.__frames=0;const f=s.renderFrame.bind(s);s.renderFrame=()=>{s.__frames++;f()}}return s.__frames}"""
TWO = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true)))))"
UNDO = "()=>document.querySelector('#undo').disabled"
COLLECT = os.environ.get('EDITOR_COLLECT') == '1'; SOFT = []


def fail(msg):
    print('EDITOR UI FAIL: ' + msg); sys.exit(1)


def soft(msg):
    if not COLLECT: fail(msg)
    print('EDITOR UI FAIL: ' + msg); SOFT.append(msg)


def ok(msg):
    print('ok ' + msg)


def main():
    url, slug = sys.argv[1], sys.argv[2]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900}); errors = []; console = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: console.append(m.text[:200]) if m.type == 'error' else None)

            def settle():
                page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
                page.mouse.move(5, 5); page.wait_for_timeout(800)

            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.click(f'[data-open="demo-{slug}"]')

            # ---- Э6 the frame window in act 2 of the replay: the legend's gradient within the AIRI palette
            try:
                page.wait_for_function("()=>{const s=window.roomPlan.replay?.state();return s&&s.act===2&&!!document.querySelector('#camview canvas.replay-depth')}", timeout=60000, polling=50)
                page.wait_for_timeout(600)
                leg = page.evaluate("""async()=>{const c=document.querySelector('#camview canvas.replay-depth'),W=c.width,H=c.height,u=W/327,g=c.getContext('2d');
                  const bx=8*u,bw=Math.min(W-16*u,150*u),y=Math.round(H-10*u+2.5*u),px=[0,.2,.4,.6,.8,1].map(f=>Array.from(g.getImageData(Math.round(bx+f*(bw-1)),y,1,1).data.slice(0,3)));
                  const m=await import('/web/replay.js');return {px,stops:m.DEPTH?.stops||null,flash:m.DEPTH?.flash||null}}""")
            except Exception as e:
                leg = {'error': str(e)[:200]}
            airi = [(0x84, 0xe0, 0xd5), (0x2f, 0xbe, 0xad), (0x00, 0x5a, 0x60)]
            grad = [tuple(a[i] + (b[i] - a[i]) * k / 20 for i in range(3)) for a, b in zip(airi, airi[1:]) for k in range(21)]
            far = lambda p: min(sum((p[i] - q[i]) ** 2 for i in range(3)) ** .5 for q in grad)
            if 'px' not in leg or leg['stops'] != ['#84e0d5', '#2fbead', '#005a60'] or leg['flash'] != '#3debcb' or max(far(p) for p in leg['px']) > 30:
                soft(f'Э6: глубина не в палитре AIRI: {leg}')
            else: ok(f'Э6 окно «кадр + точки»: палитра глубины {leg["stops"]}, вспышка {leg["flash"]}; легенда по пикселям в градиенте AIRI (отклонение ≤ {max(far(p) for p in leg["px"]):.0f})')
            page.keyboard.press('Escape'); settle()

            # ---- Э5 the removed buttons
            gone = page.evaluate("()=>({pan:!!document.querySelector('#pan-view'),custom:!!document.querySelector('#custom-button')})")
            if gone['pan'] or gone['custom']: soft(f'Э5: в странице остались {gone}')

            # ---- Э1 one wheel event, nothing else (3D, then the plan)
            def wheel(ctrl):
                page.evaluate(FRAMES); page.evaluate(TWO)
                before = page.evaluate("()=>{const s=window.roomPlan.scene;return {f:s.__frames,p:s.camera.position.toArray(),z:s.ortho.zoom}}")
                page.evaluate("ctrl=>{const c=window.roomPlan.scene.renderer.domElement,r=c.getBoundingClientRect();c.dispatchEvent(new WheelEvent('wheel',{deltaY:-120,ctrlKey:ctrl,clientX:r.left+r.width/2,clientY:r.top+r.height/2,bubbles:true,cancelable:true}))}", ctrl)
                page.evaluate(TWO)
                after = page.evaluate("()=>{const s=window.roomPlan.scene;return {f:s.__frames,p:s.camera.position.toArray(),z:s.ortho.zoom}}")
                return before['p'] != after['p'] or before['z'] != after['z'], after['f'] - before['f']
            e1 = {}
            for view in ('3d', '2d'):
                page.click(f'#view-{view}'); page.wait_for_timeout(1200); page.mouse.move(5, 5)
                for ctrl in (False, True): e1[(view, ctrl)] = wheel(ctrl)
            page.click('#view-3d'); page.wait_for_timeout(1200)
            if not all(c and n > 0 for c, n in e1.values()): soft(f'Э1: колесо без других событий — (камера изменилась, кадров): {e1}')
            else: ok('Э1 одно событие wheel по холсту (и с ctrlKey — щипок) без других событий: камера изменилась и кадр нарисован — 3D и план: ' + ', '.join(f'{v}{"+ctrl" if c else ""} {n} кадр.' for (v, c), (_, n) in e1.items()))

            # ---- Э2 a click does not move an object; a drag goes by the pointer's displacement
            settle(); objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)'); pt = o = None
            for c in sorted((c for c in objs if c.get('mount', 'floor') == 'floor' and not c.get('supportId')), key=lambda c: -c['size'][0] * c['size'][2]):
                p = page.evaluate(PROJ, [c['position'][0], c['position'][1] + c['size'][1] * .9, c['position'][2]]); p = [round(p[0]), round(p[1])]
                if page.evaluate(FREE, p): pt, o = p, c; break
            if not pt: fail('Э2: нет напольного предмета на холсте')
            pos = lambda: page.evaluate('id=>window.roomPlan.project.objects.find(o=>o.id===id).position', o['id'])
            u0 = page.evaluate(UNDO); p0 = pos()
            page.mouse.move(*pt); page.mouse.down(); page.wait_for_timeout(250); page.mouse.up(); page.wait_for_timeout(400)
            p1 = pos(); u1 = page.evaluate(UNDO)
            click_ok = p1 == p0 and u0 and u1
            a = page.evaluate(ONPLANE, [pt[0], pt[1], p0[1]]); end = [pt[0] + 60, pt[1] + 20]; b = page.evaluate(ONPLANE, [end[0], end[1], p0[1]])
            page.mouse.move(*pt); page.mouse.down()
            for k in range(1, 11): page.mouse.move(pt[0] + 6 * k, pt[1] + 2 * k)
            page.mouse.up(); page.wait_for_timeout(500)
            p2 = pos(); want = [p0[0] + b[0] - a[0], p0[2] + b[1] - a[1]]; miss = max(abs(p2[0] - want[0]), abs(p2[2] - want[1]))
            u2 = page.evaluate(UNDO); page.keyboard.press('Control+z'); page.wait_for_timeout(500); p3 = pos(); u3 = page.evaluate(UNDO)
            # a drag that the editor rolls back (an item no wall can hold): the roll-back must keep the ceiling height (d321c39)
            ch0 = page.evaluate('()=>window.roomPlan.project.ceilingHeight')
            page.evaluate("id=>{const p=window.roomPlan.project,o=p.objects.find(o=>o.id===id);o.mount='wall';o.size=[60,.5,.1];o.position[1]=1.2;window.roomPlan.scene.setProject(p,window.roomPlan.catalog)}", o['id'])
            page.wait_for_timeout(600); q = page.evaluate(PROJ, [p0[0], 1.45, p0[2]]); q = [round(q[0]), round(q[1])]
            page.evaluate("()=>{document.querySelector('#toast').textContent=''}")
            page.mouse.move(*q); page.mouse.down()
            for k in range(1, 8): page.mouse.move(q[0] + 6 * k, q[1])
            page.mouse.up(); page.wait_for_timeout(500)
            ch1 = page.evaluate('()=>window.roomPlan.project.ceilingHeight'); tst = page.evaluate("()=>document.querySelector('#toast').textContent")
            page.reload(wait_until='domcontentloaded'); settle()  # back to the project as it was (the test changed it in the page)
            if not click_ok or miss > .06 or u2 or p3 != p0 or not u3 or ch1 != ch0 or not tst:
                soft(f'Э2: клик {p0} -> {p1} (история {not u1}); перенос {p0} -> {p2}, по курсору {want} (промах {miss:.3f} м), история {not u2}, Ctrl+Z -> {p3} (история пуста {u3}); откат: потолок {ch0} -> {ch1}, тост «{tst}»')
            else: ok(f'Э2 «{o["name"]}»: нажатие без движения — положение то же до мм, истории нет; перенос — смещение курсора на плоскости основания ±{miss * 100:.1f} см, одна запись, Ctrl+Z вернул {p3}; откат недопустимого переноса («{tst[:50]}») — высота потолка та же, {ch1} м')

            # ---- Э3 a library tile dragged into the scene
            if page.locator('#library-toggle').count() and not page.locator('.library').is_visible(): page.click('#library-toggle')
            page.click('[data-tab="furniture"]') if page.locator('[data-tab="furniture"]').count() else None
            tile = '.catalog-item[data-id="cabinet-2"]'; page.locator(tile).scroll_into_view_if_needed(); tb = page.locator(tile).bounding_box()
            tc = [tb['x'] + tb['width'] / 2, tb['y'] + tb['height'] / 2]; n = lambda: page.evaluate('()=>window.roomPlan.project.objects.length')
            cen = page.evaluate("()=>{const c=window.roomPlan.scene.center||{x:3,z:3};return [c.x,c.z]}")
            drop = page.evaluate(PROJ, [cen[0] + .3, 0, cen[1] + .3]); drop = [round(drop[0]), round(drop[1])]
            n0 = n(); page.click(tile); page.wait_for_timeout(400); clicked = n() - n0
            def drag_to(target, esc=False):
                page.mouse.move(*tc); page.mouse.down(); page.mouse.move(target[0], target[1], steps=15)
                if esc: page.keyboard.press('Escape')
                page.mouse.up(); page.wait_for_timeout(500)
            n1 = n(); drag_to([800, 30]); outside = n() - n1
            n2 = n(); drag_to(drop, esc=True); escd = n() - n2
            n3 = n(); u_before = page.evaluate(UNDO); drag_to(drop); added = n() - n3
            new = page.evaluate('n=>window.roomPlan.project.objects[n]', n3) if added else None
            at = page.evaluate(ONPLANE, [drop[0], drop[1], 0]); off = ((new['position'][0] - at[0]) ** 2 + (new['position'][2] - at[1]) ** 2) ** .5 if new else 99
            u_after = page.evaluate(UNDO); page.keyboard.press('Control+z'); page.wait_for_timeout(500); back = n() - n3; u_back = page.evaluate(UNDO)
            if clicked or outside or escd or added != 1 or off > .5 or u_after or back != 0 or not u_back:
                soft(f'Э3: клик по плитке +{clicked}, вне сцены +{outside}, Esc +{escd}, в сцену +{added} (от точки отпускания {off:.2f} м), история до {not u_before} после {not u_after}, Ctrl+Z -> {back}')
            else: ok(f'Э3 плитка «cabinet-2», перетащенная в сцену: добавлена в {off * 100:.0f} см от точки отпускания, одна запись истории (Ctrl+Z убрал); вне сцены, Esc и простой клик — ничего')

            # ---- Э4 the four buttons in the «Проект» tab
            where = page.evaluate("()=>['#import-button','#jobs-button','#source-button','#zip-button'].map(s=>{const e=document.querySelector(s);return [s,!!e?.closest('#tab-project'),!!e?.closest('.top-actions'),e?.textContent.trim()]})")
            res = {}
            press = lambda sel: page.evaluate('s=>document.querySelector(s).click()', sel)  # the button's own action (its place is checked above)
            if all(w[1] and not w[2] for w in where):
                press('[data-tab="project"]'); page.wait_for_timeout(300)
                for b, word in (('#import-button', 'Добавить исходн'), ('#jobs-button', 'Задачи')):
                    press(b); page.wait_for_timeout(400)
                    res[b] = page.evaluate("()=>!document.querySelector('#modal-overlay').hidden&&document.querySelector('#modal-content').textContent") or ''
                    res[b] = word in res[b]; press('#modal-close'); page.wait_for_timeout(300)
                try:
                    with page.expect_download(timeout=90000) as dl: press('#zip-button')
                    res['#zip-button'] = dl.value.suggested_filename
                except Exception as e: res['#zip-button'] = None
                press('#source-button'); page.wait_for_timeout(800)
                on = page.evaluate("()=>!document.querySelector('#source-banner').hidden&&document.querySelector('#source-button').classList.contains('active')")
                press('#source-button'); page.wait_for_timeout(800)
                off = page.evaluate("()=>document.querySelector('#source-banner').hidden")
                res['#source-button'] = on and off
            if not all(w[1] and not w[2] for w in where) or not all(res.get(k) for k in ('#import-button', '#jobs-button', '#zip-button', '#source-button')):
                soft(f'Э4: кнопки {where}; по клику {res}')
            else: ok(f'Э4 «Импорт», «Задачи», «Исходник», «Скачать проект ZIP» во вкладке «Проект», в шапке их нет; окно импорта, окно задач, скачан {res["#zip-button"]}, режим исходника включился и выключился')

            # ---- Э7 «Дорисовать пол»: four corners on the plan, closed on the first → a patch of floor (and ceiling), undo/redo, save/reopen, ✕
            e7 = {}; zone = None; plan = []
            try:
                rooms_n = lambda: page.evaluate('()=>(window.roomPlan.project.rooms||[]).length')
                stat0 = page.evaluate("()=>document.querySelector('#rooms-stat').textContent"); r0 = rooms_n()
                page.evaluate("()=>document.querySelector('[data-tab=\"project\"]').click()"); page.wait_for_timeout(300)
                page.evaluate("()=>document.querySelector('#floor-button').click()"); page.wait_for_timeout(1200)
                e7['tool'] = page.evaluate("()=>[window.roomPlan.scene.tool,window.roomPlan.scene.mode]")
                # a small square inside the largest room whose corners are > 0.35 m from every wall end (wall ends snap within 0.15 m always)
                cx = page.evaluate("""()=>{const P=window.roomPlan.project,ends=P.walls.flatMap(w=>[w.a,w.b]),R=P.rooms.filter(r=>!r.patch).map(r=>{const p=r.polygon;let a=0;for(let i=0;i<p.length;i++){const q=p[(i+1)%p.length];a+=p[i][0]*q[1]-q[0]*p[i][1]}return {p,a:Math.abs(a)}}).sort((x,y)=>y.a-x.a)[0].p;
                  const inside=([x,z])=>{let c=false;for(let i=0,j=R.length-1;i<R.length;j=i++){const [xi,zi]=R[i],[xj,zj]=R[j];if((zi>z)!==(zj>z)&&x<(xj-xi)*(z-zi)/(zj-zi)+xi)c=!c}return c};
                  const xs=R.map(p=>p[0]),zs=R.map(p=>p[1]);let best=null;
                  for(let x=Math.min(...xs)+.5;x<Math.max(...xs)-.5;x+=.1)for(let z=Math.min(...zs)+.5;z<Math.max(...zs)-.5;z+=.1){
                    const cs=[[-.25,-.25],[.25,-.25],[.25,.25],[-.25,.25]].map(([dx,dz])=>[x+dx,z+dz]);if(!cs.every(inside))continue;
                    const d=Math.min(...cs.flatMap(c=>ends.map(e=>Math.hypot(e[0]-c[0],e[1]-c[1]))));if(d>.35&&(!best||d>best.d))best={x,z,d}}
                  return best?[best.x,best.z]:null}""")
                sq = [page.evaluate(PROJ, [cx[0] + dx, 0, cx[1] + dz]) for dx, dz in ((-.25, -.25), (.25, -.25), (.25, .25), (-.25, .25))]
                sq = [[round(x), round(y)] for x, y in sq]
                plan = [page.evaluate(ONPLANE, [x, y, 0]) for x, y in sq]
                snap = "v=>{const e=document.querySelector('#snap');if(e.checked!==v){e.checked=v;e.dispatchEvent(new Event('change',{bubbles:true}))}}"
                page.evaluate(snap, False)  # «Привязка» off: the corners exactly where clicked (Alt alone keeps the corner snapping, as the wall tool)
                page.keyboard.down('Alt')  # no snapping: the corners exactly where clicked
                for x, y in sq: page.mouse.click(round(x), round(y)); page.wait_for_timeout(250)
                e7['corners'] = page.evaluate('()=>(window.roomPlan.scene.floorPts||[]).map(p=>p.map(v=>Math.round(v*1000)/1000))'); e7['screen'] = sq
                page.mouse.click(round(sq[0][0]), round(sq[0][1])); page.wait_for_timeout(400); e7['toast'] = page.evaluate("()=>document.querySelector('#toast').textContent")
                page.keyboard.up('Alt'); page.evaluate(snap, True); page.wait_for_timeout(500)
                zone = page.evaluate('()=>(window.roomPlan.project.rooms||[]).slice(-1)[0]'); e7['added'] = rooms_n() - r0
                e7['vertices'] = max(abs(zone['polygon'][i][k] - plan[i][k]) for i in range(4) for k in (0, 1)) if zone and len(zone['polygon']) == 4 else None
                e7['patch'] = bool(zone and zone.get('patch') and zone['id'].startswith('f'))
                e7['floor'] = page.evaluate("()=>window.roomPlan.scene.architecture.children.filter(m=>m.geometry?.type==='ShapeGeometry'&&Math.abs(m.position.y-.004)<1e-6).length")
                page.evaluate("()=>document.querySelector('#view-3d').click()"); page.wait_for_timeout(1000); page.evaluate('()=>window.roomPlan.scene.setCutaway(false)'); page.wait_for_timeout(500)
                e7['ceiling'] = page.evaluate("()=>{const s=window.roomPlan.scene,h=window.roomPlan.project.ceilingHeight;return s.architecture.children.filter(m=>m.geometry?.type==='ShapeGeometry'&&Math.abs(m.position.y-h-.004)<1e-6).length}")
                page.evaluate('()=>window.roomPlan.scene.setCutaway(true)'); page.wait_for_timeout(500)
                page.keyboard.press('Control+z'); page.wait_for_timeout(500); e7['undo'] = rooms_n() - r0
                page.keyboard.press('Control+y'); page.wait_for_timeout(500); e7['redo'] = rooms_n() - r0
                e7['stat'] = page.evaluate("()=>document.querySelector('#rooms-stat').textContent") == stat0
                page.evaluate("()=>document.querySelector('#save-button').click()")
                page.wait_for_function(f"()=>{{const p=new URLSearchParams(location.search).get('project');return !!p&&p!=='demo-{slug}'&&!/Сохраняем/.test(document.querySelector('#save-state').textContent)}}", timeout=60000)
                pid = page.evaluate("()=>new URLSearchParams(location.search).get('project')")
                page.goto(f'{url}?project={pid}', wait_until='domcontentloaded'); page.wait_for_function(f"()=>({LOADED})()||!!window.roomPlan?.replay", timeout=120000)
                if page.evaluate('()=>!!window.roomPlan.replay'): page.keyboard.press('Escape')
                settle()
                z2 = page.evaluate("id=>(window.roomPlan.project.rooms||[]).find(r=>r.id===id)", zone['id'])
                e7['reopened'] = bool(z2 and z2.get('patch')); e7['stat_reopen'] = page.evaluate("()=>document.querySelector('#rooms-stat').textContent") == stat0
                page.evaluate("()=>document.querySelector('[data-tab=\"project\"]').click()"); page.wait_for_timeout(300)
                n_before = rooms_n(); page.evaluate("id=>document.querySelector(`[data-floor-del=\"${id}\"]`).click()", zone['id']); page.wait_for_timeout(500)
                e7['deleted'] = n_before - rooms_n()
            except Exception as ex:
                e7['error'] = str(ex)[:200]
            want7 = {'added': 1, 'patch': True, 'floor': 1, 'ceiling': 1, 'undo': 0, 'redo': 1, 'stat': True, 'reopened': True, 'stat_reopen': True, 'deleted': 1}
            e7c = {k: v for k, v in e7.items() if k not in ('corners', 'screen', 'toast')}
            if e7.get('tool') != ['floor', '2d'] or any(e7.get(k) != v for k, v in want7.items()) or e7.get('vertices') is None or e7['vertices'] > .04:
                soft(f'Э7: «Дорисовать пол»: {e7}; вершины зоны {zone and zone.get("polygon")}, щелчки на плане {[[round(v, 3) for v in q] for q in plan]}')
            else: ok(f'Э7 «Дорисовать пол»: инструмент на плане, четыре угла и замыкание — зона {zone["id"]} ({zone["name"]}) с этими вершинами (±{e7["vertices"] * 100:.1f} см), пол и потолок (3D без разреза) построены; Ctrl+Z убрал, Ctrl+Y вернул; сохранена и открыта заново — на месте и дорисованная; счётчик помещений тот же; ✕ удалил')

            # ---- Э7 (guards): the floor tool never swallows another gesture's release (9b3e694)
            g7 = {}
            try:
                page.evaluate("()=>document.querySelector('[data-tab=\"project\"]').click()"); page.wait_for_timeout(300)
                objs7 = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)')
                fl = [c for c in objs7 if c.get('mount', 'floor') == 'floor' and not c.get('supportId')]; big = max(fl, key=lambda c: c['size'][0] * c['size'][2])
                # 1) tool on, then 3D, a press and release on an object: no drag left, the camera's controls on, the tool off
                page.evaluate("()=>document.querySelector('#floor-button').click()"); page.wait_for_timeout(1000)
                page.evaluate("()=>document.querySelector('#view-3d').click()"); page.wait_for_timeout(1200)
                q = page.evaluate(PROJ, [big['position'][0], big['position'][1] + big['size'][1] * .9, big['position'][2]]); q = [round(q[0]), round(q[1])]
                page.mouse.move(*q); page.mouse.down(); page.wait_for_timeout(150); page.mouse.up(); page.wait_for_timeout(400)
                g7['3d'] = page.evaluate("()=>({drag:!!window.roomPlan.scene.drag,controls:window.roomPlan.scene.controls.enabled,tool:window.roomPlan.scene.tool||null})")
                page.keyboard.press('Escape'); page.wait_for_timeout(300)
                # 2) the plan, a selected object, the tool on, a press and release on its resize handle: no resize left
                page.evaluate("()=>document.querySelector('#view-2d').click()"); page.wait_for_timeout(1200)
                page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", big['id']); page.wait_for_timeout(300)
                page.evaluate("()=>document.querySelector('#floor-button').click()"); page.wait_for_timeout(500)
                hs = page.evaluate("()=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect();return (s.resizeHandles?.children||[]).map(m=>{const v=m.getWorldPosition(m.position.clone()).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]})}")
                if hs:
                    h = [round(hs[0][0]), round(hs[0][1])]; page.mouse.move(*h); page.mouse.down(); page.wait_for_timeout(150); page.mouse.up(); page.wait_for_timeout(300)
                    page.mouse.move(h[0] + 40, h[1] + 40); page.wait_for_timeout(300)
                    g7['handle'] = page.evaluate("()=>({resize:!!window.roomPlan.scene.resizeDrag,drag:!!window.roomPlan.scene.drag})")
                else: g7['handle'] = 'нет ручек у выделенного предмета'
                page.keyboard.press('Escape'); page.wait_for_timeout(300); page.evaluate("()=>document.querySelector('#view-3d').click()"); page.wait_for_timeout(800)
            except Exception as ex:
                g7['error'] = str(ex)[:200]
            if g7.get('3d') != {'drag': False, 'controls': True, 'tool': None} or g7.get('handle') != {'resize': False, 'drag': False}:
                soft(f'Э7 защита: инструмент пола съел отпускание другого жеста: {g7}')
            else: ok('Э7 защита: с включённым «Дорисовать пол» переход в 3D выключает инструмент, нажатие на предмет в 3D не оставляет перетаскивания и управления выключенным; на плане нажатие на ручку размера выделенного предмета не оставляет изменения размера')

            # ---- Э5 the end: no page or console errors
            if gone['pan'] or gone['custom'] or errors or console: soft(f'Э5: кнопки {gone}, ошибки страницы {errors[:3]}, консоль {console[:3]}')
            else: ok('Э5 в странице нет #pan-view и #custom-button; ни одной ошибки страницы и консоли за весь сценарий')
            if SOFT: print(f'EDITOR UI FAIL: красных пунктов {len(SOFT)}'); sys.exit(1)
            print('EDITOR UI OK')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
