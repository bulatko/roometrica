#!/usr/bin/env python3
"""Speed of the scene at a floor's scale (numbers, not a verdict): the demo SLUG as it is (control) and multiplied on the page into
COPIES copies of the flat on a grid (objects, walls, rooms, openings; the same models — the GLB cache shares them).

  perf_scene.py URL SLUG [COPIES=50] [SHOTS_DIR]

Prints «perf <tag>: {json}»: frame (renderFrame + a 1-pixel readPixels, median and p90 of 30 frames while the camera turns), draw calls
and triangles of a frame (renderer.info over all passes), pick (scene.pick, median of 10 points on objects and 10 beside), a drag move
(handler time, a real mouse, as perf_drag.py), 3D → plan → 3D (ms of the clicks), undo (ms), JS heap (performance.memory).
"""
import json, os, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required', '--enable-precise-memory-info']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
MULTIPLY = """n=>{const rp=window.roomPlan,p=rp.project,cols=10,step=10,base={objects:p.objects,walls:p.walls,rooms:p.rooms,openings:p.openings||[]};
  const out={objects:[],walls:[],rooms:[],openings:[]};
  for(let k=0;k<n;k++){const dx=(k%cols)*step,dz=Math.floor(k/cols)*step,sfx=k?'_'+k:'',wid=id=>id+sfx;
    for(const o of base.objects)out.objects.push({...structuredClone(o),id:wid(o.id),position:[o.position[0]+dx,o.position[1],o.position[2]+dz],...(o.supportId?{supportId:wid(o.supportId)}:{})});
    for(const w of base.walls)out.walls.push({...structuredClone(w),id:wid(w.id),a:[w.a[0]+dx,w.a[1]+dz],b:[w.b[0]+dx,w.b[1]+dz]});
    for(const r of base.rooms)out.rooms.push({...structuredClone(r),id:wid(r.id),polygon:r.polygon.map(q=>[q[0]+dx,q[1]+dz])});
    for(const o of base.openings)out.openings.push({...structuredClone(o),id:wid(o.id),wallId:wid(o.wallId),a:[o.a[0]+dx,o.a[1]+dz],b:[o.b[0]+dx,o.b[1]+dz]})}
  Object.assign(p,out);rp.scene.setProject(p,rp.catalog,{fit:true});return {objects:p.objects.length,walls:p.walls.length,rooms:p.rooms.length}}"""
FRAMES = """()=>{const s=window.roomPlan.scene,gl=s.renderer.getContext(),px=new Uint8Array(4),c=s.controls.target,r=s.camera.position.clone().sub(c),t=[];
  const info=s.renderer.info;info.autoReset=false;let calls=0,tris=0;
  for(let i=0;i<31;i++){const a=i*.02;s.camera.position.copy(c).add(r.clone().applyAxisAngle(s.camera.up,a));s.camera.lookAt(c);info.reset();
    const t0=performance.now();s.renderFrame();gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);if(i)t.push(performance.now()-t0);calls=info.render.calls;tris=info.render.triangles}
  info.autoReset=true;s.camera.position.copy(c).add(r);s.camera.lookAt(c);s.dirty=true;t.sort((a,b)=>a-b);
  return {frameMed:+t[t.length>>1].toFixed(1),frameP90:+t[Math.floor(t.length*.9)].toFixed(1),calls,triangles:tris}}"""
PICK = """pts=>{const s=window.roomPlan.scene,t=[];let hits=0;for(const [x,y] of pts){const t0=performance.now();const h=s.pick({clientX:x,clientY:y});t.push(performance.now()-t0);if(h)hits++}
  t.sort((a,b)=>a-b);return {pickMed:+t[t.length>>1].toFixed(2),pickMax:+t[t.length-1].toFixed(2),hits}}"""
RECORD = """()=>{const s=window.roomPlan.scene,log=window.__perf=[];for(const type of ['pointermove']){
  addEventListener(type,e=>{if(e.target===s.renderer.domElement)window.__t0=performance.now()},true);
  addEventListener(type,e=>{if(e.target===s.renderer.domElement)log.push(performance.now()-window.__t0)},false)}}"""
TIMED = "sel=>{const t0=performance.now();document.querySelector(sel).click();return performance.now()-t0}"
TWO = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"


def measure(page, tag, shots, shot_name):
    page.mouse.move(5, 5); page.evaluate(TWO); page.wait_for_timeout(800)
    if shots: page.screenshot(path=os.path.join(shots, shot_name))
    res = {'tag': tag}; res.update(page.evaluate(FRAMES))
    objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)'); on = []
    for o in sorted((o for o in objs if o.get('mount', 'floor') == 'floor' and not o.get('supportId')), key=lambda o: -o['size'][0] * o['size'][2]):
        p = page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .8, o['position'][2]]); p = [round(p[0]), round(p[1])]
        if page.evaluate(FREE, p): on.append((p, o))
        if len(on) >= 10: break
    box = page.evaluate("()=>{const r=window.roomPlan.scene.renderer.domElement.getBoundingClientRect();return [r.left,r.top,r.width,r.height]}")
    beside = [[round(box[0] + box[2] * (.05 + .09 * k)), round(box[1] + box[3] * .95)] for k in range(10)]
    res.update(page.evaluate(PICK, [p for p, _ in on] + beside))
    # a drag of the largest free floor object (10 moves of 4 px), then its undo
    if on:
        pt = on[0][0]; page.evaluate(RECORD); page.evaluate('()=>{window.__perf.length=0}')
        page.mouse.move(*pt); page.mouse.down(); page.evaluate(TWO)
        for i in range(1, 11): page.mouse.move(pt[0] + 4 * i, pt[1]); page.evaluate(TWO)
        page.mouse.up(); page.evaluate(TWO); page.wait_for_timeout(300)
        mv = sorted(page.evaluate('()=>window.__perf.splice(0)')); res['moveMed'] = round(mv[len(mv) // 2], 2) if mv else None
        res['undo'] = round(page.evaluate(TIMED, '#undo'), 1); page.evaluate(TWO)
    t2 = page.evaluate(TIMED, '#view-2d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)
    t3 = page.evaluate(TIMED, '#view-3d'); page.evaluate(TWO); page.wait_for_function(ASSETS, timeout=300000, polling=200)
    res['to2d'] = round(t2, 1); res['to3d'] = round(t3, 1)
    res['heapMB'] = page.evaluate("()=>performance.memory?Math.round(performance.memory.usedJSHeapSize/1048576):null")
    print(f'perf {tag}: ' + json.dumps(res, ensure_ascii=False), flush=True)


def main():
    url, slug = sys.argv[1], sys.argv[2]; copies = int(sys.argv[3]) if len(sys.argv) > 3 else 50; shots = sys.argv[4] if len(sys.argv) > 4 else None
    if shots: os.makedirs(shots, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            page.goto(f'{url}?project=demo-{slug}', wait_until='domcontentloaded')
            page.wait_for_function(f"()=>({LOADED})()||!!window.roomPlan?.replay", timeout=120000)
            if page.evaluate('()=>!!window.roomPlan.replay'): page.keyboard.press('Escape')
            page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
            measure(page, f'control {slug} (22 objects)', shots, 'control.png')
            size = page.evaluate(MULTIPLY, copies); page.wait_for_function(ASSETS, timeout=600000, polling=500); page.wait_for_timeout(1500)
            measure(page, f'synthetic ×{copies} ({size["objects"]} objects, {size["walls"]} walls)', shots, 'synthetic.png')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
