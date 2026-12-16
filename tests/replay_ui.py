#!/usr/bin/env python3
"""«Повтор обработки» on opening a project built from a video (web/replay.js), in Chrome: what can be checked without eyes, plus shots.

  replay_ui.py URL SLUG [SHOTS_DIR]

Б1 «Открыть» -> #scene-loading shown with class replay, three steps, «Пропустить»; no transition to hidden until the end
Б2 act 1: nothing of the plan in the scene, the video time grows      Б3 act 2: points revealed and growing, video time grows,
   the frustum in the track's pose for the video time (<= 5 cm)       Б4 act 3: walls half grown, the cloud fades
Б5 click -> LOADED in 9–16 s; the end state = the state after page.reload() (no replay); canvases differ <= 2/255 per channel
Б6 skip by «Пропустить» and by Esc in act 2: LOADED within 1 s, the same state   Б7 reload: never class replay, roomPlan.replay null
Б8 a new project: no replay, no «↻ Повтор»   Б9 «↻ Повтор»: same end state, undo and save state untouched, an edit survives
Б10 the editor lives after the replay (2D <-> 3D, a click selects an object)   Б11 no page errors, no responses >= 400
Б12 act 1: the video panel is not shown, nothing covers the big video; act 2: the panel shows the replay's time; a collapsed panel stays collapsed
Б13 the scene's controls hidden during the replay, the same afterwards     Б14 nothing saves or edits during the replay (mouse, click(),
   change on #snap): settings.camera, history, #save-state, no save request; «← Проекты» works      Б15 a failing start leaves no layer
Б16 points (by the state of the scene): a fresh point 3–4 times its size, its own size after >= 0.7 s, the size >= 1.4 × .035
Б22 act 1: the upload bar of the video for processing   Б20 act 2: the window under the video has the frame with the points by depth and a legend, gone after   Б21 a hold with the result's
   caption after each act
Б19 the render beside the video during the replay: in act 2 points and no walls / furniture, after it the finished model   Б17 a new tab with ?project= plays the replay, a reload does not,
   «Открыть» does again   Б18 a project saved in «План 2D»: «Открыть» goes to 3D and plays, 3D after it, no history / unsaved; the
   button from 2D goes to 3D and plays
REPLAY_COLLECT=1: the new items Б16–Б18 do not stop the test, every failure is printed (the oracle's mutation on 13f2347)
Shots (for the eyes): act1.png, act2_a.png, act2_b.png, act3.png, end.png, hud.png.
"""
import math, os, sys, time
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
# journal of #scene-loading: every change of hidden / class with its new value (a MutationObserver set before the page's scripts)
JOURNAL = """window.__sl=[];document.addEventListener('DOMContentLoaded',()=>{const e=document.querySelector('#scene-loading');if(!e)return;
  const log=window.__sl;log.push({t:performance.now(),attr:'init',hidden:e.hidden,cls:e.className});
  new MutationObserver(rs=>{const t=performance.now();rs.forEach((r,i)=>{const next=rs.slice(i+1).find(x=>x.attributeName===r.attributeName);
    const v=next?next.oldValue:e.getAttribute(r.attributeName);log.push({t,attr:r.attributeName,v})})}).observe(e,{attributes:true,attributeOldValue:true,attributeFilter:['hidden','class']})});"""
REPLAYING = "()=>{const e=document.querySelector('#scene-loading');return !!e&&!e.hidden&&e.classList.contains('replay')}"
CAMVIEW = """()=>{const c=window.roomPlan.camview?.rs;if(!c)return null;let pts=0;c.scene.traverse(m=>{if(m.userData.replay&&m.isPoints&&m.visible)pts+=m.geometry.drawRange.count});
  return {arch:!!c.architecture?.visible,furn:!!c.furniture?.visible,walls:(c.architecture?.children||[]).filter(m=>m.userData.wallId&&m.visible).length,pts,replay:!!c._replay,objects:c.replayCount?c.replayCount():0}}"""
DEPTHWIN = "()=>{const c=document.querySelector('#camview canvas.replay-depth');return {canvas:c?[c.width,c.height]:null,depth:window.roomPlan.replay?.state().depth||null}}"
RSTATE = "()=>window.roomPlan.replay?window.roomPlan.replay.state():null"
SCENE = """()=>{const s=window.roomPlan.scene,v=document.querySelector('#video-panel video'),r=n=>Math.round(n*1e5)/1e5;
  return {camera:s.camera.position.toArray(),target:s.controls.target.toArray(),mode:s.mode,controls:s.controls.enabled,
    layers:{architecture:s.architecture.visible,furniture:s.furniture.visible,cloud:s.cloud.visible,labels:s.labels.visible,dimensions:s.dimensionGroup.visible,boxes:s.boxGroup.visible},
    walls:s.architecture.children.map(m=>[m.visible,r(m.scale.x),r(m.scale.y),r(m.scale.z),r(m.position.y)]),
    furniture:s.furniture.children.map(g=>[g.visible,r(g.scale.x),r(g.scale.y),r(g.scale.z),r(g.position.x),r(g.position.z)]),
    replayObjects:s.replayCount(),replay:window.roomPlan.replay,video:v?{time:v.currentTime,paused:v.paused}:null,layersOfProject:JSON.stringify(window.roomPlan.project.layers)}}"""
