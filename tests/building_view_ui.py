#!/usr/bin/env python3
"""The view of a big project (the whole building) in headless Chrome, what node could not check (the camera of 776e94f / 596f77f):
  building_view_ui.py URL SLUG OUT_JSON SHOTS_DIR
For each window (1600×1000, 1280×720), a fresh page: right after the opening, before any action — «Все»; then «1 этаж» and «2 этаж», each
after the crosshair «вписать вид» (#reset-camera): the worst |NDC| of the corners of the box of the shown levels (architecture + furniture,
visible meshes, world space) and a shot. In 1600×1000 also: a frame at rest «Все» (median/p90 of 30, the camera still); the wheel out to the
stop — the building's share of the window and a shot; a pan of the target to three places inside the building's box, 10–15 m apart — the frame while it moves (median/p90)
and a close shot at each place (the shadows under the furniture). Without levels: «Все» only. Numbers to OUT_JSON; no thresholds."""
import json, os, platform, sys, time
from playwright.sync_api import sync_playwright

GL_SOFT = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader']
ARGS = ['--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required', '--mute-audio', '--ignore-gpu-blocklist'] + ([] if platform.system() == 'Darwin' else GL_SOFT)
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
TWO = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"
BOX = """()=>{const s=window.roomPlan.scene,V=s.camera.position.constructor,mn=new V(1e9,1e9,1e9),mx=new V(-1e9,-1e9,-1e9),p=new V();
  for(const g of [s.architecture,s.furniture]){if(!g||!g.visible)continue;g.updateWorldMatrix(true,true);
    g.traverseVisible(o=>{if(!o.isMesh||!o.geometry)return;const G=o.geometry;if(!G.boundingBox)G.computeBoundingBox();const b=G.boundingBox;if(!b||!isFinite(b.min.x))return;
      for(let i=0;i<8;i++){p.set(i&1?b.max.x:b.min.x,i&2?b.max.y:b.min.y,i&4?b.max.z:b.min.z).applyMatrix4(o.matrixWorld);mn.min(p);mx.max(p)}})}
  let w=0;const xs=[],ys=[];for(let i=0;i<8;i++){p.set(i&1?mx.x:mn.x,i&2?mx.y:mn.y,i&4?mx.z:mn.z).project(s.activeCamera);w=Math.max(w,Math.abs(p.x),Math.abs(p.y));xs.push(p.x);ys.push(p.y)}
  const r=s.renderer.domElement.getBoundingClientRect(),f=v=>+v.toFixed(3);
  return {worstNdc:f(w),box:[mn.toArray().map(f),mx.toArray().map(f)],shareW:f((Math.max(...xs)-Math.min(...xs))/2),shareH:f((Math.max(...ys)-Math.min(...ys))/2),canvas:[r.width,r.height],
    cam:{pos:s.camera.position.toArray().map(f),target:s.controls.target.toArray().map(f),dist:f(s.camera.position.distanceTo(s.controls.target)),maxDistance:s.controls.maxDistance,far:s.camera.far}}}"""
REST = """()=>{const s=window.roomPlan.scene,gl=s.renderer.getContext(),px=new Uint8Array(4),t=[];
  for(let i=0;i<31;i++){const t0=performance.now();s.renderFrame();gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);if(i)t.push(performance.now()-t0)}
  t.sort((a,b)=>a-b);return {frameMed:+t[t.length>>1].toFixed(1),frameP90:+t[Math.floor(t.length*.9)].toFixed(1)}}"""
PAN = """([tx,tz])=>{const s=window.roomPlan.scene,gl=s.renderer.getContext(),px=new Uint8Array(4),t=[],n=30,dx=tx-s.controls.target.x,dz=tz-s.controls.target.z;
  for(let i=0;i<n;i++){s.controls.target.x+=dx/n;s.controls.target.z+=dz/n;s.camera.position.x+=dx/n;s.camera.position.z+=dz/n;s.camera.lookAt(s.controls.target);s.dirty=true;
    const t0=performance.now();s.renderFrame();gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);t.push(performance.now()-t0)}
  t.sort((a,b)=>a-b);return {frameMed:+t[t.length>>1].toFixed(1),frameP90:+t[Math.floor(t.length*.9)].toFixed(1),target:s.controls.target.toArray().map(v=>+v.toFixed(2))}}"""
CLOSE = """d=>{const s=window.roomPlan.scene,v=s.camera.position.clone().sub(s.controls.target).setLength(d);s.camera.position.copy(s.controls.target).add(v);s.camera.lookAt(s.controls.target);s.controls.update();s.dirty=true;return +s.camera.position.distanceTo(s.controls.target).toFixed(2)}"""
LEVEL = "k=>{const b=document.querySelector(`#level-switch button[data-level=\"${k}\"]`);if(!b)return false;b.click();return true}"


