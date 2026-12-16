"""Chrome check of local projects and wall editing on a real demo archive; runs under the system python (playwright).
Usage: projects_ui.py <app url> <demo slug> [screenshot dir]
/ shows the projects screen -> open the demo -> in 2D move a wall >= 0.3 m, drag a corner, delete a wall and undo, draw a wall -> Save ->
reload: the project is open and every wall is where it was (<= 1 cm), openings on their walls; "Исходник" shows the original wall, "Вернуться к правкам" the edited one."""
import json
import re
import os
import sys
from playwright.sync_api import sync_playwright

ARGS=['--use-angle=swiftshader','--use-gl=angle','--enable-webgl','--ignore-gpu-blocklist','--enable-unsafe-swiftshader','--no-sandbox','--no-proxy-server']
LOADED="()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
STATE="()=>{const p=window.roomPlan.project;return {walls:p.walls.map(w=>({id:w.id,a:w.a,b:w.b,thickness:w.thickness})),openings:(p.openings||[]).map(o=>({id:o.id,wallId:o.wallId,a:o.a,b:o.b}))}}"
# a screen point on a wall that picks this very wall (not furniture over it, not an opening gap); null if none
GRAB="""([id,avoid])=>{const s=window.roomPlan.scene,p=window.roomPlan.project,w=p.walls.find(w=>w.id===id),len=Math.hypot(w.b[0]-w.a[0],w.b[1]-w.a[1]);
for(const t of [.5,.4,.6,.3,.7,.25,.75,.2,.8,.15,.85]){if(t*len<avoid||(1-t)*len<avoid)continue;const q=[w.a[0]+(w.b[0]-w.a[0])*t,w.a[1]+(w.b[1]-w.a[1])*t],[x,y]=s.toScreen(q),sel=s.selectionFromHit(s.pick({clientX:x,clientY:y}));if(sel&&sel.type==='wall'&&sel.id===id&&document.elementFromPoint(x,y)===s.renderer.domElement)return {t,q,x,y}}return null}"""
SCREEN="(q)=>window.roomPlan.scene.toScreen(q)"
FREE="([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"

def fail(msg):
    print('PROJECTS UI FAIL:',msg);sys.exit(1)
def dist(p,q): return ((p[0]-q[0])**2+(p[1]-q[1])**2)**.5
def wall(state,wid): return next((w for w in state['walls'] if w['id']==wid),None)
def on_wall(o,w):
    dx,dz=w['b'][0]-w['a'][0],w['b'][1]-w['a'][1];l2=dx*dx+dz*dz
    # both ends on the wall line (<= 1 cm), the middle within the wall: detected openings may overhang a wall end a little
    gaps=[abs((p[0]-w['a'][0])*dz-(p[1]-w['a'][1])*dx)/l2**.5 for p in (o['a'],o['b'])]
    mid=[(o['a'][i]+o['b'][i])/2 for i in (0,1)];t=((mid[0]-w['a'][0])*dx+(mid[1]-w['a'][1])*dz)/l2
    return max(gaps)<=.01 and 0<=t<=1
def check_openings(state,where):
    for o in state['openings']:
        w=wall(state,o['wallId'])
        if o['wallId'] and (not w or not on_wall(o,w)): fail(f'{where}: проём {o["id"]} не на своей стене {o["wallId"]}')
def same_walls(got,want,where):
    if len(got['walls'])!=len(want['walls']): fail(f'{where}: стен {len(got["walls"])}, ожидалось {len(want["walls"])}')
    worst=0
    for w in want['walls']:
        g=wall(got,w['id'])
        if not g: fail(f'{where}: нет стены {w["id"]}')
        worst=max(worst,dist(g['a'],w['a']),dist(g['b'],w['b']))
    if worst>.01: fail(f'{where}: стены разошлись на {worst:.4f} м (> 1 см)')
    return worst