PLAN_HIDDEN = "()=>{const s=window.roomPlan.scene;return {architecture:s.architecture.visible,furniture:s.furniture.visible,cloud:s.cloud.visible,labels:s.labels.visible}}"
CANVAS = "()=>document.querySelector('#scene canvas').toDataURL('image/png')"
DIFF = """async a=>{const load=src=>new Promise((res,rej)=>{const i=new Image();i.onload=()=>res(i);i.onerror=rej;i.src=src});
  const ia=await load(a),ib=await load(document.querySelector('#scene canvas').toDataURL('image/png')),w=ia.width,h=ia.height;
  if(w!==ib.width||h!==ib.height)return {size:[w,h,ib.width,ib.height]};
  const c=document.createElement('canvas');c.width=w;c.height=h;const g=c.getContext('2d');g.drawImage(ia,0,0);const A=g.getImageData(0,0,w,h).data;
  g.clearRect(0,0,w,h);g.drawImage(ib,0,0);const B=g.getImageData(0,0,w,h).data;let s=0,big=0;
  for(let i=0;i<A.length;i+=4){const d=Math.abs(A[i]-B[i])+Math.abs(A[i+1]-B[i+1])+Math.abs(A[i+2]-B[i+2]);s+=d;if(d>30)big++}
  return {mean:s/(w*h*3),big,w,h}}"""
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
VIS = "e=>{if(!e||!e.isConnected)return false;const r=e.getBoundingClientRect();if(!r.width||!r.height)return false;return e.checkVisibility?e.checkVisibility({opacityProperty:true,visibilityProperty:true}):getComputedStyle(e).visibility!=='hidden'}"
# act 1: the panel and what overlaps the big video (visible elements outside the replay layer, its ancestors and the canvas)
ACT1 = """()=>{const vis=%s,s=window.roomPlan.replay.state(),big=document.querySelector('.replay-video'),layer=document.querySelector('#scene-loading'),b=big.getBoundingClientRect();
  const hits=[...document.querySelectorAll('body *')].filter(e=>!layer.contains(e)&&!e.contains(layer)&&!e.closest('.replay-fly')&&!e.contains(big)&&e.tagName!=='CANVAS'&&e.id!=='scene'&&vis(e)).filter(e=>{const r=e.getBoundingClientRect();return r.left<b.right&&r.right>b.left&&r.top<b.bottom&&r.bottom>b.top})
    .map(e=>e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className?'.'+e.className.split(' ')[0]:''));
  return {t:s.t,act:s.act,panel:vis(document.querySelector('#video-panel')),hits,big:[b.left,b.top,b.width,b.height].map(Math.round),
    controls:['.scene-top','.scene-bottom','.project-stats','#source-banner'].filter(q=>vis(document.querySelector(q)))}}""" % VIS
PANEL = "()=>{const vis=%s,v=document.querySelector('#video-panel video');return {panel:vis(document.querySelector('#video-panel')),time:v.currentTime,collapsed:document.querySelector('#video-panel').classList.contains('collapsed')}}" % VIS
# width of the camera path on the canvas: dark-green runs across the path at 5 places of its drawn part, in canvas pixels
PATHW = """vt=>{const s=window.roomPlan.scene,f=window.roomPlan.project.cameraTrack.frames.filter(f=>f.t<=vt),c=s.renderer.domElement;
  const g=document.createElement('canvas');g.width=c.width;g.height=c.height;const x=g.getContext('2d',{willReadFrequently:true});x.drawImage(c,0,0);
  const P=p=>{const v=s.camera.position.clone().set(...p).project(s.camera);return [(v.x+1)/2*c.width,(1-v.y)/2*c.height]},out=[];
  for(const q of [.2,.35,.5,.65,.8]){const k=Math.floor(f.length*q),a=P(f[k].p),b=P(f[Math.min(k+3,f.length-1)].p);let dx=b[0]-a[0],dy=b[1]-a[1];const L=Math.hypot(dx,dy);if(L<2)continue;dx/=L;dy/=L;
    const m=[(a[0]+b[0])/2,(a[1]+b[1])/2],prof=[];
    for(let i=-12;i<=12;i++){const d=x.getImageData(Math.round(m[0]-dy*i),Math.round(m[1]+dx*i),1,1).data;prof.push((d[0]+d[1]+d[2])/3<100&&d[1]>d[0]+15)}
    let best=0;for(let i=0;i<prof.length;i++){if(!prof[i])continue;let j=i;while(j<prof.length&&prof[j])j++;if(i<=15&&j>=10)best=Math.max(best,j-i);i=j}
    out.push(best)}
  return {widths:out,linewidth:window.roomPlan.scene._replay?.path.material.linewidth??null,ratio:c.width/c.getBoundingClientRect().width}}"""
# what a save / an edit would touch
GUARD = "()=>({camera:JSON.stringify(window.roomPlan.project.settings?.camera??null),snap:window.roomPlan.project.settings?.snap??null,undo:document.querySelector('#undo').disabled,save:document.querySelector('#save-state').textContent})"
INERT = """()=>{const q=e=>!!(e&&e.closest('[inert]'));return {actions:[...document.querySelectorAll('.top-actions>*')].filter(e=>e.id!=='projects-link').map(e=>[e.id||e.textContent.trim(),q(e)]),
  link:q(document.querySelector('#projects-link')),inspector:q(document.querySelector('.inspector')),library:q(document.querySelector('.library'))}}"""



COLLECT = os.environ.get('REPLAY_COLLECT') == '1'; SOFT = []  # the oracle's mutation step on 13f2347: every new item reports


def soft(msg):
    """A failure of a new item (Б16–Б18): fatal, or collected under REPLAY_COLLECT=1."""
    if not COLLECT: fail(msg)
    print('REPLAY UI FAIL: ' + msg); SOFT.append(msg)


def fail(msg):
    print('REPLAY UI FAIL: ' + msg); sys.exit(1)


def ok(msg):
    print('ok ' + msg)


