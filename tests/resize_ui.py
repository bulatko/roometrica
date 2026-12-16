"""Chrome check of the resize handles of furniture (web/resize.js, RoomScene.drawResizeHandles); runs under a python with playwright.

Usage: resize_ui.py <url of a server with the installed demo> <slug> [shots dir]
On a CAD model (GLB) on the floor: 2D side handle dragged by the mouse -> that axis changes by the pointer motion (<= 1 cm),
the opposite side stays (<= 1 cm), the inspector shows the new size during the drag; Undo returns it exactly in one step;
corner with Shift -> all three axes in one ratio (<= 1 %), the opposite corner stays; 3D top handle -> height changes, the bottom
stays on the floor, the rendered GLB frame = the new size (<= 2 cm); Save -> reload -> the size is kept; «Исходник» has no handles;
a drag on the body still moves the object.
A wall-mounted TV (0.1 m deep) in 2D at the default scale: a press in the middle of its body moves it along its wall (pointer ±1 cm),
it has only the two width handles, a width handle widens it with the other side and the back on the wall kept. Exit 1 with 'UI FAIL: ...' on the first failed check; last line 'RESIZE UI OK'.
"""
import math
import os
import sys

from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
OBJ = "id=>structuredClone(window.roomPlan.project.objects.find(o=>o.id===id))"
# screen points of the resize handles of the selected object (null: no handles)
HANDLES = """()=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect();if(!s.resizeHandles)return null;
 return s.resizeHandles.children.map(m=>{const v=m.position.clone().project(s.activeCamera);return {key:m.userData.resizeHandle,p:m.position.toArray(),x:r.left+(v.x+1)/2*r.width,y:r.top+(1-v.y)/2*r.height}})}"""
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
WHO = "([x,y])=>{const e=document.elementFromPoint(x,y);return e?e.tagName+'#'+e.id+'.'+e.className:null}"
# the camera close to the object (the handles 15+ px apart, a pixel well under 1 cm)
ZOOM = """id=>{const s=window.roomPlan.scene,o=window.roomPlan.project.objects.find(o=>o.id===id),c=s.activeCamera,t=s.controls.target,off=c.position.clone().sub(t);
 t.set(o.position[0],o.position[1]+(c.isOrthographicCamera?0:o.size[1]/2),o.position[2]);const span=Math.max(o.size[0],o.size[1],o.size[2]);
 if(c.isOrthographicCamera){c.position.copy(t).add(off);c.zoom=(c.top-c.bottom)/(span*3.2+1)}else{off.setLength(span*2.2+1.4);c.position.copy(t).add(off)}
 c.updateProjectionMatrix();s.controls.update();s.dirty=true}"""
# the frame of the rendered model in its own axes (yaw removed)
FRAME = """async id=>{const THREE=await import('three'),s=window.roomPlan.scene,g=s.furniture.children.find(g=>g.userData.objectId===id);const ry=g.rotation.y;
 g.rotation.y=0;g.updateMatrixWorld(true);const b=new THREE.Box3().setFromObject(g);g.rotation.y=ry;g.updateMatrixWorld(true);const z=b.getSize(new THREE.Vector3());
 return {state:g.userData.assetState||null,size:[z.x,z.y,z.z],bottom:b.min.y}}"""
# PNG export (scene.screenshotAsync, the path of «Экспорт PNG»): with the object selected (handles) and the camera marker on,
# and again without a selection and with the marker off -> pixels compared; visibility of the handles and the marker before/after
SHOTCMP = """async ()=>{const s=window.roomPlan.scene,m=window.roomPlan.marker,vis=()=>[!!(s.resizeHandles&&s.resizeHandles.visible),!!(m&&m.group.visible)];
 const decode=async url=>{const im=new Image();im.src=url;await im.decode();const c=document.createElement('canvas');c.width=im.width;c.height=im.height;const x=c.getContext('2d');x.drawImage(im,0,0);return x.getImageData(0,0,c.width,c.height).data};
 const v0=vis(),a=await s.screenshotAsync({width:800,height:500}),v1=vis(),sel=s.selected;s.select(null);m.setEnabled(false);
 const b=await s.screenshotAsync({width:800,height:500});m.setEnabled(true);s.select(sel);
 const A=await decode(a),B=await decode(b);let diff=0;for(let i=0;i<A.length;i+=4)if(A[i]!==B[i]||A[i+1]!==B[i+1]||A[i+2]!==B[i+2]||A[i+3]!==B[i+3])diff++;
 return {v0,v1,diff,total:A.length/4,same:a===b}}"""
