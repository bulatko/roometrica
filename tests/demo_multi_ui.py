"""Chrome check of two installed demos (switched on the projects screen) and the video panel without an examples list; runs under the system python (playwright). Usage: demo_multi_ui.py <url with 2 projects> <url with 1 project>"""
import os
import sys
from playwright.sync_api import sync_playwright

READY="""()=>{const s=window.roomPlan.scene,p=window.roomPlan.project;const want=p.objects.filter(o=>o.assetId).map(o=>o.id);const got=s.furniture.children.filter(g=>want.includes(g.userData.objectId));return want.length>0&&got.length===want.length&&got.every(g=>g.userData.assetState==='ready')}"""
STATE="""()=>({name:window.roomPlan.project.name,title:document.querySelector('#project-name').value,src:document.querySelector('#video-panel video').getAttribute('src'),models:window.roomPlan.project.objects.filter(o=>o.assetId).length,errors:[...window.roomPlan.scene.assetErrors.values()],text:document.querySelector('#video-panel').innerText})"""
ARGS=['--use-angle=swiftshader','--use-gl=angle','--enable-webgl','--ignore-gpu-blocklist','--enable-unsafe-swiftshader','--no-sandbox','--no-proxy-server']

def fail(msg):
    print('UI FAIL:',msg);sys.exit(1)

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
    try:
        page=browser.new_page(viewport={'width':1400,'height':850})
        page.goto(sys.argv[1],wait_until='domcontentloaded');page.wait_for_selector('#projects-screen:not([hidden]) [data-open]',timeout=60000);page.click('#projects-screen [data-open] >> nth=0')  # the first screen lists projects; the default demo comes first
        page.wait_for_function("window.roomPlan&&window.roomPlan.project&&!document.querySelector('#video-panel').hidden",timeout=120000)
        page.wait_for_function(READY,timeout=120000)
        if page.locator('#video-panel-projects, #video-panel [data-demo-slug]').count(): fail('в окне видео остался список примеров')
        before=page.evaluate(STATE)
        if before['errors']: fail(f'ошибки ассетов: {before["errors"]}')
        page.click('#projects-link');page.wait_for_selector('#projects-screen:not([hidden]) [data-open]',timeout=60000)  # projects are switched on the projects screen
        names=['Квартира Первая','Квартира Вторая'];other=next(i for i,n in enumerate(names) if n!=before['name'])
        page.locator('#projects-screen article',has_text=names[other]).locator('[data-open]').first.click()
        page.wait_for_function("name=>window.roomPlan?.project?.name===name",arg=names[other],timeout=120000)
        page.wait_for_function(READY,timeout=120000)
        after=page.evaluate(STATE)
        if after['title']!=names[other]: fail(f'заголовок не сменился: {after["title"]}')
        if after['src']==before['src']: fail(f'src видео не сменился: {after["src"]}')
        if after['errors']: fail(f'ошибки ассетов: {after["errors"]}')
        # 17.11 (Bulat): the description under the video (with the source link) is gone; the panel follows the project by its video (src above)
        if 'real.host' in after['text']: fail('под видео осталось описание с источником: '+after['text'][:200])
        page.click('#video-panel-toggle')
        if page.evaluate("getComputedStyle(document.querySelector('#video-panel-body')).display")!='none': fail('Свернуть не скрыло панель')
        # the video is a column since 17.11: «Свернуть» removes it, «Видео» above the scene brings it back (before: the same toggle)
        page.click('#video-toggle' if page.locator('#video-toggle').count() else '#video-panel-toggle');page.screenshot(path=sys.argv[3]) if len(sys.argv)>3 else None
        print(f'ok два проекта: {before["name"]} -> {after["name"]}, src {before["src"]} -> {after["src"]}, моделей {after["models"]}, ошибок ассетов 0')
        page.close()
        page=browser.new_page(viewport={'width':1400,'height':850})
        page.goto(sys.argv[2],wait_until='domcontentloaded');page.wait_for_selector('#projects-screen:not([hidden]) [data-open]',timeout=60000);page.click('#projects-screen [data-open] >> nth=0')  # the first screen lists projects; the default demo comes first
        page.wait_for_function("window.roomPlan&&window.roomPlan.project&&!document.querySelector('#video-panel').hidden",timeout=120000)
        if page.locator('#video-panel-projects, #video-panel [data-demo-slug]').count() or not page.locator('#video-panel video').is_visible(): fail('при одном проекте: список примеров или нет видео')
        print('ok один проект: видео без списка примеров')
    finally: browser.close()