def main():
    url,slug=sys.argv[1],sys.argv[2];shots=sys.argv[3] if len(sys.argv)>3 else None
    shot=lambda page,name: shots and page.screenshot(path=f'{shots}/{name}.png')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
        try:
            page=browser.new_page(viewport={'width':1400,'height':860});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url,wait_until='domcontentloaded')
            page.wait_for_selector('#projects-screen:not([hidden]) .project-card',timeout=60000)
            cards=page.eval_on_selector_all('.project-card',"els=>els.map(e=>({id:e.dataset.id,text:e.innerText}))")
            card=next((c for c in cards if c['id']=='demo-'+slug),None)
            if not card: fail(f'нет карточки demo-{slug}: {cards}')
            if not re.search(r'\d+(\.\d)? м²',card['text']) or 'помещ' not in card['text']: fail('в карточке нет площади и числа помещений: '+card['text'])
            print('ok экран проектов:',len(cards),'карточек;',card['text'].replace('\n',' | ')[:120])
            shot(page,'projects')
            page.click(f'[data-open="demo-{slug}"]');page.wait_for_function(LOADED,timeout=120000)
            if 'project=demo-'+slug not in page.url: fail('адрес не ведёт в проект: '+page.url)
            page.click('#view-2d');page.wait_for_timeout(800)
            orig=page.evaluate(STATE);check_openings(orig,'исходно')
            length=lambda w:dist(w['a'],w['b'])
            # 1) move a wall that carries an opening, >= 0.3 m along its normal
            hosts=[o['wallId'] for o in orig['openings'] if o['wallId']]
            cand=sorted([w for w in orig['walls'] if w['id'] in hosts and length(w)>1.2],key=length,reverse=True)+sorted([w for w in orig['walls'] if length(w)>1.5],key=length,reverse=True)
            W=g=None
            for w in cand:
                g=page.evaluate(GRAB,[w['id'],.3])
                if g: W=w;break
            if not W: fail('не нашлось стены, за которую можно взяться')
            dx,dz=W['b'][0]-W['a'][0],W['b'][1]-W['a'][1];L=length(W);n=(-dz/L,dx/L)
            to=page.evaluate(SCREEN,[g['q'][0]+n[0]*.45,g['q'][1]+n[1]*.45])
            page.mouse.move(g['x'],g['y']);page.mouse.down();page.mouse.move(to[0],to[1],steps=12);page.mouse.up();page.wait_for_timeout(300)
            st=page.evaluate(STATE);w1=wall(st,W['id'])
            off=[(w1[k][0]-W[k][0])*n[0]+(w1[k][1]-W[k][1])*n[1] for k in 'ab']
            if min(off)<.3 or abs(off[0]-off[1])>.005: fail(f'стена {W["id"]} перенесена на {off} (нужно >= 0.3 м, параллельно)')
            check_openings(st,'после переноса')
            moved_openings=[o['id'] for o in st['openings'] if o['wallId']==W['id']]
            print(f'ok перенос стены {W["id"]} на {off[0]:.3f} м; проёмы на ней: {moved_openings}')
            shot(page,'editor_wall')
            # 2) drag a corner of another wall: the walls ending there follow
            V=next(w for w in sorted(st['walls'],key=length,reverse=True) if w['id']!=W['id'] and page.evaluate(GRAB,[w['id'],.3]))
            gv=page.evaluate(GRAB,[V['id'],.3]);page.mouse.click(gv['x'],gv['y']);page.wait_for_timeout(200)
            members=[(w['id'],k) for w in st['walls'] for k in 'ab' if w['id']!=V['id'] and dist(w[k],V['a'])<.001]
            src=page.evaluate(SCREEN,V['a']);dst=page.evaluate(SCREEN,[V['a'][0]+.3,V['a'][1]+.2])
            page.mouse.move(src[0],src[1]);page.mouse.down();page.mouse.move(dst[0],dst[1],steps=10);page.mouse.up();page.wait_for_timeout(300)
            st2=page.evaluate(STATE);v1=wall(st2,V['id']);d=(v1['a'][0]-V['a'][0],v1['a'][1]-V['a'][1])
            if dist(d,(0,0))<.25 or dist(v1['b'],V['b'])>1e-6: fail(f'угол стены {V["id"]} сдвинут на {d}, второй конец {V["b"]}->{v1["b"]}; под точкой {src}: '+page.evaluate("([x,y])=>{const e=document.elementFromPoint(x,y),r=document.querySelector('#video-panel').getBoundingClientRect();return (e?e.tagName+'#'+e.id+'.'+e.className:'-')+' панель '+JSON.stringify([r.x,r.y,r.width,r.height])}",src))
            for wid,k in members:
                if dist(wall(st2,wid)[k],v1['a'])>.001: fail(f'стена {wid} не последовала за углом')
            check_openings(st2,'после угла')
            print(f'ok угол стены {V["id"]} сдвинут на ({d[0]:.3f}, {d[1]:.3f}); последовали: {members}')
            # 3) delete a wall and undo
            U=next(w for w in st2['walls'] if w['id'] not in (W['id'],V['id']) and length(w)>.8 and page.evaluate(GRAB,[w['id'],.2]))
            gu=page.evaluate(GRAB,[U['id'],.2]);page.mouse.click(gu['x'],gu['y']);page.wait_for_timeout(200)
            if page.evaluate("()=>document.querySelector('#selection-panel .selection-name')?.innerText")!='Стена': fail('стена не выделилась')
            page.keyboard.press('Delete');page.wait_for_timeout(300);st3=page.evaluate(STATE)
            if wall(st3,U['id']) or len(st3['walls'])!=len(st2['walls'])-1: fail('стена не удалилась')
            page.keyboard.press('Control+z');page.wait_for_timeout(500);st4=page.evaluate(STATE)
            same_walls(st4,st2,'после отмены удаления');check_openings(st4,'после отмены удаления')
            print(f'ok удаление стены {U["id"]} и отмена')
            # 4) draw a wall from a free corner of V (snaps to it) 1.2 m away
            start=V['b'];sa=page.evaluate(SCREEN,[start[0]+.04,start[1]+.03]);far=[start[0]+.85,start[1]+.85];sb=page.evaluate(SCREEN,far)
            page.click('#add-wall');page.mouse.move(sa[0],sa[1]);page.mouse.down();page.mouse.move(sb[0],sb[1],steps=10);page.mouse.up();page.wait_for_timeout(500)
            page.keyboard.press('Escape')
            st5=page.evaluate(STATE);new=[w for w in st5['walls'] if not wall(st4,w['id'])]
            if len(new)!=1 or dist(new[0]['a'],start)>.001: fail(f'стена не добавилась с привязкой к углу: {new}')
            print(f'ok добавлена стена {new[0]["id"]} от угла {start}')
            # 5) save, reload: the project is open with every edit
            page.click('#save-button')
            page.wait_for_function("()=>document.querySelector('#save-state').textContent==='Сохранено на сервере'",timeout=60000)
            saved=page.evaluate(STATE);local=page.url
            page.reload(wait_until='domcontentloaded');page.wait_for_function(LOADED,timeout=120000)
            if page.url!=local: fail('после перезагрузки другой адрес: '+page.url)
            back=page.evaluate(STATE);worst=same_walls(back,saved,'после перезагрузки');check_openings(back,'после перезагрузки')
            if not re.search(r'[?&]project=[0-9a-f]{12}$',page.url): fail('после сохранения адрес не ведёт в локальную копию: '+page.url)
            if len(back['openings'])!=len(saved['openings']): fail('проёмы потерялись')
            for o in saved['openings']:
                b=next((x for x in back['openings'] if x['id']==o['id']),None)
                if not b or max(dist(b['a'],o['a']),dist(b['b'],o['b']))>.01: fail(f'проём {o["id"]} сдвинулся после перезагрузки')
            bw=wall(back,W['id']);off=[(bw[k][0]-W[k][0])*n[0]+(bw[k][1]-W[k][1])*n[1] for k in 'ab']
            if min(off)<.3: fail('перенос стены не сохранился')
            if not wall(back,new[0]['id']): fail('добавленная стена не сохранилась')
            print(f'ok перезагрузка: {len(back["walls"])} стен совпали (худшее {worst*1000:.2f} мм), проёмы на своих стенах')
            # 6) source: original coordinates, read only; back to the edits
            page.click('#source-button');page.wait_for_selector('#source-banner:not([hidden])',timeout=30000);page.wait_for_timeout(300)
            src=page.evaluate(STATE);same_walls(src,orig,'исходник')
            if 'получено по видео' not in page.inner_text('#source-banner'): fail('нет баннера исходника')
            if page.evaluate("()=>!!window.roomPlan.project.demoVideo&&document.querySelector('#video-panel').hidden"): fail('в исходнике нет видео-панели')
            shot(page,'source')
            page.click('#source-back');page.wait_for_selector('#source-banner',state='hidden',timeout=30000)
            same_walls(page.evaluate(STATE),saved,'вернуться к правкам')
            print('ok исходник: координаты как по видео; «Вернуться к правкам» — правленые')
            if errors: fail('ошибки страницы: '+'; '.join(errors[:3]))
            print('PROJECTS UI OK')
        finally: browser.close()

if __name__=='__main__': main()