DIMS = "()=>[0,1,2].map(i=>Number(document.querySelector(`[data-dimension=\"${i}\"]`)?.value))"


def fail(msg):
    print('UI FAIL:', msg); sys.exit(1)


def ok(msg):
    print('ok', msg)


def world(o, lx, lz, y=None):
    c, s = math.cos(o.get('rotation') or 0), math.sin(o.get('rotation') or 0)
    return [o['position'][0] + lx * c + lz * s, o['position'][1] + o['size'][1] if y is None else y, o['position'][2] - lx * s + lz * c]


def face(o, fx, fz):
    return world(o, fx * o['size'][0] / 2, fz * o['size'][2] / 2)


def d2(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])



def add_from_library(page, item):
    """Since 17.11 a library item is added by dragging its tile into the scene (before: a click, which put it at the plan's centre):
    drag it to the plan's centre; if nothing was added (an older app.js in a mutation), click it as before."""
    tile = f'.catalog-item[data-id="{item}"]'; n = page.evaluate("()=>window.roomPlan.project.objects.length")
    page.locator(tile).scroll_into_view_if_needed(); b = page.locator(tile).bounding_box()
    c = page.evaluate("()=>{const s=window.roomPlan.scene,c=s.center||{x:3,z:3},r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(c.x,0,c.z).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}")
    page.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2); page.mouse.down(); page.mouse.move(c[0], c[1], steps=12); page.mouse.up(); page.wait_for_timeout(300)
    if page.evaluate("()=>window.roomPlan.project.objects.length") == n:
        print(f'note: dragging {item} added nothing (an older page); clicked the tile as before'); page.click(tile)

