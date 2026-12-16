#!/usr/bin/env python3
"""Lag of selecting and dragging an object (Bulat 17.11 «лаг при выборе и движении объекта»): numbers, not a verdict.

  perf_drag.py URL SLUG TAG

A real mouse (Playwright) on the demo SLUG in 3D: a click on the largest floor object (press, 300 ms, release, no move), then a drag
of it in 10 steps of 4 px. In the page: the time of the pointer handlers (a capture listener on window before, a bubble listener on
window after the canvas's own) and the time of every renderFrame after each event. Prints one line «perf TAG …» per measure.
"""
import json, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
PROJ = """p=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(...p).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
FREE = "([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
RECORD = """()=>{const s=window.roomPlan.scene,log=window.__perf=[],orig=s.renderFrame.bind(s);let cur=null;
  s.renderFrame=()=>{const t=performance.now();orig();log.push({type:'frame',ms:performance.now()-t,after:cur})};
  for(const type of ['pointerdown','pointermove','pointerup']){
    addEventListener(type,e=>{if(e.target===s.renderer.domElement){cur=type;window.__t0=performance.now()}},true);
    addEventListener(type,e=>{if(e.target===s.renderer.domElement)log.push({type,ms:performance.now()-window.__t0})},false)}}"""
TWO_FRAMES = "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"


def main():
    url, slug, tag = sys.argv[1], sys.argv[2], sys.argv[3]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=__import__('os').environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.click(f'[data-open="demo-{slug}"]'); page.wait_for_timeout(1500); page.keyboard.press('Escape')
            page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
            page.mouse.move(5, 5); page.wait_for_timeout(1500)
            objs = page.evaluate('()=>structuredClone(window.roomPlan.project.objects)'); pt = None
            for o in sorted((o for o in objs if o.get('mount', 'floor') == 'floor' and not o.get('supportId')), key=lambda o: -o['size'][0] * o['size'][2]):
                p = page.evaluate(PROJ, [o['position'][0], o['position'][1] + o['size'][1] * .9, o['position'][2]]); p = [round(p[0]), round(p[1])]
                if page.evaluate(FREE, p): pt = p; name = o['name']; break
            if not pt: print(f'perf {tag}: no free floor object on the canvas'); sys.exit(1)
            info = page.evaluate("()=>({points:window.roomPlan.project.pointCloud?.length||0,objects:window.roomPlan.project.objects.length,cloud:window.roomPlan.scene.cloud.visible,shadows:window.roomPlan.scene.renderer.shadowMap.enabled})")
            page.evaluate(RECORD)
            # a click: press, wait, release — no move
            page.mouse.move(*pt); page.evaluate(TWO_FRAMES); page.evaluate('()=>{window.__perf.length=0}')
            page.mouse.down(); page.evaluate(TWO_FRAMES); page.wait_for_timeout(300); page.mouse.up(); page.evaluate(TWO_FRAMES); page.wait_for_timeout(300)
            click = page.evaluate('()=>window.__perf.splice(0)')
            # a drag: press, 10 moves of 4 px (two frames after each), release
            page.mouse.down(); page.evaluate(TWO_FRAMES)
            for i in range(1, 11): page.mouse.move(pt[0] + 4 * i, pt[1]); page.evaluate(TWO_FRAMES)
            page.mouse.up(); page.evaluate(TWO_FRAMES); page.wait_for_timeout(300)
            drag = page.evaluate('()=>window.__perf.splice(0)')
            def stat(log, typ):
                h = [e['ms'] for e in log if e['type'] == typ]; f = [e['ms'] for e in log if e['type'] == 'frame' and e['after'] == typ]
                med = lambda v: sorted(v)[len(v) // 2] if v else 0
                return {'n': len(h), 'handler': round(med(h), 2), 'handler_max': round(max(h or [0]), 2), 'frames': len(f), 'frame': round(med(f), 2), 'frame_max': round(max(f or [0]), 2)}
            res = {'object': name, 'scene': info, 'click_down': stat(click, 'pointerdown'), 'click_up': stat(click, 'pointerup'),
                   'drag_move': stat(drag, 'pointermove'), 'drag_up': stat(drag, 'pointerup')}
            print(f'perf {tag}: ' + json.dumps(res, ensure_ascii=False))
        finally:
            browser.close()


if __name__ == '__main__':
    main()
