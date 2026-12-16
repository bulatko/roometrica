"""Chrome measurement of GLB shading: mean brightness and share of near-black pixels of a model, over four views.
Runs under the system python (playwright). Usage: demo_shade_ui.py <url> [screenshot prefix]. Exit 1 when a model fails."""
import io
import os
import sys
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

MODELS=[('self',16),('real',13)]  # CAD idx: 16 is the self-made box with mixed winding, 13 a real cabinet with the defect
MIN_MEAN=90;MAX_BLACK=.03;MIN_PIXELS=2000;MIN_VIEWS=2
AZIMUTHS=(.6,2.2,3.8,5.4)
ARGS=['--use-angle=swiftshader','--use-gl=angle','--enable-webgl','--ignore-gpu-blocklist','--enable-unsafe-swiftshader','--no-sandbox','--no-proxy-server']
READY="""()=>{if(!window.roomPlan||!window.roomPlan.project||!window.roomPlan.scene.furniture)return false;const s=window.roomPlan.scene,p=window.roomPlan.project;const want=p.objects.filter(o=>o.assetId).map(o=>o.id);const got=s.furniture.children.filter(g=>want.includes(g.userData.objectId));return want.length>0&&got.length===want.length&&got.every(g=>g.userData.assetState==='ready')}"""
AIM="""([idx,az])=>{const s=window.roomPlan.scene,o=window.roomPlan.project.objects.find(o=>o.cad&&o.cad.idx===idx),g=s.furniture.children.find(x=>x.userData.objectId===o.id),b=g.position.clone();b.y+=o.size[1]/2;const d=4,el=.35;s.camera.position.set(b.x+d*Math.cos(az)*Math.cos(el),b.y+d*Math.sin(el),b.z+d*Math.sin(az)*Math.cos(el));s.controls.target.copy(b);s.controls.update();s.renderer.shadowMap.needsUpdate=true;s.dirty=true}"""
SHOW="""([idx,on])=>{const s=window.roomPlan.scene,o=window.roomPlan.project.objects.find(o=>o.cad&&o.cad.idx===idx);s.furniture.children.find(x=>x.userData.objectId===o.id).visible=on;s.renderer.shadowMap.needsUpdate=true;s.dirty=true}"""

def frame(page):
    page.wait_for_timeout(1500)
    return np.array(Image.open(io.BytesIO(page.locator('#scene canvas').first.screenshot())).convert('RGB')).astype(int)

failed=False
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
    try:
        page=browser.new_page(viewport={'width':1000,'height':800})
        page.goto(sys.argv[1],wait_until='domcontentloaded');page.wait_for_selector('#projects-screen:not([hidden]) [data-open]',timeout=60000);page.click('#projects-screen [data-open] >> nth=0');page.wait_for_function(READY,timeout=120000)  # the first screen lists projects; the default demo comes first
        page.add_style_tag(content='#video-panel,.scene-top,.scene-bottom,.project-stats,#toast{display:none!important}')
        for label,idx in MODELS:
            worst_mean,worst_black,views,worst_shot=1e9,-1.,0,None
            for az in AZIMUTHS:
                page.evaluate(AIM,[idx,az]);shown=frame(page)
                page.evaluate(SHOW,[idx,False]);hidden=frame(page);page.evaluate(SHOW,[idx,True])
                mask=np.abs(shown-hidden).max(2)>10
                if mask.sum()<MIN_PIXELS: continue
                lum=(.2126*shown[:,:,0]+.7152*shown[:,:,1]+.0722*shown[:,:,2])[mask]
                views+=1;worst_mean=min(worst_mean,float(lum.mean()));black=float((lum<25).mean())
                if black>worst_black: worst_black,worst_shot=black,shown
            ok=views>=MIN_VIEWS and worst_mean>=MIN_MEAN and worst_black<=MAX_BLACK
            failed=failed or not ok
            print(f'SHADE {label} {"OK" if ok else "FAIL"}: idx={idx} views={views} worst_mean={worst_mean:.1f} worst_black={worst_black:.3f}')
            if len(sys.argv)>2 and worst_shot is not None: Image.fromarray(worst_shot.astype('uint8')).save(f'{sys.argv[2]}_{label}.png')
    finally: browser.close()
sys.exit(1 if failed else 0)
