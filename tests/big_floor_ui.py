#!/usr/bin/env python3
"""A real floor (or any demo) opened in headless Chrome as the owner opens it: «Открыть» on the projects screen, the replay to its end,
every model by its url. Raw facts and numbers to a JSON file — tools/check_bigfloor.sh judges them (no thresholds on speed).

  big_floor_ui.py URL SLUG OUT_JSON [SHOTS_DIR]

Facts: objects of the project, furniture groups in the scene, models ready / failed, pendingAssets, assetErrors, requests of models
(/api/projects/…/asset/…) and their ids, requests to another origin, console errors, page errors, HTTP ≥ 400, the replay's acts and end,
the video advancing. Numbers: click → project answer, click → all models, the replay's length; a frame while the camera turns (median, p90
of 30), draw calls and triangles (renderer.info), pick (median of 10), a drag (move handler, release), 3D → plan → 3D, undo, JS heap,
«Параметры» of a selected object; the GL renderer string. Shots: 3d.png (after loading), plan.png, camview_mid.png (the video in the middle
and the «model from the camera» beside). The frame, pick, drag, 3D/plan, undo and heap code is tests/perf_scene.py's (dj83sua).
Linux (x4): software GL (SwiftShader) — numbers of speed do not count there; macOS: the real GPU of the Mac.
"""
import json, os, platform, re, sys, time
from urllib.parse import unquote, urlsplit
from playwright.sync_api import sync_playwright

GL_SOFT = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader']
COMMON = ['--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required', '--enable-precise-memory-info', '--mute-audio']
ARGS = COMMON + (['--ignore-gpu-blocklist'] if platform.system() == 'Darwin' else GL_SOFT)
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
RSTATE = "()=>window.roomPlan&&window.roomPlan.replay?window.roomPlan.replay.state():null"
SCENE = """()=>{const rp=window.roomPlan,s=rp.scene,g=s.furniture.children.filter(c=>c.userData.objectId),st={};
  for(const c of g){const k=c.userData.assetState||'none';st[k]=(st[k]||0)+1}
  const models=rp.project.assets.filter(a=>/gltf|glb/.test(a.mime||'')||/\\.glb$/i.test(a.name||''));
  return {objects:rp.project.objects.length,withAsset:rp.project.objects.filter(o=>o.assetId).length,groups:g.length,states:st,
    pending:s.pendingAssets.size,assetErrors:[...s.assetErrors.values()].slice(0,5),assetErrorCount:s.assetErrors.size,
    modelAssets:models.length,modelsWithUrl:models.filter(a=>a.url).length,modelsWithData:models.filter(a=>a.data).length,
    modelIds:models.map(a=>a.id)}}"""
GPU = """()=>{const gl=window.roomPlan.scene.renderer.getContext(),e=gl.getExtension('WEBGL_debug_renderer_info');
  return {renderer:e?gl.getParameter(e.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),vendor:e?gl.getParameter(e.UNMASKED_VENDOR_WEBGL):gl.getParameter(gl.VENDOR),
    shadows:window.roomPlan.scene.renderer.shadowMap.enabled,pixelRatio:window.roomPlan.scene.renderer.getPixelRatio()}}"""
VIDEO = "()=>{const v=document.querySelector('#video-panel video');return v?{t:v.currentTime,paused:v.paused,duration:v.duration,src:v.currentSrc,ready:v.readyState}:null}"
# --- tests/perf_scene.py (dj83sua) ---
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
FRAMES = """()=>{const s=window.roomPlan.scene,gl=s.renderer.getContext(),px=new Uint8Array(4),c=s.controls.target,r=s.camera.position.clone().sub(c),t=[];
  const info=s.renderer.info;info.autoReset=false;let calls=0,tris=0;
  for(let i=0;i<31;i++){const a=i*.02;s.camera.position.copy(c).add(r.clone().applyAxisAngle(s.camera.up,a));s.camera.lookAt(c);info.reset();
    const t0=performance.now();s.renderFrame();gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);if(i)t.push(performance.now()-t0);calls=info.render.calls;tris=info.render.triangles}
  info.autoReset=true;s.camera.position.copy(c).add(r);s.camera.lookAt(c);s.dirty=true;t.sort((a,b)=>a-b);
  return {frameMed:+t[t.length>>1].toFixed(1),frameP90:+t[Math.floor(t.length*.9)].toFixed(1),calls,triangles:tris}}"""
PICK = """pts=>{const s=window.roomPlan.scene,t=[];let hits=0;for(const [x,y] of pts){const t0=performance.now();const h=s.pick({clientX:x,clientY:y});t.push(performance.now()-t0);if(h)hits++}
  t.sort((a,b)=>a-b);return {pickMed:+t[t.length>>1].toFixed(2),pickMax:+t[t.length-1].toFixed(2),hits}}"""