def same(a, b, where):
    """End state a against the reference b (after a reload without replay): camera to 1 mm, the rest exactly."""
    for k in ('camera', 'target'):
        d = math.dist(a[k], b[k])
        if d > 1e-3: fail(f'{where}: {k} вида {a[k]} != {b[k]} ({d:.4f} м)')
    for k in ('mode', 'controls', 'layers', 'walls', 'furniture', 'layersOfProject'):
        if a[k] != b[k]:
            diff = [i for i, (x, y) in enumerate(zip(a[k], b[k])) if x != y][:5] if isinstance(a[k], list) else ''
            fail(f'{where}: {k} не тот, что при обычном открытии: {str(a[k])[:300]} != {str(b[k])[:300]} {diff}')
    if a['replayObjects'] != 0: fail(f'{where}: в сцене {a["replayObjects"]} объектов повтора')
    if a['replay'] is not None: fail(f'{where}: window.roomPlan.replay не null')
    if not a['video'] or a['video']['time'] != 0 or not a['video']['paused']: fail(f'{where}: видео не на 0:00 или не на паузе: {a["video"]}')


def main():
    url, slug = sys.argv[1], sys.argv[2]; shots = sys.argv[3] if len(sys.argv) > 3 else None
    if shots: os.makedirs(shots, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900}); errors = []
            page.add_init_script(JOURNAL)
            page.on('pageerror', lambda e: errors.append(str(e)))
            console = []; page.on('console', lambda m: console.append(f'{m.type}: {m.text[:200]}'))
            failed = []; page.on('response', lambda r: failed.append(f'{r.status} {r.url}') if r.status >= 400 else None)

            def shot(name, **kw):
                if shots: page.screenshot(path=os.path.join(shots, name), **kw)

            def journal(): return page.evaluate('()=>window.__sl')

            def states(until, every=150, limit=30):
                """Replay states every `every` ms while until(state) is false; the last one included."""
                out = []; t0 = time.time()
                while time.time() - t0 < limit:
                    s = page.evaluate(RSTATE)
                    if s is None: break
                    out.append(s)
                    if until(s): break
                    page.wait_for_timeout(every)
                return out

            def wait_act(act, limit=30):
                ss = states(lambda s: s['act'] >= act, 60, limit)
                if not ss or ss[-1]['act'] != act: fail(f'не застал акт {act}: {[(s["act"], round(s["t"], 2)) for s in ss[-3:]]}')
                return ss[-1]

            def open_demo():
                page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
                page.evaluate('()=>document.fonts.ready.then(()=>true)')
                t = page.evaluate('()=>performance.now()'); page.click(f'[data-open="demo-{slug}"]')
                page.wait_for_function(f"()=>({REPLAYING})()||({LOADED})()", timeout=120000)
                if not page.evaluate(REPLAYING): fail('«Открыть»: проект открылся без повтора (#scene-loading без класса replay)')
                return t

            def settle():
                page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
                page.mouse.move(5, 5); page.wait_for_timeout(1500)

            # ---- Б1 «Открыть» -> the replay layer
            t_click = open_demo()
            # Б21: the phases of the replay and its captions, recorded in the page every 100 ms
            page.evaluate("()=>{window.__ph=[];const id=setInterval(()=>{const r=window.roomPlan.replay;if(!r){clearInterval(id);return}const s=r.state();window.__ph.push([s.act,s.phase,document.querySelector('#replay-caption')?.textContent||''])},100)}")
            layer = page.evaluate("""()=>{const e=document.querySelector('#scene-loading');return {steps:[...e.querySelectorAll('.replay-step')].map(x=>x.textContent),
              tag:e.querySelector('.replay-tag')?.textContent,bg:getComputedStyle(e).backgroundColor}}""")
            if layer['steps'] != ['Видео', '3D-информация', 'План']: fail(f'шаги повтора: {layer["steps"]}')
            if layer['tag'] != 'Повтор обработки': fail(f'пометка слоя: {layer["tag"]}')
            skip = page.locator('#replay-skip')
            if not skip.is_visible() or skip.inner_text().strip() != 'Пропустить': fail('кнопки «Пропустить» не видно')
            if layer['bg'] not in ('rgba(0, 0, 0, 0)', 'transparent'): fail(f'слой повтора не прозрачный: {layer["bg"]}')
            a12 = page.evaluate(ACT1)
            if a12['act'] != 1 or a12['t'] > 1.5: fail(f'Б12: первый замер не в первые 1.5 с акта 1: {a12}')
            if a12['panel']: fail('Б12 акт 1: панель видео видна')
            if a12['hits']: fail(f'Б12 акт 1: крупный ролик {a12["big"]} перекрыт или пересекается с {a12["hits"][:6]}')
            if a12['controls']: fail(f'Б13: во время повтора видны {a12["controls"]}')
            ok(f'Б12 акт 1 (t = {a12["t"]:.2f} с): панели видео нет, крупный ролик {a12["big"]} ни с чем не пересекается, кроме слоя повтора')
            ok('Б13 во время повтора .scene-top, .scene-bottom, .project-stats, #source-banner не видны')
            ok(f'Б1 «Открыть»: #scene-loading.replay, шаги {" → ".join(layer["steps"])}, «{layer["tag"]}», «Пропустить» видна, фон слоя прозрачный')

            # ---- Б2 act 1
            a1 = []
            t_end = time.time() + 5
            while time.time() < t_end:
                s = page.evaluate(RSTATE)
                if not s or s['act'] != 1: break
                hid = page.evaluate(PLAN_HIDDEN); cap = page.locator('#replay-caption').inner_text()
                a1.append((s, hid, cap))
                if len(a1) >= 2 and s['t'] - a1[0][0]['t'] > .4: break
                page.wait_for_timeout(150)
            if len(a1) < 2: fail(f'акт 1: меньше двух замеров ({len(a1)})')
            for s, hid, cap in a1:
                if any(hid.values()) or s['revealed'] != 0: fail(f'акт 1: в сцене видно {hid}, точек {s["revealed"]}')
                if not cap.startswith('Загружаем видео · '): fail(f'акт 1: подпись «{cap}»')
            v0, v1 = a1[0][0]['videoTime'], a1[-1][0]['videoTime']
            big1 = a1[-1][0].get('big')
            if not v1 > v0:
                trail = []
                for _ in range(8):
                    page.wait_for_timeout(500); x = page.evaluate(RSTATE); trail.append((round(x['t'], 1), x['act'], x.get('big')) if x else None)
                res = page.evaluate("()=>performance.getEntriesByType('resource').filter(e=>/demo-video/.test(e.name)).map(e=>[e.name.slice(-40),Math.round(e.startTime),Math.round(e.duration),e.transferSize,e.responseStatus])")
                vids = page.evaluate("()=>[...document.querySelectorAll('video')].map(v=>[v.currentSrc.slice(-40),v.readyState,v.networkState,v.preload,v.parentElement?.className])")
                print('диагностика ролика:', trail, '\nресурсы видео:', res, '\nэлементы video:', vids, '\nконсоль:', console[-8:])
                fail(f'акт 1: время видео не растёт: {v0} -> {v1}; ролик {big1}')
            up = page.evaluate("()=>{const t=document.querySelector('.replay-upload-text'),i=document.querySelector('.replay-upload-bar i');return t?{text:t.textContent,fill:i.style.width}:null}")
            if not up or not up['text'].startswith('Загружаем видео на обработку · '): soft(f'Б22 акт 1: нет полосы загрузки видео на обработку: {up}')
            else: ok(f'Б22 акт 1: полоса загрузки «{up["text"]}», заполнена на {up["fill"]}')
            ok(f'Б2 акт 1: стен, мебели, облака и подписей нет; видео {v0:.2f} -> {v1:.2f} с; «{a1[0][2]}»')

            # ---- Б3 act 2
            frames = page.evaluate('()=>window.roomPlan.project.cameraTrack.frames.map(f=>[f.t,...f.p])')

            def pose(t):
                if t <= frames[0][0]: return frames[0][1:]
                if t >= frames[-1][0]: return frames[-1][1:]
                lo, hi = 0, len(frames) - 1
                while hi - lo > 1:
                    m = (lo + hi) // 2
                    if frames[m][0] <= t: lo = m
                    else: hi = m
                a = (t - frames[lo][0]) / (frames[hi][0] - frames[lo][0])
                return [frames[lo][i] + (frames[hi][i] - frames[lo][i]) * a for i in (1, 2, 3)]
            BOTH = f"()=>[({RSTATE})(),({PANEL})()]"  # the replay's state and the panel's video in one call
            s2a = wait_act(2); page.wait_for_timeout(700); s2a, p2a = page.evaluate(BOTH)
            page.wait_for_timeout(500); s2b, p2b = page.evaluate(BOTH); cap2 = page.locator('#replay-caption').inner_text()
            pw_ = page.evaluate(PATHW, s2b['videoTime']); cv2 = page.evaluate(CAMVIEW); d20 = page.evaluate(DEPTHWIN)
            shot('act2_a.png'); shot('hud.png', clip={'x': 300, 'y': 60, 'width': 1000, 'height': 140}); shot('act2_b.png')  # after the measurements: a shot takes ~2 s on x4
            if not d20['canvas'] or not d20['depth'] or d20['depth']['drawn'] <= 0 or len(d20['depth']['legend']) != 2: soft(f'Б20 акт 2: в окне под видео нет кадра с точками по глубине и легендой: {d20}')
            else: ok(f'Б20 акт 2: в окне под видео кадр с {d20["depth"]["drawn"]} точками по глубине, легенда «{d20["depth"]["legend"][0]} … {d20["depth"]["legend"][1]}», холст {d20["canvas"]}')
            for s, pp in ((s2a, p2a), (s2b, p2b)):
                if not pp['panel']: fail('Б12 акт 2: панели видео не видно')
                if abs(pp['time'] - s['videoTime']) > 6: fail(f'Б12 акт 2: видео панели на {pp["time"]:.1f} с, повтор на {s["videoTime"]:.1f} с')
            if not p2b['time'] > p2a['time']: fail(f'Б12 акт 2: время видео панели не идёт: {p2a["time"]} -> {p2b["time"]}')
            if not cv2 or cv2['arch'] or cv2['furn'] or cv2['pts'] <= 0: soft(f'Б19 акт 2: в окне «модель с камеры» не только точки: {cv2}')
            else: ok(f'Б19 акт 2: в окне «модель с камеры» {cv2["pts"]} появившихся точек, стен и мебели не видно')
            ok(f'Б12 акт 2: панель видна, её видео {p2a["time"]:.1f} -> {p2b["time"]:.1f} с при времени повтора {s2a["videoTime"]:.1f} -> {s2b["videoTime"]:.1f} с')
            ws = sorted(pw_['widths'])
            if len(ws) < 3 or not 2 <= ws[len(ws) // 2] <= 6: fail(f'Б3 путь камеры: ширина на холсте {pw_["widths"]} px (нужно ~3), linewidth {pw_["linewidth"]}')
            ok(f'Б3 путь камеры: Line2 linewidth {pw_["linewidth"]} px, на холсте поперёк пути {pw_["widths"]} px (медиана {ws[len(ws) // 2]}), фрустум глубиной 1 м с заливкой кадра')
            for s in (s2a, s2b):
                if not s or s['act'] != 2: fail(f'акт 2: замер не в акте 2: {s}')
                if not 0 < s['revealed'] < s['total']: fail(f'акт 2: точек {s["revealed"]} из {s["total"]}')
                d = math.dist(s['frustum'], pose(s['videoTime']))
                if d > .05: fail(f'акт 2: фрустум {s["frustum"]} не в позе трека при {s["videoTime"]:.2f} с ({d:.3f} м)')
            if not s2b['revealed'] > s2a['revealed']: fail(f'акт 2: точек не прибавляется: {s2a["revealed"]} -> {s2b["revealed"]}')
            if not s2b['videoTime'] > s2a['videoTime']: fail(f'акт 2: время видео не растёт: {s2a["videoTime"]} -> {s2b["videoTime"]}')
            if not cap2.startswith('Выделяем 3D: позы камеры и точки сцены · '): fail(f'акт 2: подпись «{cap2}»')
            ok(f'Б3 акт 2: точек {s2a["revealed"]} -> {s2b["revealed"]} из {s2a["total"]}, видео {s2a["videoTime"]:.1f} -> {s2b["videoTime"]:.1f} с, '
               f'фрустум в позе трека (≤ {max(math.dist(s["frustum"], pose(s["videoTime"])) for s in (s2a, s2b)) * 100:.2f} см); «{cap2}»')

            # ---- Б4 act 3
            wait_act(3); a3 = []; shot3 = False
            while True:
                s = page.evaluate(RSTATE)
                if not s or s['act'] != 3: break
                a3.append(s)
                if not shot3 and 0 < s['wallsProgress'] < 1: shot('act3.png'); shot3 = True; cap3 = page.locator('#replay-caption').inner_text()
                page.wait_for_timeout(120)
            mid = [s for s in a3 if 0 < s['wallsProgress'] < 1]
            if not mid: fail(f'акт 3: нет замера со стенами в росте: {[round(s["wallsProgress"], 2) for s in a3]}')
            ops = [s['cloudOpacity'] for s in a3]
            if len(ops) < 2 or any(b > a + 1e-9 for a, b in zip(ops, ops[1:])) or not ops[-1] < ops[0]: fail(f'акт 3: облако не гаснет: {ops}')
            if not cap3.startswith('Строим план: стены, проёмы, мебель · '): fail(f'акт 3: подпись «{cap3}»')
            ok(f'Б4 акт 3: стены {mid[0]["wallsProgress"]:.2f} в росте, облако {ops[0]:.2f} -> {ops[-1]:.2f}; «{cap3}»')

            # ---- Б5 the end = a usual opening
            page.wait_for_function(LOADED, timeout=60000); ph = page.evaluate('()=>window.__ph||[]')  # Б21: read before the reload of Б7
            j = journal(); after = [e for e in j if e['t'] >= t_click]
            hid = [e for e in after if e['attr'] == 'hidden' and e['v'] is not None]
            on = next((e['t'] for e in after if e['attr'] == 'class' and 'replay' in (e['v'] or '').split()), None)
            if not hid or on is None: fail(f'Б5: журнал #scene-loading без класса replay или без конца: {after}')
            if len(hid) != 1: fail(f'Б5: #scene-loading становился hidden до конца повтора: {after}')
            t_loaded = hid[0]['t']; total = (t_loaded - t_click) / 1000; dur = (t_loaded - on) / 1000
            if not 15 <= total <= 24: soft(f'Б5: от клика до LOADED {total:.1f} с, нужно 15–24 (18 с повтора с паузами)')
            settle(); end = page.evaluate(SCENE); png = page.evaluate(CANVAS); shot('end.png')
            page.reload(wait_until='domcontentloaded'); settle(); ref = page.evaluate(SCENE)
            j = journal()
            if any(e['attr'] == 'class' and 'replay' in (e['v'] or '').split() for e in j) or 'replay' in (j[0].get('cls') or ''): fail(f'Б7: при перезагрузке был повтор: {j}')
            if page.evaluate('()=>window.roomPlan.replay') is not None: fail('Б7: window.roomPlan.replay не null после перезагрузки')
            ok('Б7 перезагрузка (?project=): класс replay не появлялся ни разу, window.roomPlan.replay = null')
            same(end, ref, 'Б5 конец повтора')
            want = {1: 'Видео загружено', 2: '3D-информация получена', 3: 'План построен'}
            holds = {a: next((c for x, p_, c in ph if x == a and p_ == 'hold'), None) for a in (1, 2, 3)}
            if not all(holds[a] and holds[a].startswith(want[a]) for a in want): soft(f'Б21: паузы с подписью результата не у каждого акта: {holds}')
            else: ok('Б21 пауза после каждого акта (phase hold), подписи: ' + ' | '.join(f'«{holds[a]}»' for a in (1, 2, 3)))
            dg = page.evaluate("()=>document.querySelectorAll('#camview canvas.replay-depth').length")
            if dg: soft(f'Б20: после повтора в окне под видео остался холст кадра ({dg})')
            else: ok('Б20 после повтора холста кадра в окне под видео нет — обычный рендер')
            cve = page.evaluate(CAMVIEW)
            if not cve or cve['replay'] or cve['objects'] or not cve['arch'] or cve['walls'] == 0: fail(f'Б19 после повтора окно «модель с камеры» не готовая модель: {cve}')
            ok(f'Б19 после повтора окно «модель с камеры» — готовая модель: стен {cve["walls"]}, объектов повтора 0')
            diff = page.evaluate(DIFF, png)
            if 'mean' not in diff or diff['mean'] > 2: fail(f'Б5: холст после повтора и после перезагрузки различаются: {diff}')
            ok(f'Б5 конец: от клика до LOADED {total:.1f} с (повтор на экране {dur:.1f} с), до конца ни одного hidden; камера, режим, слои, стены, мебель, '
               f'видео 0:00 на паузе — как после перезагрузки; объектов повтора 0; холсты {diff["w"]}×{diff["h"]} в среднем на {diff["mean"]:.3f}/255')
            if not page.locator('#replay-button').is_visible(): fail('кнопки «↻ Повтор» не видно у проекта с треком')

            # ---- Б6 skip: the button, then Esc
            for how in ('кнопка', 'Esc'):
                page.click('#projects-link'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
                open_demo()
                if how == 'кнопка':  # the shot of act 1 here: in Б2 the measurements take the whole act
                    shot('act1.png'); s = page.evaluate(RSTATE)
                    ok(f'снимок act1.png в акте {s and s["act"]} (t = {s and s["t"]:.1f} с)')
                wait_act(2)
                if how == 'кнопка':  # ---- Б16 the points in the middle of act 2 (t = 5 s)
                    page.wait_for_function('()=>{const s=window.roomPlan.replay?.state();return !s||s.t>=6.15}', timeout=20000, polling=30)  # the middle of act 2: 2.5 + 1.2 + 2.5 s
                    # by the state of the scene (simplified 17.11 on the orchestrator's word: no pixel thresholds, no comparison with an older commit)
                    m = page.evaluate("()=>{const s=window.roomPlan.replay.state(),k=s.revealed-1;return {t:s.t,k,f:window.roomPlan.scene.replayPointSize?.(k)??null}}")
                    page.wait_for_timeout(750)
                    m2 = page.evaluate("k=>window.roomPlan.scene.replayPointSize?.(k)??null", m['k']); f = m['f']
                    if not f or not m2: soft('Б16: у сцены нет размера точки повтора (replayPointSize)')
                    elif f['size'] / f['base'] < 3 or abs(m2['size'] - m2['base']) > 1e-9 or f['base'] < 1.4 * .035:
                        soft(f'Б16: свежая точка {f["size"]:.4f} при обычной {f["base"]:.4f} (×{f["size"] / f["base"]:.2f}), через 0.75 с {m2["size"]:.4f}')
                    else: ok(f'Б16 точки в середине акта 2 (t = {m["t"]:.2f} с): свежая {f["size"] * 1000:.1f} мм = ×{f["size"] / f["base"]:.2f} обычной {f["base"] * 1000:.1f} мм '
                             f'(≥ 1.4 × 35 мм), через 0.75 с та же точка {m2["size"] * 1000:.1f} мм')
                t0 = page.evaluate('()=>performance.now()')
                if how == 'кнопка': page.click('#replay-skip')
                else: page.keyboard.press('Escape')
                page.wait_for_function(LOADED, timeout=5000)
                hid = [e for e in journal() if e['t'] >= t0 and e['attr'] == 'hidden' and e['v'] is not None]
                if not hid: fail(f'Б6 {how}: нет перехода в hidden')
                dt = hid[0]['t'] - t0
                if dt > 1000: fail(f'Б6 {how}: LOADED через {dt:.0f} мс после пропуска')
                settle(); same(page.evaluate(SCENE), ref, f'Б6 пропуск ({how})')
                ok(f'Б6 пропуск ({how}) в акте 2: LOADED через {dt:.0f} мс, состояние как при обычном открытии')

            # ---- Б9 «↻ Повтор»
            undo0 = page.evaluate("()=>document.querySelector('#undo').disabled"); save0 = page.locator('#save-state').inner_text()
            if not undo0: fail('Б9: #undo активен до правок')
            page.click('#library-toggle'); page.wait_for_timeout(400)  # the library open: it must be inert too, the toggle pressed afterwards
            pressed0 = page.evaluate("()=>[...document.querySelectorAll('[aria-pressed]')].map(e=>[e.id,e.getAttribute('aria-pressed')])"); mode0 = page.evaluate('()=>window.roomPlan.scene.mode')
            g0 = page.evaluate(GUARD); saves = []
            def rq(r):
                if '/save' in r.url or '/api/export/project' in r.url or '/api/validate' in r.url: saves.append(r.url)
            page.on('request', rq)
            page.click('#replay-button'); page.wait_for_function(REPLAYING, timeout=10000)
            hidden13 = [q for q in ('.scene-top', '.scene-bottom', '.project-stats') if page.locator(q).is_visible()]
            if hidden13: fail(f'Б13: во время повтора по кнопке видны {hidden13}')
            ine = page.evaluate(INERT)
            if not all(v for _, v in ine['actions']) or not ine['inspector'] or not ine['library'] or ine['link']: fail(f'Б14: во время повтора принимают нажатия: {ine}')
            box = page.locator('#save-button').bounding_box(); page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            lab = page.evaluate("()=>{const r=document.querySelector('#cutaway').closest('label')?.getBoundingClientRect();return r&&r.width?[r.left+r.width-12,r.top+r.height/2]:null}")
            cut0 = page.evaluate("()=>document.querySelector('#cutaway').checked")
            if lab: page.mouse.click(*lab)
            page.evaluate("""()=>{document.querySelector('#save-button').click();document.querySelector('#zip-button').click();
              const e=document.querySelector('#snap');e.checked=!e.checked;e.dispatchEvent(new Event('change',{bubbles:true}));e.checked=!e.checked;
              const l=document.querySelector('#light-intensity');l.dispatchEvent(new Event('input',{bubbles:true}));l.dispatchEvent(new Event('change',{bubbles:true}))}""")
            page.wait_for_timeout(800); g1 = page.evaluate(GUARD); cut1 = page.evaluate("()=>document.querySelector('#cutaway').checked")
            if g1 != g0 or saves or cut1 != cut0: fail(f'Б14: во время повтора сохранение или правка прошли: {g0} -> {g1}, запросы {saves}, срез стен {cut0} -> {cut1}')
            ok(f'Б14 во время повтора: .top-actions (кроме «← Проекты»), .inspector, .library — inert; мышь по «Сохранить» и «Срез стен», click() по «Сохранить» и «ZIP», '
               f'change на #snap и «Свет» — settings.camera, история (#undo выключен), «{g0["save"]}» те же, запросов сохранения 0')
            settle(); page.remove_listener('request', rq)
            same(page.evaluate(SCENE), ref, 'Б9 повтор по кнопке')
            pressed1 = page.evaluate("()=>[...document.querySelectorAll('[aria-pressed]')].map(e=>[e.id,e.getAttribute('aria-pressed')])")
            ine = page.evaluate(INERT)
            if pressed1 != pressed0 or page.evaluate('()=>window.roomPlan.scene.mode') != mode0: fail(f'Б13: после повтора нажатые кнопки или режим другие: {pressed0} -> {pressed1}')
            if any(v for _, v in ine['actions']) or ine['inspector'] or ine['library'] or not all(page.locator(q).is_visible() for q in ('.scene-top', '.scene-bottom', '.project-stats')): fail(f'Б13/Б14: после повтора не всё вернулось: {ine}')
            box = page.locator('#save-button').bounding_box()
            if not page.evaluate("([x,y])=>document.elementFromPoint(x,y)?.closest('#save-button')!==null", [box['x'] + box['width'] / 2, box['y'] + box['height'] / 2]): fail('Б14: после повтора «Сохранить» не принимает нажатий')
            ok(f'Б13 после повтора: элементы сцены видны, нажатые кнопки {[i for i, v in pressed1 if v == "true"]} и режим {mode0} те же')
            ok('Б14 после повтора: шапка, инспектор и библиотека снова нажимаются')
            page.click('#library-toggle'); page.wait_for_timeout(400)
            undo1 = page.evaluate("()=>document.querySelector('#undo').disabled"); save1 = page.locator('#save-state').inner_text()
            if not undo1 or save1 != save0: fail(f'Б9: повтор тронул историю или признак правок: undo выключен {undo1}, «{save0}» -> «{save1}»')
            objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)')
            o = next(o for o in objs if o.get('mount', 'floor') == 'floor' and not o.get('supportId'))
            page.evaluate("id=>window.roomPlan.scene.select({type:'object',id})", o['id']); page.wait_for_timeout(300)
            page.evaluate("v=>{const e=document.querySelector('[data-position=\"0\"]');e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}))}", str(round(o['position'][0] + .3, 2)))
            page.wait_for_timeout(500)
            moved = page.evaluate('id=>window.roomPlan.project.objects.find(o=>o.id===id).position', o['id'])
            if abs(moved[0] - o['position'][0]) < .05: fail(f'Б9: сдвиг предмета не применился: {o["position"]} -> {moved}')
            if page.evaluate("()=>document.querySelector('#undo').disabled"): fail('Б9: после сдвига #undo не активен')
            save1 = page.locator('#save-state').inner_text(); page.evaluate('()=>window.roomPlan.scene.select(null)')
            if page.locator('#video-panel-body').is_visible(): page.click('#video-panel-toggle'); page.wait_for_timeout(300)
            page.click('#replay-button'); page.wait_for_function(REPLAYING, timeout=10000); settle()
            pc = page.evaluate(PANEL)
            if not pc['collapsed'] or page.locator('#video-panel-body').is_visible(): fail(f'Б12: свёрнутая панель после повтора развернулась: {pc}')
            ok('Б12 свёрнутая панель видео после повтора по кнопке осталась свёрнутой')
            after = page.evaluate('id=>window.roomPlan.project.objects.find(o=>o.id===id).position', o['id'])
            if after != moved: fail(f'Б9: после повтора сдвиг потерян: {moved} -> {after}')
            if page.evaluate("()=>document.querySelector('#undo').disabled") or page.locator('#save-state').inner_text() != save1: fail('Б9: после повтора с правками #undo не активен или признак правок сменился')
            ok(f'Б9 «↻ Повтор»: конец как при обычном открытии, #undo выключен, «{save0}» не сменилось; сдвиг {o["position"][0]:.2f} -> {moved[0]:.2f} пережил повтор, #undo активен')

            # ---- Б10 the editor lives
            page.click('#view-2d'); page.wait_for_timeout(1200)
            if page.evaluate('()=>window.roomPlan.scene.mode') != '2d': fail('Б10: «План 2D» не включился')
            page.click('#view-3d'); page.wait_for_timeout(1200)
            if page.evaluate('()=>window.roomPlan.scene.mode') != '3d': fail('Б10: «3D» не включился')
            if page.locator('#video-panel-body').is_visible(): page.click('#video-panel-toggle'); page.wait_for_timeout(300)
            picked = None
            for o in sorted(objs, key=lambda o: -o['size'][0] * o['size'][2])[:8]:
                pt = page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .9, o['position'][2]])
                if not page.evaluate(FREE, [round(pt[0]), round(pt[1])]): continue
                page.mouse.click(round(pt[0]), round(pt[1])); page.wait_for_timeout(400)
                sel = page.evaluate('()=>window.roomPlan.scene.selected')
                if sel and sel.get('type') == 'object': picked = (o['name'], sel['id']); break
            if not picked: fail('Б10: кликом не выделился ни один предмет')
            ok(f'Б10 редактор после повтора: «План 2D» ↔ «3D» переключаются, клик выделил предмет «{picked[0]}»')

            # ---- Б14 «← Проекты» works during the replay
            page.click('#replay-button'); page.wait_for_function(REPLAYING, timeout=10000)
            page.click('#projects-link'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            if not page.locator('#projects-screen').is_visible(): fail('Б14: «← Проекты» во время повтора не открыл экран проектов')
            ok('Б14 «← Проекты» во время повтора работает: экран проектов')

            # ---- Б15 a start that throws after the layer is added: no layer left, the project opened as usual
            page.evaluate("()=>{window.roomPlan.scene.replayBegin=()=>{throw new Error('Б15: проверочный сбой запуска')}}")
            n_err = len(errors); page.click(f'[data-open="demo-{slug}"]'); page.wait_for_function(LOADED, timeout=60000); page.wait_for_timeout(500)
            st15 = page.evaluate("""()=>({layers:document.querySelectorAll('.replay-layer, .replay-video').length,replay:window.roomPlan.replay,name:window.roomPlan.project?.name,
              replaying:document.body.classList.contains('replaying'),inert:document.querySelectorAll('[inert]').length,cls:document.querySelector('#scene-loading').className,
              panel:getComputedStyle(document.querySelector('#video-panel')).visibility})""")
            if st15['layers'] or st15['replay'] is not None or not st15['name'] or st15['replaying'] or st15['inert'] or 'replay' in st15['cls'] or st15['panel'] != 'visible' or len(errors) != n_err:
                fail(f'Б15: после сбоя запуска осталось от повтора: {st15}, ошибки страницы {errors[n_err:]}')
            ok(f'Б15 сбой replayBegin: .replay-layer нет, LOADED, проект «{st15["name"]}» открыт, панель видна, inert нет, pageerror нет')

            # ---- Б17 by the address: a new tab plays the replay, a reload does not, «Открыть» does again
            ctx = browser.new_context(viewport={'width': 1600, 'height': 900}); p2 = ctx.new_page(); p2.add_init_script(JOURNAL)
            p2.on('pageerror', lambda e: errors.append(str(e)))
            def p2_replayed():
                return any(e['attr'] == 'class' and 'replay' in (e['v'] or '').split() for e in p2.evaluate('()=>window.__sl'))
            p2.goto(f'{url}?project=demo-{slug}', wait_until='domcontentloaded'); p2.wait_for_function(f"()=>({REPLAYING})()||({LOADED})()", timeout=120000)
            new_tab = p2.evaluate(REPLAYING); p2.wait_for_function(LOADED, timeout=60000)
            p2.reload(wait_until='domcontentloaded'); p2.wait_for_function(LOADED, timeout=120000); p2.wait_for_timeout(500); after_reload = p2_replayed()
            p2.click('#projects-link'); p2.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000); p2.click(f'[data-open="demo-{slug}"]')
            p2.wait_for_function(f"()=>({REPLAYING})()||({LOADED})()", timeout=120000); again = p2.evaluate(REPLAYING)
            if again: p2.keyboard.press('Escape')
            ctx.close()
            if not new_tab or after_reload or not again: soft(f'Б17: новая вкладка с ?project= — повтор {new_tab}; перезагрузка — повтор {after_reload}; «Открыть» — повтор {again}')
            else: ok('Б17 новая вкладка с ?project=demo-… — повтор идёт сам; перезагрузка в той же вкладке — повтора нет; «Открыть» — повтор снова')

            # ---- Б18 a project saved in «План 2D»
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.click(f'[data-open="demo-{slug}"]'); page.wait_for_function(f"()=>({REPLAYING})()||({LOADED})()", timeout=120000)
            if page.evaluate(REPLAYING): page.keyboard.press('Escape')
            page.wait_for_function(LOADED, timeout=60000); page.click('#view-2d'); page.wait_for_timeout(800)
            page.wait_for_timeout(700); page.click('#save-button')  # the save is done when the address names the new copy (the status may say «unsaved» if the view still settles)
            page.wait_for_function(f"()=>{{const p=new URLSearchParams(location.search).get('project');return !!p&&p!=='demo-{slug}'&&!/Сохраняем/.test(document.querySelector('#save-state').textContent)}}", timeout=60000)
            pid = page.evaluate("()=>new URLSearchParams(location.search).get('project')")
            saved_view = page.evaluate(f"async()=>(await (await fetch('/api/projects/'+encodeURIComponent({pid!r}))).json()).project.settings?.view")
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="{pid}"]', timeout=60000)
            page.click(f'[data-open="{pid}"]'); page.wait_for_function(f"()=>({REPLAYING})()||({LOADED})()", timeout=120000)
            r18 = page.evaluate(REPLAYING); mode18 = page.evaluate('()=>window.roomPlan.scene.mode')
            page.wait_for_function(LOADED, timeout=60000); page.wait_for_timeout(500)
            end18 = page.evaluate("()=>({mode:window.roomPlan.scene.mode,undo:document.querySelector('#undo').disabled,save:document.querySelector('#save-state').textContent})")
            page.click('#view-2d'); page.wait_for_timeout(800)
            page.click('#replay-button'); page.wait_for_timeout(300); r18b = page.evaluate(REPLAYING); mode18b = page.evaluate('()=>window.roomPlan.scene.mode')
            if r18b: page.keyboard.press('Escape')
            page.wait_for_function(LOADED, timeout=60000)
            if saved_view != '2d' or not r18 or mode18 != '3d' or end18['mode'] != '3d' or not end18['undo'] or 'несохран' in end18['save'] or not r18b or mode18b != '3d':
                soft(f'Б18: сохранён в {saved_view}; «Открыть» — повтор {r18} в режиме {mode18}, после {end18}; кнопка из 2D — повтор {r18b} в режиме {mode18b}')
            else: ok(f'Б18 проект {pid}, сохранённый в «План 2D»: «Открыть» — повтор в 3D, после него 3D, #undo выключен, «{end18["save"]}»; «↻ Повтор» из 2D — переход в 3D и повтор')

            # ---- Б8 a new project: no track -> no replay, no button
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector('#new-project', timeout=60000)
            page.click('#new-project'); page.wait_for_function(LOADED, timeout=60000); page.wait_for_timeout(500)
            if any(e['attr'] == 'class' and 'replay' in (e['v'] or '').split() for e in journal()): fail('Б8: у нового проекта был повтор')
            if page.evaluate('()=>window.roomPlan.replay') is not None: fail('Б8: window.roomPlan.replay не null')
            if page.locator('#replay-button').is_visible(): fail('Б8: кнопка «↻ Повтор» видна у проекта без трека')
            ok('Б8 новый проект: без повтора, кнопки «↻ Повтор» нет')

            if errors: fail(f'Б11 ошибки страницы: {errors[:3]}')
            if failed: fail(f'Б11 не загрузилось: {failed[:5]}')
            ok('Б11 ошибок страницы и ответов ≥ 400 нет')
            if SOFT: print(f'REPLAY UI FAIL: новых пунктов красных {len(SOFT)}'); sys.exit(1)
            print('REPLAY UI OK')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