def main():
    url, slug = sys.argv[1], sys.argv[2]; shots = sys.argv[3] if len(sys.argv) > 3 else None
    if shots: os.makedirs(shots, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900}); errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.click(f'[data-open="demo-{slug}"]'); page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
            # the inspector is closed by default (Bulat 17.11): open it before using its fields; a mutation may pair an old app.js with
            # the new page (the button is there, nothing handles it) -> open it the way the button does (the button: tests/layout_ui.py)
            if page.locator('#inspector-toggle').count() and not page.locator('.inspector').is_visible():
                page.click('#inspector-toggle'); page.wait_for_timeout(400)
                if not page.locator('.inspector').is_visible():
                    page.evaluate("()=>document.querySelector('.workspace').classList.remove('inspector-closed')"); print('note: the «Параметры» button did not open the inspector; opened as the button does'); page.wait_for_timeout(400)
            # the catalogue is needed below; the library is closed by default (no such button before the branding: there it is always open)
            if page.locator('#library-toggle').count() and not page.locator('.library').is_visible(): page.click('#library-toggle')
            # the video panel (camera track) lies over the canvas: collapse it
            if page.locator('#video-panel-body').is_visible(): page.click('#video-panel-toggle'); page.wait_for_timeout(300)
            objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)')
            supports = {o.get('supportId') for o in objs}
            cad = [o for o in objs if o.get('assetId') and o.get('mount') == 'floor' and o['id'] not in supports and min(o['size'][0], o['size'][2]) >= .35]
            if not cad: fail(f'в проекте нет CAD-модели на полу: {[(o.get("catalogId"), o.get("mount")) for o in objs]}')
            o0 = max(cad, key=lambda o: o['size'][0] * o['size'][2]); oid = o0['id']
            ok(f'предмет {oid} ({o0.get("catalogId")}, GLB {o0.get("assetId")}): размер {[round(v, 3) for v in o0["size"]]}, поворот {o0.get("rotation") or 0:.3f}')

            def select():
                page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", oid); page.wait_for_timeout(200)

            def handles():
                hs = page.evaluate(HANDLES)
                if not hs: fail('у выбранного предмета нет ручек')
                return {h['key']: h for h in hs}

            def drag(a, b, shift=False, live=None):
                page.mouse.move(*a); page.mouse.down()
                if shift: page.keyboard.down('Shift')
                for k in range(1, 13): page.mouse.move(a[0] + (b[0] - a[0]) * k / 12, a[1] + (b[1] - a[1]) * k / 12)
                if live: live()
                page.mouse.up()
                if shift: page.keyboard.up('Shift')
                page.wait_for_timeout(300)

            def along(o, h, lx, lz, dist):  # a pointer motion of `dist` m along the local direction from a handle -> screen points, m per px
                p = h['p']; q = [p[0] + (lx * math.cos(o.get('rotation') or 0) + lz * math.sin(o.get('rotation') or 0)) * dist, p[1],
                                 p[2] + (-lx * math.sin(o.get('rotation') or 0) + lz * math.cos(o.get('rotation') or 0)) * dist]
                a, b = page.evaluate(PROJ, p), page.evaluate(PROJ, q)
                a, b = [round(a[0]), round(a[1])], [round(b[0]), round(b[1])]
                return (a, b) if all(page.evaluate(FREE, pt) for pt in (a, b)) else None

            def free(pts):
                for pt in pts:
                    if not page.evaluate(FREE, pt): fail(f'точка {pt} закрыта не холстом: {page.evaluate(WHO, pt)}')

            # ---- 2D at the default scale: a wall-mounted TV (0.1 m deep). A press in the middle of its body moves it along its wall
            # (the handles do not cover a thin object); it has no depth handles, only the two width handles; a width handle widens it.
            page.click('#view-2d'); page.wait_for_timeout(800); objs0 = page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)')
            ids0 = {o['id'] for o in objs}; add_from_library(page, 'cabinet-2'); page.wait_for_timeout(400)
            add_from_library(page, 'tv-2'); page.wait_for_timeout(400)
            tv = next((o['id'] for o in page.evaluate('()=>structuredClone(window.roomPlan.project.objects)') if o['id'] not in ids0 and o['size'][2] < .2), None)
            if not tv: fail('ТВ из каталога не добавлен')
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", tv); page.wait_for_timeout(200)
            page.select_option('#mount-type', 'wall'); page.wait_for_timeout(400)
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", tv); page.wait_for_timeout(200)
            t0 = page.evaluate(OBJ, tv)
            if t0.get('mount') != 'wall' or not t0.get('wallId'): fail(f'ТВ не стал навесным: {t0.get("mount")} {t0.get("wallId")}')
            W = page.evaluate("id=>structuredClone(window.roomPlan.project.walls.find(w=>w.id===id))", t0['wallId'])
            def onwall(o):  # along the wall from a, gap of the back to the wall face
                dx, dz = W['b'][0] - W['a'][0], W['b'][1] - W['a'][1]; L = math.hypot(dx, dz); ux, uz = dx / L, dz / L
                x, z = o['position'][0] - W['a'][0], o['position'][2] - W['a'][1]
                return x * ux + z * uz, abs(-x * uz + z * ux) - W['thickness'] / 2 - o['size'][2] / 2, L
            al0, gap0, L = onwall(t0); r0 = t0.get('rotation') or 0; ex = (math.cos(r0), -math.sin(r0))  # local x of the TV in world
            sgn = 1 if (ex[0] * (W['b'][0] - W['a'][0]) + ex[1] * (W['b'][1] - W['a'][1])) > 0 else -1  # local x along a->b?
            dirn = 1 if (L - al0) > al0 else -1; room = (L - al0 if dirn > 0 else al0) - t0['size'][0] / 2  # free wall towards the longer part
            if room < .2: fail(f'у стены {t0["wallId"]} мало места для переноса ТВ: {room:.2f} м')
            shift = min(.4, room - .03); lx = shift * dirn * sgn
            c = page.evaluate(PROJ, world(t0, 0, 0)); b = page.evaluate(PROJ, world(t0, lx, 0)); c = [round(c[0]), round(c[1])]; b = [round(b[0]), round(b[1])]
            free((c, b))
            who = page.evaluate("([x,y])=>{const s=window.roomPlan.scene;return s.selectionFromHit(s.pick({clientX:x,clientY:y}))}", c)
            if not who or who.get('id') != tv: fail(f'середина ТВ на экране попадает не в ТВ: {who}')
            hs = handles(); hmin = min(math.hypot(h['x'] - c[0], h['y'] - c[1]) for h in hs.values())
            per_px = shift / math.hypot(*[page.evaluate(PROJ, world(t0, lx, 0))[i] - page.evaluate(PROJ, world(t0, 0, 0))[i] for i in (0, 1)])
            drag(c, b); t1 = page.evaluate(OBJ, tv); al1, gap1, _ = onwall(t1); exp = math.hypot(b[0] - c[0], b[1] - c[1]) * per_px
            if t1['size'] != t0['size'] or abs(abs(al1 - al0) - exp) > .01 or t1.get('wallId') != t0['wallId'] or abs(gap1) > .001:
                fail(f'середина навесного ТВ (ручка в {hmin:.1f} px): размер {t0["size"]} -> {t1["size"]}, сдвиг вдоль стены {al1 - al0:+.4f} м при указателе {exp:.4f} м, зазор {gap1 * 1000:.1f} мм, стена {t0["wallId"]} -> {t1.get("wallId")}')
            ok(f'середина навесного ТВ глубиной {t0["size"][2]} м при масштабе по умолчанию ({per_px * 100:.2f} см/px, ближайшая ручка {hmin:.1f} px): перенос вдоль стены {abs(al1 - al0):.4f} м при указателе {exp:.4f} м (±{abs(abs(al1 - al0) - exp) * 1000:.1f} мм), размер тот же, задник у стены {gap1 * 1000:.1f} мм')
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", tv); page.wait_for_timeout(200); hs = handles()
            if sorted(hs) != ['-1,0', '1,0']: fail(f'у навесного ТВ в 2D ручки {sorted(hs)}, ждали только боковые -1,0 и 1,0')
            ok('у навесного ТВ в 2D ручек глубины нет: только боковые -1,0 и 1,0')
            t1 = page.evaluate(OBJ, tv); al1, _, _ = onwall(t1)
            back = (al1 if dirn > 0 else L - al1) - t1['size'][0] / 2; grow = min(.3, back - .03)  # widen towards the part left behind
            k = '1,0' if (-dirn * sgn) > 0 else '-1,0'; kx = 1 if k == '1,0' else -1
            res = along(t1, hs[k], kx, 0, grow)
            if not res: fail('боковая ручка ТВ закрыта не холстом')
            a, b = res; pa = page.evaluate(PROJ, hs[k]['p']); pb = page.evaluate(PROJ, [hs[k]['p'][0] + ex[0] * kx * grow, hs[k]['p'][1], hs[k]['p'][2] + ex[1] * kx * grow])
            per_px = grow / math.hypot(pb[0] - pa[0], pb[1] - pa[1]); exp = math.hypot(b[0] - a[0], b[1] - a[1]) * per_px
            drag(a, b); t2 = page.evaluate(OBJ, tv); al2, gap2, _ = onwall(t2); dw = t2['size'][0] - t1['size'][0]
            # the opposite side stays: along of the far edge from a, sign of the handle along the wall
            far1 = al1 + dirn * t1['size'][0] / 2; far2 = al2 + dirn * t2['size'][0] / 2  # the edge towards dirn stays
            if abs(dw - exp) > .01 or abs(far2 - far1) > .01 or abs(gap2) > .001 or t2.get('wallId') != t0['wallId'] or t2['size'][2] != t1['size'][2]:
                fail(f'боковая ручка навесного ТВ: ширина +{dw:.4f} м при указателе {exp:.4f}, противоположная сторона {(far2 - far1) * 1000:+.1f} мм, зазор {gap2 * 1000:.1f} мм, стена {t2.get("wallId")}')
            ok(f'боковая ручка навесного ТВ: ширина {t1["size"][0]:.3f} -> {t2["size"][0]:.3f} (+{dw:.4f} м при указателе {exp:.4f}), противоположная сторона {(far2 - far1) * 1000:+.1f} мм, задник у стены {gap2 * 1000:.1f} мм')
            for _ in range(6):
                if page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)') == objs0: break
                page.click('#undo'); page.wait_for_timeout(400)
            if page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)') != objs0: fail('Undo не убрал ТВ и тумбу')
            ok('Undo вернул предметы как до ТВ'); page.keyboard.press('Escape'); page.wait_for_timeout(200)

            # ---- 2D: side handle
            page.click('#view-2d'); page.wait_for_timeout(800); select(); page.evaluate(ZOOM, oid); page.wait_for_timeout(300); select()
            hs = handles()
            if sorted(hs) != sorted(['-1,-1', '0,-1', '1,-1', '1,0', '1,1', '0,1', '-1,1', '-1,0']): fail(f'в 2D ручки {sorted(hs)}, ждали 8 на следе')
            hpx = min(math.hypot(hs[a]['x'] - hs[b]['x'], hs[a]['y'] - hs[b]['y']) for a in hs for b in hs if a < b)
            ok(f'2D: 8 ручек на следе (ближайшие {hpx:.0f} px друг от друга)')
            if shots: page.screenshot(path=f'{shots}/resize_2d.png'); ok(f'снимок {shots}/resize_2d.png')
            before = page.evaluate(OBJ, oid); hist0 = page.evaluate("()=>document.querySelector('#undo').disabled")
            side = next(((k, sx, sz) for k, sx, sz in (('1,0', 1, 0), ('-1,0', -1, 0), ('0,1', 0, 1), ('0,-1', 0, -1)) if along(before, hs[k], sx, sz, .3)), None)
            if not side: fail(f'все ручки сторон закрыты: {[(k, page.evaluate(WHO, [hs[k]["x"], hs[k]["y"]])) for k in hs]}')
            key, sx, sz = side; ax = 0 if sx else 2; a, b = along(before, hs[key], sx, sz, .3)
            # expected change: the pointer motion projected on the handle's local axis, measured on the plane through the handle
            pa = page.evaluate(PROJ, hs[key]['p']); pb = page.evaluate(PROJ, [hs[key]['p'][0] + (world(before, sx, sz)[0] - before['position'][0]) * .3, hs[key]['p'][1], hs[key]['p'][2] + (world(before, sx, sz)[2] - before['position'][2]) * .3])
            per_px = .3 / math.hypot(pb[0] - pa[0], pb[1] - pa[1]); ux, uy = (pb[0] - pa[0]) * per_px / .3, (pb[1] - pa[1]) * per_px / .3
            exp = ((b[0] - a[0]) * ux + (b[1] - a[1]) * uy) * per_px
            live = {}
            drag(a, b, live=lambda: live.update(dims=page.evaluate(DIMS), o=page.evaluate(OBJ, oid)))
            after = page.evaluate(OBJ, oid)
            dw = after['size'][ax] - before['size'][ax]
            if abs(dw - exp) > .01: fail(f'ось {ax} изменилась на {dw:.4f} м, указатель сдвинут на {exp:.4f} м ({per_px * 100:.2f} см/px)')
            fixed = d2(face(before, -sx, -sz), face(after, -sx, -sz))
            if fixed > .01: fail(f'противоположная сторона сдвинулась на {fixed * 100:.2f} см')
            if any(abs(after['size'][i] - before['size'][i]) > 1e-9 for i in range(3) if i != ax): fail(f'изменились другие оси: {before["size"]} -> {after["size"]}')
            if abs(live['dims'][ax] - round(live['o']['size'][ax], 2)) > .006 or abs(live['o']['size'][ax] - before['size'][ax]) < .05:
                fail(f'инспектор во время перетаскивания: {live["dims"]}, предмет {live["o"]["size"]}')
            dims = page.evaluate(DIMS)
            if abs(dims[ax] - after['size'][ax]) > .006: fail(f'инспектор после: {dims}, размер {after["size"]}')
            ok(f'2D сторона {key}: ось {ax} {before["size"][ax]:.3f} -> {after["size"][ax]:.3f} (+{dw:.4f} м, указатель {exp:.4f} м, {per_px * 100:.2f} см/px), '
               f'противоположная сторона на месте ({fixed * 1000:.2f} мм), другие оси те же, инспектор на лету {live["dims"][ax]:.2f} и после {dims[ax]:.2f}')
            page.click('#undo'); page.wait_for_timeout(500); back = page.evaluate(OBJ, oid)
            if back['size'] != before['size'] or back['position'] != before['position'] or back.get('rotation') != before.get('rotation'): fail(f'Undo: {back} != {before}')
            if page.evaluate("()=>document.querySelector('#undo').disabled") != hist0: fail('Undo одним шагом не вернул историю')
            ok('Undo одним шагом вернул размер и положение точно')

            # ---- 2D: corner with Shift
            select(); hs = handles()
            corner = next(((k, cx, cz) for k, cx, cz in (('1,1', 1, 1), ('-1,1', -1, 1), ('1,-1', 1, -1), ('-1,-1', -1, -1)) if along(before, hs[k], cx, cz * .6, .25)), None)
            if not corner: fail('все угловые ручки закрыты')
            key, cx, cz = corner; a, b = along(before, hs[key], cx, cz * .6, .25)
            drag(a, b, shift=True); after = page.evaluate(OBJ, oid)
            k = [after['size'][i] / before['size'][i] for i in range(3)]
            if max(k) - min(k) > .01 * min(k) or k[0] < 1.05: fail(f'Shift: отношения осей {k}')
            fixed = d2(face(before, -cx, -cz), face(after, -cx, -cz))
            if fixed > .01: fail(f'Shift: противоположный угол сдвинулся на {fixed * 100:.2f} см')
            ok(f'2D угол {key} с Shift: оси ×{k[0]:.4f} ×{k[1]:.4f} ×{k[2]:.4f} (разброс {(max(k) - min(k)) / min(k) * 100:.3f} %), противоположный угол на месте ({fixed * 1000:.2f} мм)')
            page.click('#undo'); page.wait_for_timeout(500)
            if page.evaluate(OBJ, oid)['size'] != before['size']: fail('Undo после Shift')

            # ---- 2D: drag on the body still moves the object
            select(); c = page.evaluate(PROJ, world(before, 0, 0)); c = [round(c[0]), round(c[1])]; hs = handles(); free((c, [c[0] + 60, c[1] + 30]))
            if min(math.hypot(h['x'] - c[0], h['y'] - c[1]) for h in hs.values()) < 20: fail('центр предмета рядом с ручкой')
            drag(c, [c[0] + 60, c[1] + 30]); moved = page.evaluate(OBJ, oid)
            if moved['size'] != before['size']: fail(f'перенос за тело изменил размер: {before["size"]} -> {moved["size"]}')
            sh = d2(moved['position'], before['position'])
            if sh < .05: fail(f'перенос за тело не сдвинул предмет: {before["position"]} -> {moved["position"]}')
            ok(f'перенос за тело: сдвиг {sh:.3f} м, размер тот же'); page.click('#undo'); page.wait_for_timeout(500)
            if page.evaluate(OBJ, oid)['position'] != before['position']: fail('Undo переноса')

            # ---- 2D: a handle over the camera marker of the video (web/camview.js CameraMarker) still drags the handle
            mk = page.evaluate("()=>{const m=window.roomPlan.marker;if(!m||!m.group.visible)return null;const d=m.flat.getObjectByName('marker-dot-2d')||m.flat;return d.getWorldPosition(d.position.clone()).toArray()}")
            if not mk: fail('маркер камеры не виден в 2D (нет трека или времени)')
            c0, s0 = math.cos(before.get('rotation') or 0), math.sin(before.get('rotation') or 0)
            # put the object so that its side handle +x lies on the marker dot (no history: restored below)
            pos = [mk[0] - before['size'][0] / 2 * c0, before['position'][1], mk[2] + before['size'][0] / 2 * s0]
            page.evaluate("([id,p])=>{const o=window.roomPlan.project.objects.find(o=>o.id===id);o.position=p;window.roomPlan.scene.rebuild()}", [oid, pos])
            page.evaluate(ZOOM, oid); page.wait_for_timeout(300); select(); hs = handles()
            ms = page.evaluate(PROJ, mk); gap = math.hypot(hs['1,0']['x'] - ms[0], hs['1,0']['y'] - ms[1])
            if gap > 3: fail(f'ручка 1,0 не легла на маркер: {gap:.1f} px')
            at = page.evaluate(OBJ, oid); res = along(at, hs['1,0'], 1, 0, .2)
            if not res: fail('точки у маркера закрыты не холстом')
            a, b = res; drag(a, b); got = page.evaluate(OBJ, oid); dw = got['size'][0] - at['size'][0]
            if dw < .15 or abs(got['size'][2] - at['size'][2]) > 1e-9: fail(f'щелчок по ручке над маркером: размер {at["size"]} -> {got["size"]}')
            ok(f'ручка над маркером камеры ({gap:.1f} px от его точки): ширина +{dw:.3f} м, маркер щелчок не перехватил')
            page.click('#undo'); page.wait_for_timeout(500)
            if page.evaluate(OBJ, oid)['size'] != at['size']: fail('Undo у маркера')
            page.evaluate("([id,p])=>{const o=window.roomPlan.project.objects.find(o=>o.id===id);o.position=p;window.roomPlan.scene.rebuild()}", [oid, before['position']])
            if page.evaluate(OBJ, oid) != before: fail('предмет не вернулся на место после проверки маркера')
            # ---- PNG export without the editing aids (resize handles, wall handles, snap guides, camera marker)
            select(); r = page.evaluate(SHOTCMP)
            if r['v0'] != [True, True]: fail(f'перед снимком ручки/маркер не видны: {r["v0"]}')
            if r['v1'] != r['v0']: fail(f'после снимка видимость ручек/маркера не вернулась: {r["v0"]} -> {r["v1"]}')
            if r['diff']: fail(f'PNG с выделением и маркером отличается от PNG без них: {r["diff"]} из {r["total"]} пикселей (ручки или маркер попали в снимок)')
            ok(f'экспорт PNG: с выбранным предметом (ручки) и маркером камеры = без выделения и маркера, отличий 0 из {r["total"]} пикселей (байты {"равны" if r["same"] else "различны, пиксели равны"}); после снимка ручки и маркер видны')

            # ---- 3D: top handle
            page.click('#view-3d'); page.wait_for_timeout(800); select(); page.evaluate(ZOOM, oid); page.wait_for_timeout(300); select()
            hs = handles()
            if 'top' not in hs or len(hs) != 9: fail(f'в 3D ручки {sorted(hs)}, ждали 8 + верхнюю')
            if shots: page.screenshot(path=f'{shots}/resize_3d.png'); ok(f'снимок {shots}/resize_3d.png')
            t = hs['top']; a = page.evaluate(PROJ, t['p']); b = page.evaluate(PROJ, [t['p'][0], t['p'][1] + .3, t['p'][2]])
            a, b = [round(a[0]), round(a[1])], [round(b[0]), round(b[1])]
            free((a, b))
            drag(a, b); after = page.evaluate(OBJ, oid); dh = after['size'][1] - before['size'][1]
            px_m = .3 / math.hypot(b[0] - a[0], b[1] - a[1])
            if abs(dh - .3) > .01 + 2 * px_m: fail(f'3D: высота +{dh:.4f} м при указателе на +0.3 м ({px_m * 100:.2f} см/px)')
            # the bottom on the floor: a floor object gets y=0 on any edit (normalizePlacement; the source may hold a few cm), x and z stay
            if after['position'][1] != 0 or d2(after['position'], before['position']) > 1e-9 or after['size'][0] != before['size'][0] or after['size'][2] != before['size'][2]:
                fail(f'3D: верхняя ручка сдвинула низ или след: {before} -> {after}')
            page.wait_for_function(ASSETS, timeout=300000, polling=500); page.wait_for_timeout(300); fr = page.evaluate(FRAME, oid)
            err = max(abs(fr['size'][i] - after['size'][i]) for i in range(3))
            if fr['state'] != 'ready' or err > .02 or abs(fr['bottom'] - after['position'][1]) > .02:
                fail(f'3D: рамка GLB {fr} при размере {after["size"]} (расхождение {err * 100:.2f} см)')
            ok(f'3D верхняя ручка: высота {before["size"][1]:.3f} -> {after["size"][1]:.3f} (+{dh:.4f} м), низ на полу (y={after["position"][1]}), '
               f'рамка GLB {[round(v, 3) for v in fr["size"]]} = размер (±{err * 1000:.1f} мм), низ рамки {fr["bottom"]:.4f}')

            # ---- 3D, camera lowered to the horizon (polar angle near maxPolarAngle): the height handle of a floor wardrobe 0.6 m deep
            # is caught by a press 5 px off its centre (a hand misses by a few px) and changes the height; the bottom stays on the floor
            objs_h = page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)'); ids_h = {o['id'] for o in page.evaluate('()=>structuredClone(window.roomPlan.project.objects)')}
            add_from_library(page, 'wardrobe-2'); page.wait_for_timeout(500)
            wd = next((o for o in page.evaluate('()=>structuredClone(window.roomPlan.project.objects)') if o['id'] not in ids_h), None)
            if not wd or wd['size'][2] < .6 or wd.get('mount') != 'floor': fail(f'шкаф из каталога: {wd}')
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", wd['id']); page.wait_for_timeout(200)
            polar = page.evaluate("""o=>{const s=window.roomPlan.scene,c=s.controls.object,t=s.controls.target,pol=s.controls.maxPolarAngle-.005,r=o.rotation||0;
             t.set(o.position[0],o.position[1]+o.size[1]/2,o.position[2]);const d=Math.max(...o.size)*2.2+1.4,f=[Math.sin(r),Math.cos(r)];  // from the front
             c.position.set(t.x+f[0]*d*Math.sin(pol),t.y+d*Math.cos(pol),t.z+f[1]*d*Math.sin(pol));c.lookAt(t);c.updateProjectionMatrix();s.controls.update();s.dirty=true;
             const v=c.position.clone().sub(t);return [Math.acos(v.y/v.length()),s.controls.maxPolarAngle,c===s.activeCamera,c.position.toArray(),t.toArray()]}""", wd); page.wait_for_timeout(800)
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", wd['id']); page.wait_for_timeout(200); hs = handles()
            if 'top' not in hs: fail(f'горизонт: у шкафа нет ручки высоты: {sorted(hs)}')
            if not (0 <= hs['top']['x'] <= 1600 and 0 <= hs['top']['y'] <= 900): fail(f'горизонт: ручка высоты вне экрана {hs["top"]["x"]:.0f},{hs["top"]["y"]:.0f}; камера {polar}, шкаф {wd["position"]} {wd["size"]}')
            rad = page.evaluate("()=>{const s=window.roomPlan.scene,m=s.resizeHandles.children.find(m=>m.userData.resizeHandle==='top');try{return s.resizeRadius(m)}catch(e){return null}}")
            t = hs['top']; a = [round(t['x']) + 5, round(t['y'])]; b0 = page.evaluate(PROJ, [t['p'][0], t['p'][1] + .3, t['p'][2]]); b = [round(b0[0]) + 5, round(b0[1])]
            free((a, b)); px_m = .3 / math.hypot(b[0] - a[0], b[1] - a[1])
            w0 = page.evaluate(OBJ, wd['id']); drag(a, b); w1 = page.evaluate(OBJ, wd['id']); dh = w1['size'][1] - w0['size'][1]
            if abs(dh - .3) > .02 + 2 * px_m or w1['position'][1] != 0 or d2(w1['position'], w0['position']) > 1e-9:
                fail(f'горизонт: камера {math.degrees(polar[0]):.1f}° (max {math.degrees(polar[1]):.1f}°), ручка высоты при нажатии в 5 px от центра (радиус захвата {rad}): высота {w0["size"][1]:.3f} -> {w1["size"][1]:.3f} (+{dh:.3f} при указателе 0.3), положение {w0["position"]} -> {w1["position"]}')
            ok(f'горизонт: камера {math.degrees(polar[0]):.1f}° (max {math.degrees(polar[1]):.1f}°), шкаф глубиной {wd["size"][2]} м, ручка высоты поймана в 5 px от центра (радиус захвата {rad:.1f} px): высота {w0["size"][1]:.3f} -> {w1["size"][1]:.3f} (+{dh:.3f} м при указателе 0.3, {px_m * 100:.2f} см/px), низ на полу')
            for _ in range(4):
                if page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)') == objs_h: break
                page.click('#undo'); page.wait_for_timeout(400)
            if page.evaluate('()=>JSON.stringify(window.roomPlan.project.objects)') != objs_h: fail('горизонт: Undo не убрал шкаф')

            # ---- save -> reload
            page.click('#save-button'); page.wait_for_function("()=>document.querySelector('#save-state').textContent==='Сохранено на сервере'", timeout=60000)
            page.reload(wait_until='domcontentloaded'); page.wait_for_function(LOADED, timeout=120000)
            re = page.evaluate(OBJ, oid)
            if not re or max(abs(re['size'][i] - after['size'][i]) for i in range(3)) > 1e-6 or d2(re['position'], after['position']) > 1e-6:
                fail(f'после перезагрузки {re and re["size"]} {re and re["position"]} != {after["size"]} {after["position"]}')
            ok(f'«Сохранить» -> перезагрузка: размер {[round(v, 4) for v in re["size"]]} и положение те же')

            # ---- «Исходник»: no handles
            page.wait_for_function(ASSETS, timeout=300000, polling=500)
            page.click('#source-button'); page.wait_for_selector('#source-banner:not([hidden])', timeout=30000); page.wait_for_timeout(300)
            src = page.evaluate("id=>window.roomPlan.project.objects.some(o=>o.id===id)", oid)
            if src: page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", oid); page.wait_for_timeout(200)
            if page.evaluate(HANDLES) is not None: fail('в «Исходнике» есть ручки')
            page.click('#view-2d'); page.wait_for_timeout(800)
            if src: page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", oid); page.wait_for_timeout(200)
            if page.evaluate(HANDLES) is not None: fail('в «Исходнике» (2D) есть ручки')
            page.click('#source-back'); page.wait_for_selector('#source-banner', state='hidden', timeout=30000); page.wait_for_timeout(300); select()
            if page.evaluate(HANDLES) is None: fail('после возврата к правкам ручек нет')
            ok(f'«Исходник»: ручек нет ни в 3D, ни в 2D (предмет {"есть" if src else "нет"} в исходнике); после возврата к правкам ручки снова есть')
            if errors: fail(f'ошибки страницы: {errors[:3]}')
            print('RESIZE UI OK')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