RECORD = """()=>{const s=window.roomPlan.scene,log=window.__perf=[];for(const type of ['pointermove','pointerup']){
  addEventListener(type,e=>{if(e.target===s.renderer.domElement)window.__t0=performance.now()},true);
  addEventListener(type,e=>{if(e.target===s.renderer.domElement)log.push([type,performance.now()-window.__t0])},false)}}"""
TIMED = "sel=>{const t0=performance.now();document.querySelector(sel).click();return performance.now()-t0}"
# several levels (fac-building): the object's group in the scene is shifted by its level's elevation — project its world box, not position
PROJ_OBJ = """([id,h])=>{const s=window.roomPlan.scene,g=s.furniture.children.find(c=>c.userData.objectId===id);if(!g||!g.visible)return null;
  const w=g.getWorldPosition(s.camera.position.clone());w.y+=h;const v=w.project(s.activeCamera),r=s.renderer.domElement.getBoundingClientRect();
  return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
LEVELS = "()=>{const p=window.roomPlan.project;return {levels:(p.levels||[]).map(l=>({id:l.id,name:l.name})),switch:[...document.querySelectorAll('#level-switch button')].map(b=>[b.dataset.level,b.textContent,b.classList.contains('active')]),recordSelect:(()=>{const s=document.querySelector('#record-select');return s?{options:s.options.length,groups:[...s.querySelectorAll('optgroup')].map(g=>[g.label,g.children.length]),value:s.value}:null})(),recordings:(p.recordings||[]).length}}"
LEVEL_CLICK = "k=>{const b=document.querySelector(`#level-switch button[data-level=\"${k}\"]`);if(!b)return false;b.click();return true}"
VISIBLE = "()=>window.roomPlan.scene.furniture.children.filter(c=>c.userData.objectId&&c.visible).length"
CAMVIEW = "([src,cam])=>{const v=document.querySelector('#video-panel video'),c=window.roomPlan.camview;return {video:!!v&&v.readyState>=3&&!v.seeking&&decodeURIComponent(v.currentSrc||'').includes(src),camview:!!c&&!!c.track&&c.track.source===cam&&!c.stale}}"
TWO = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"


def main():
    url, slug, out = sys.argv[1], sys.argv[2], sys.argv[3]; shots = sys.argv[4] if len(sys.argv) > 4 else None
    if shots: os.makedirs(shots, exist_ok=True)
    origin = '{0.scheme}://{0.netloc}'.format(urlsplit(url))
    R = {'slug': slug, 'platform': platform.system(), 'args': ARGS, 'errors': []}
    reqs, foreign, bad, console, page_errors, answers = [], [], [], [], [], {}

    def save():
        with open(out, 'w') as f: json.dump(R, f, ensure_ascii=False, indent=1)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            page.on('pageerror', lambda e: page_errors.append(str(e)[:300]))
            page.on('console', lambda m: console.append(m.text[:300]) if m.type == 'error' else None)
            page.on('response', lambda r: bad.append(f'{r.status} {r.url[:200]}') if r.status >= 400 else None)

            def on_request(rq):
                u = rq.url
                if u.startswith(('data:', 'blob:')): return
                if not u.startswith(origin + '/'): foreign.append(u[:200]); return
                m = re.fullmatch(r'/api/projects/[^/]+/(?:source/)?asset/(.+)', urlsplit(u).path)
                if m: reqs.append(unquote(m[1]))
            page.on('request', on_request)
            page.on('response', lambda r: answers.setdefault(urlsplit(r.url).path, time.time()))
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=120000)
            t_click = time.time(); page.click(f'[data-open="demo-{slug}"]')
            # the replay: its acts to the end (not skipped)
            acts, first, last, t_replay0 = set(), None, None, None
            deadline = time.time() + 900
            while time.time() < deadline:
                s = page.evaluate(RSTATE)
                if s is not None:
                    if t_replay0 is None: t_replay0 = time.time()
                    acts.add(s.get('act')); last = s; first = first or s
                elif t_replay0 is not None or page.evaluate(LOADED): break
                page.wait_for_timeout(100)
            t_replay1 = time.time()
            R['replay'] = {'started': t_replay0 is not None, 'acts': sorted(a for a in acts if a is not None), 'last': last,
                           'sec': round(t_replay1 - t_replay0, 2) if t_replay0 else None}
            page.wait_for_function(LOADED, timeout=600000, polling=200)
            page.wait_for_function(ASSETS, timeout=900000, polling=200); t_models = time.time()
            p_path = f'/api/projects/demo-{slug}'
            R['times'] = {'clickToProjectMs': round((answers[p_path] - t_click) * 1000) if p_path in answers else None,
                          'clickToAllModelsMs': round((t_models - t_click) * 1000), 'replaySec': R['replay']['sec']}
            page.mouse.move(5, 5); page.evaluate(TWO); page.wait_for_timeout(1500)
            R['scene'] = page.evaluate(SCENE); R['gpu'] = page.evaluate(GPU)
            if shots: page.screenshot(path=os.path.join(shots, '3d.png'))
            # the video plays
            v1 = page.evaluate(VIDEO); page.wait_for_timeout(2000); v2 = page.evaluate(VIDEO)
            R['video'] = {'before': v1, 'after': v2, 'autoplay': bool(v1 and v2 and v2['t'] > v1['t'] + .5 and not v2['paused'])}
            if not R['video']['autoplay'] and v2:
                page.evaluate("()=>document.querySelector('#video-panel video').play()"); v3 = page.evaluate(VIDEO); page.wait_for_timeout(2000); v4 = page.evaluate(VIDEO)
                R['video'].update(afterPlay=[v3, v4])
            vv = R['video'].get('afterPlay', [v1, v2])
            R['video']['advances'] = bool(vv[0] and vv[1] and vv[1]['t'] > vv[0]['t'] + .5)
            L = page.evaluate(LEVELS); R['levels'] = L; multi = len(L['levels']) > 1; level2 = L['levels'][1]['id'] if multi else None
            if multi:  # the switch «1 | 2 | Все»: a frame of each view, the plan of each level, a record of another level
                views = {}
                for k, tag in [('all', 'all')] + [(str(i), f'level{i + 1}') for i in range(len(L['levels']))]:
                    t0 = time.time(); page.evaluate(LEVEL_CLICK, k); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)
                    views[tag] = {'switchMs': round((time.time() - t0) * 1000), 'visible': page.evaluate(VISIBLE), **page.evaluate(FRAMES)}
                R['views'] = views
                page.evaluate(LEVEL_CLICK, 'all'); page.evaluate(TWO)
                page.evaluate(TIMED, '#view-2d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)
                for i in range(len(L['levels'])):
                    page.evaluate(LEVEL_CLICK, str(i)); page.evaluate(TWO); page.wait_for_timeout(1200)
                    if shots: page.screenshot(path=os.path.join(shots, f'plan_level{i + 1}.png'))
                page.evaluate(TIMED, '#view-3d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)
                # a record of another level: the time until its video can play and the «model from the camera» shows its track
                recs = page.evaluate("()=>window.roomPlan.project.recordings.map(r=>({id:r.id,level:r.level,file:r.video&&r.video.file,cam:r.cameraTrack&&r.cameraTrack.source}))")
                cur = page.evaluate("()=>document.querySelector('#record-select')?.value")
                cl = next((r['level'] for r in recs if r['id'] == cur), None); other = next((r for r in recs if r['level'] != cl and r['file']), None)
                if other:
                    page.evaluate(LEVEL_CLICK, str([l['id'] for l in L['levels']].index(cl)) if cl in [l['id'] for l in L['levels']] else '0'); page.evaluate(TWO)
                    t0 = time.time(); page.evaluate("id=>{const s=document.querySelector('#record-select');s.value=id;s.dispatchEvent(new Event('change',{bubbles:true}))}", other['id'])
                    tv = tc = None; deadline = time.time() + 120
                    while time.time() < deadline and (tv is None or tc is None):
                        st = page.evaluate(CAMVIEW, [other['file'], other['cam']]); now = round((time.time() - t0) * 1000)
                        if st['video'] and tv is None: tv = now
                        if st['camview'] and tc is None: tc = now
                        page.wait_for_timeout(50)
                    R['recordSwitch'] = {'from': cur, 'fromLevel': cl, 'to': other['id'], 'toLevel': other['level'], 'videoReadyMs': tv, 'camviewReadyMs': tc,
                                         'levelShown': page.evaluate("()=>[...document.querySelectorAll('#level-switch button.active')].map(b=>b.textContent)")}
                page.evaluate(LEVEL_CLICK, '1'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)  # level 2 for the drag
            # speed (tests/perf_scene.py's measure); several levels: on level 2, the point from the object's group in the scene
            perf = page.evaluate(FRAMES)
            objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)'); on = []
            for o in sorted((o for o in objs if o.get('mount', 'floor') == 'floor' and not o.get('supportId') and (not multi or o.get('level') == level2)), key=lambda o: -o['size'][0] * o['size'][2]):
                pt = page.evaluate(PROJ_OBJ, [o['id'], o['size'][1] * .8]) if multi else page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .8, o['position'][2]])
                if not pt: continue
                pt = [round(pt[0]), round(pt[1])]
                if page.evaluate(FREE, pt): on.append((pt, o))
                if len(on) >= 10: break
            perf.update(page.evaluate(PICK, [pt for pt, _ in on])); perf['pickPoints'] = len(on)
            POS = "()=>window.roomPlan.project.objects.map(o=>[o.id,o.position.join()])"
            if on:
                pt, o = on[0]; perf['dragObject'] = o['id']; perf['dragLevel'] = o.get('level')
                pt = page.evaluate(PROJ_OBJ, [o['id'], o['size'][1] * .8]) if multi else page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .8, o['position'][2]]); pt = [round(pt[0]), round(pt[1])]  # the layout of now
                before = page.evaluate(POS); page.evaluate(RECORD); page.evaluate('()=>{window.__perf.length=0}')
                page.mouse.move(*pt); page.mouse.down(); page.evaluate(TWO)
                for i in range(1, 11): page.mouse.move(pt[0] + 4 * i, pt[1]); page.evaluate(TWO)
                page.mouse.up(); page.evaluate(TWO); page.wait_for_timeout(300)
                log = page.evaluate('()=>window.__perf.splice(0)'); mv = sorted(t for k, t in log if k == 'pointermove'); up = [t for k, t in log if k == 'pointerup']
                perf['moveMed'] = round(mv[len(mv) // 2], 2) if mv else None; perf['releaseMs'] = round(up[-1], 2) if up else None
                after = page.evaluate(POS); perf['dragMovedIds'] = [a[0] for a, b in zip(after, before) if a != b]; perf['dragMoved'] = len(perf['dragMovedIds']) == 1
                perf['undoMs'] = round(page.evaluate(TIMED, '#undo'), 1); page.evaluate(TWO)
                perf['undoRestored'] = page.evaluate(POS) == before
                pt = page.evaluate(PROJ_OBJ, [o['id'], o['size'][1] * .8]) if multi else page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .8, o['position'][2]]); pt = [round(pt[0]), round(pt[1])]
                t0 = time.time(); page.mouse.click(*pt); page.wait_for_function("()=>document.querySelector('.inspector').classList.contains('has-selection')", timeout=60000)
                perf['selectMs'] = round((time.time() - t0) * 1000)
                if page.evaluate("()=>!document.querySelector('.workspace').classList.contains('inspector-closed')"): page.click('#inspector-toggle'); page.evaluate(TWO)
                t0 = time.time(); page.click('#inspector-toggle'); page.wait_for_function("()=>!document.querySelector('.workspace').classList.contains('inspector-closed')&&!!document.querySelector('#selection-panel').textContent.trim()", timeout=60000)
                page.evaluate(TWO); perf['paramsOpenMs'] = round((time.time() - t0) * 1000)
            t0 = time.time(); t2 = page.evaluate(TIMED, '#view-2d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200); w2 = time.time() - t0
            page.wait_for_timeout(800)
            if shots: page.screenshot(path=os.path.join(shots, 'plan.png'))
            t0 = time.time(); t3 = page.evaluate(TIMED, '#view-3d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200); w3 = time.time() - t0
            perf.update(to2dMs=round(t2, 1), to3dMs=round(t3, 1), to2dWallMs=round(w2 * 1000), to3dWallMs=round(w3 * 1000))
            perf['heapMB'] = page.evaluate("()=>performance.memory?Math.round(performance.memory.usedJSHeapSize/1048576):null")
            R['perf'] = perf
            R['afterEdits'] = page.evaluate(SCENE)
            # the video in the middle, the «model from the camera» beside it
            mid = page.evaluate("()=>{const v=document.querySelector('#video-panel video');if(!v||!isFinite(v.duration))return null;v.pause();v.currentTime=v.duration/2;return v.currentTime}")
            page.wait_for_timeout(2500); R['video']['mid'] = mid
            if shots: page.screenshot(path=os.path.join(shots, 'camview_mid.png'))
        except Exception as e:
            R['errors'].append(f'{type(e).__name__}: {str(e)[:500]}')
        finally:
            R['requests'] = {'assets': len(reqs), 'uniqueAssets': len(set(reqs)), 'assetIds': sorted(set(reqs)), 'foreign': foreign[:20], 'foreignCount': len(foreign)}
            R['console'] = console[:20]; R['consoleCount'] = len(console); R['pageErrors'] = page_errors[:20]; R['http4xx'] = bad[:20]
            browser.close(); save()
    print('BIG FLOOR UI DONE' if not R['errors'] else 'BIG FLOOR UI ERROR: ' + R['errors'][0])


if __name__ == '__main__':
    main()