def main():
    url, slug, out, shots = sys.argv[1:5]; os.makedirs(shots, exist_ok=True)
    R = {'slug': slug, 'platform': platform.system(), 'windows': {}, 'errors': []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            for W, H in [(1600, 1000), (1280, 720)]:
                tag = f'{W}x{H}'; page = browser.new_page(viewport={'width': W, 'height': H}); errs = []; page.on('pageerror', lambda e: errs.append(str(e)[:200]))
                page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=120000); page.click(f'[data-open="demo-{slug}"]')
                page.wait_for_function(f"()=>({LOADED})()||!!window.roomPlan?.replay", timeout=300000)
                if page.evaluate('()=>!!window.roomPlan.replay'): page.keyboard.press('Escape')
                page.wait_for_function(LOADED, timeout=300000); page.wait_for_function(ASSETS, timeout=900000, polling=300); page.evaluate(TWO); page.wait_for_timeout(1500)
                X = {'all_open': page.evaluate(BOX)}; page.mouse.move(2, 2); page.screenshot(path=os.path.join(shots, f'{tag}_all_open.png'))
                levels = page.evaluate("()=>(window.roomPlan.project.levels||[]).length")
                if levels > 1:
                    for i in range(levels):
                        page.evaluate(LEVEL, str(i)); page.evaluate(TWO); page.click('#reset-camera'); page.evaluate(TWO); page.wait_for_timeout(1500)
                        X[f'level{i + 1}_fit'] = page.evaluate(BOX); page.screenshot(path=os.path.join(shots, f'{tag}_level{i + 1}_fit.png'))
                    page.evaluate(LEVEL, 'all'); page.evaluate(TWO)
                page.click('#reset-camera'); page.evaluate(TWO); page.wait_for_timeout(1500)  # «вписать вид» on «Все» (any project)
                X['all_fit'] = page.evaluate(BOX); page.mouse.move(2, 2); page.screenshot(path=os.path.join(shots, f'{tag}_all_fit.png'))
                if W == 1600:
                    X['restAll'] = page.evaluate(REST)
                    # the wheel out to the stop: the building's share of the window
                    box = page.evaluate("()=>{const r=window.roomPlan.scene.renderer.domElement.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}")
                    page.mouse.move(*box); last = None
                    for k in range(80):
                        page.mouse.wheel(0, 600); page.wait_for_timeout(120)
                        d = page.evaluate("()=>window.roomPlan.scene.camera.position.distanceTo(window.roomPlan.scene.controls.target)")
                        if last is not None and abs(d - last) < 1e-3 and k > 5: break
                        last = d
                    page.wait_for_timeout(1200); page.mouse.move(2, 2); X['zoomOut'] = {'wheelSteps': k + 1, **page.evaluate(BOX)}
                    page.screenshot(path=os.path.join(shots, f'{tag}_zoom_out.png'))
                    # back to the fit view, then pan by 10–15 m to three places: the frame while the target moves, a close shot at each place
                    page.click('#reset-camera'); page.evaluate(TWO); page.wait_for_timeout(1200)
                    pans = []
                    bx = X.get('all_fit', X['all_open'])['box']; cx, cz = (bx[0][0] + bx[1][0]) / 2, (bx[0][2] + bx[1][2]) / 2; hx = (bx[1][0] - bx[0][0]) / 2
                    # three places inside the building's box, 10–15 m apart (a floor of ~50 m: a quarter to the left, the middle, a quarter to the right)
                    places = [(round(cx - min(14, hx * .55), 1), round(cz - 1, 1)), (round(cx, 1), round(cz + 2, 1)), (round(cx + min(14, hx * .55), 1), round(cz - 2, 1))]
                    for n, (dx, dz) in enumerate(places):
                        p = page.evaluate(PAN, [dx, dz]); page.evaluate(TWO); page.wait_for_timeout(600)
                        p['restAfter'] = page.evaluate(REST)
                        # the close shot on one level (the upper one would cover the furniture below): «1 этаж», 16 m from the target
                        if levels > 1: page.evaluate(LEVEL, '0'); page.evaluate(TWO)
                        dist0 = page.evaluate("()=>window.roomPlan.scene.camera.position.distanceTo(window.roomPlan.scene.controls.target)")
                        p['closeDist'] = page.evaluate(CLOSE, 16); page.evaluate(TWO); page.wait_for_timeout(1500); page.mouse.move(2, 2)
                        page.screenshot(path=os.path.join(shots, f'{tag}_pan{n + 1}_close.png')); p['restClose'] = page.evaluate(REST)
                        if levels > 1: page.evaluate(LEVEL, 'all'); page.evaluate(TWO)
                        page.evaluate(CLOSE, dist0); page.evaluate(TWO); page.wait_for_timeout(400); pans.append(p)
                    X['pan'] = pans
                X['pageErrors'] = errs; R['windows'][tag] = X; page.close()
        except Exception as e:
            R['errors'].append(f'{type(e).__name__}: {str(e)[:400]}')
        finally:
            browser.close(); open(out, 'w').write(json.dumps(R, ensure_ascii=False, indent=1))
    print('BUILDING VIEW DONE' if not R['errors'] else 'BUILDING VIEW ERROR: ' + R['errors'][0])


if __name__ == '__main__':
    main()
