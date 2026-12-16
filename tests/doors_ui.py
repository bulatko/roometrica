"""Chrome check of adding doors and windows in the editor on a real demo archive; runs under the system python (playwright).
Usage: doors_ui.py <app url> <demo slug> [screenshot dir]
2D: "+ Дверь" -> click on a wall -> a 0.9 m door on this wall at the click (<= 5 cm); drag it along the wall; width 1.0 in the
inspector; "+ Окно" on another wall; 3D: every door has its casing and leaf in the scene (count = doors), 2D has none of them;
Save -> reload: the added openings are where they were (<= 1 cm); "Исходник" has none of them; Delete and undo."""
import math
import os
import sys
from playwright.sync_api import sync_playwright
from projects_ui import ARGS, LOADED, SCREEN, STATE, dist, wall

def fail(msg):
    print('DOORS UI FAIL:',msg);sys.exit(1)
OPENINGS="()=>(window.roomPlan.project.openings||[]).map(o=>({id:o.id,kind:o.kind,wallId:o.wallId,a:o.a,b:o.b,height:o.height,sillHeight:o.sillHeight,source:o.detection&&o.detection.source}))"
# screen point on wall id at distance >= avoid from its ends and from its openings, picking this very wall
FREE_SPOT="""([id,avoid])=>{const s=window.roomPlan.scene,p=window.roomPlan.project,w=p.walls.find(w=>w.id===id),len=Math.hypot(w.b[0]-w.a[0],w.b[1]-w.a[1]),ux=(w.b[0]-w.a[0])/len,uz=(w.b[1]-w.a[1])/len;
const spans=(p.openings||[]).filter(o=>o.wallId===id).map(o=>[(o.a[0]-w.a[0])*ux+(o.a[1]-w.a[1])*uz,(o.b[0]-w.a[0])*ux+(o.b[1]-w.a[1])*uz].sort((a,b)=>a-b));
for(let u=avoid;u<=len-avoid;u+=.05){if(spans.some(([a,b])=>u>a-avoid&&u<b+avoid))continue;const q=[w.a[0]+ux*u,w.a[1]+uz*u],[x,y]=s.toScreen(q),sel=s.selectionFromHit(s.pick({clientX:x,clientY:y}));
if(sel&&sel.type==='wall'&&sel.id===id&&document.elementFromPoint(x,y)===s.renderer.domElement)return {u,q,x,y,len}}return null}"""
PICKS="([x,y])=>{const s=window.roomPlan.scene;return s.selectionFromHit(s.pick({clientX:x,clientY:y}))}"
DOOR_PARTS="""()=>{const s=window.roomPlan.scene,casings=new Set(),leaves=new Set();s.architecture.traverse(o=>{if(o.userData.doorCasing)casings.add(o.userData.doorCasing);if(o.userData.doorLeaf)leaves.add(o.userData.doorLeaf)});
const doors=(window.roomPlan.project.openings||[]).filter(o=>o.kind==='door'&&Math.hypot(o.b[0]-o.a[0],o.b[1]-o.a[1])>.2).map(o=>o.id);
let arcs=0;for(const g of s.architecture.children)if(g.userData.openingId&&g.children.some(c=>c.isLine))arcs++;return {doors,casings:[...casings],leaves:[...leaves],arcs,mode:s.mode}}"""

def mid(o): return [(o['a'][0]+o['b'][0])/2,(o['a'][1]+o['b'][1])/2]
def width(o): return dist(o['a'],o['b'])
def line_gap(p,w):
    dx,dz=w['b'][0]-w['a'][0],w['b'][1]-w['a'][1];return abs((p[0]-w['a'][0])*dz-(p[1]-w['a'][1])*dx)/math.hypot(dx,dz)
def along(p,w):
    dx,dz=w['b'][0]-w['a'][0],w['b'][1]-w['a'][1];L=math.hypot(dx,dz);return ((p[0]-w['a'][0])*dx+(p[1]-w['a'][1])*dz)/L

def main():
    url,slug=sys.argv[1],sys.argv[2];shots=sys.argv[3] if len(sys.argv)>3 else None
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
        try:
            page=browser.new_page(viewport={'width':1400,'height':860});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url,wait_until='domcontentloaded');page.wait_for_selector(f'[data-open="demo-{slug}"]',timeout=60000)
            page.click(f'[data-open="demo-{slug}"]');page.wait_for_function(LOADED,timeout=120000)
            page.click('#view-2d');page.wait_for_timeout(800)
            st=page.evaluate(STATE);before=page.evaluate(OPENINGS);known={o['id'] for o in before}
            parts=page.evaluate(DOOR_PARTS)
            if parts['casings'] or parts['leaves']: fail(f'в 2D есть 3D-коробки/полотна дверей: {parts}')
            if parts['arcs']!=len(parts['doors']): fail(f'в 2D дуг открывания {parts["arcs"]}, дверей {len(parts["doors"])}')
            print(f'ok 2D как было: дуг открывания {parts["arcs"]} = дверей {len(parts["doors"])}, 3D-коробок 0')
            walls=sorted(st['walls'],key=lambda w:-dist(w['a'],w['b']))
            spots=[]
            for w in walls:
                if dist(w['a'],w['b'])<2.6: break
                s=page.evaluate(FREE_SPOT,[w['id'],1.3])
                if s: spots.append((w,s))
                if len(spots)==2: break
            if len(spots)<2: fail('нет двух стен со свободным местом под дверь и окно')
            (W,S),(W2,S2)=spots
            # 1. door on a click
            page.click('#add-door');page.mouse.click(S['x'],S['y']);page.wait_for_timeout(400)
            ops=page.evaluate(OPENINGS);new=[o for o in ops if o['id'] not in known]
            if len(new)!=1 or new[0]['kind']!='door': fail(f'после щелчка с «+ Дверь» новых проёмов {[(o["id"],o["kind"]) for o in new]}')
            D=new[0];off=dist(mid(D),S['q'])
            if D['wallId']!=W['id']: fail(f'дверь на стене {D["wallId"]}, щёлкнули по {W["id"]}')
            if off>.05: fail(f'дверь в {off*100:.1f} см от точки щелчка (> 5 см)')
            if abs(width(D)-.9)>.005: fail(f'ширина новой двери {width(D):.3f} вместо 0.9')
            if max(line_gap(D['a'],W),line_gap(D['b'],W))>.005: fail('дверь не на линии стены')
            print(f'ok «+ Дверь» -> {D["id"]} на {W["id"]}, {off*100:.1f} см от щелчка, ширина {width(D):.2f}, высота {D["height"]:.2f}')
            # 2. drag along the wall, towards the farther end
            u0=along(mid(D),W);sign=1 if S['len']-u0>u0 else -1
            dx,dz=W['b'][0]-W['a'][0],W['b'][1]-W['a'][1];L=math.hypot(dx,dz);m=mid(D)
            x0,y0=page.evaluate(SCREEN,m);sel=page.evaluate(PICKS,[x0,y0])
            if not sel or sel.get('type')!='opening' or sel.get('id')!=D['id']: fail(f'щелчок по двери выбирает {sel}')
            x1,y1=page.evaluate(SCREEN,[m[0]+sign*dx/L*.4,m[1]+sign*dz/L*.4])
            page.mouse.move(x0,y0);page.mouse.down();page.mouse.move(x1,y1,steps=10);page.mouse.up();page.wait_for_timeout(400)
            D1=next(o for o in page.evaluate(OPENINGS) if o['id']==D['id']);moved=(along(mid(D1),W)-u0)*sign
            if abs(moved-.4)>.05 or abs(width(D1)-.9)>.005 or max(line_gap(D1['a'],W),line_gap(D1['b'],W))>.005: fail(f'перетаскивание: сдвиг {moved:.3f} м (ждали 0.4), ширина {width(D1):.3f}')
            print(f'ok перетащили вдоль стены на {moved:.2f} м, ширина {width(D1):.2f}')
            # 3. width in the inspector
            inp=page.locator('[data-opening="width"]')
            if not inp.count(): fail('в инспекторе нет поля ширины двери')
            inp.fill('1.00');inp.press('Tab');page.wait_for_timeout(400)
            D2=next(o for o in page.evaluate(OPENINGS) if o['id']==D['id'])
            if abs(width(D2)-1.)>.005: fail(f'ширина после инспектора {width(D2):.3f} вместо 1.00')
            if dist(mid(D2),mid(D1))>.06: fail(f'середина двери ушла на {dist(mid(D2),mid(D1)):.3f} м при смене ширины')
            for sel_id in ('#door-hinge','#door-flip'):
                if not page.locator(sel_id).count(): fail(f'в инспекторе двери нет {sel_id}')
            page.select_option('#door-hinge','right');page.wait_for_timeout(300)
            print(f'ok ширина в инспекторе: {width(D2):.2f} м; петли «у конца стены»')
            # 4. window on another wall
            S2=page.evaluate(FREE_SPOT,[W2['id'],1.3])
            page.click('#add-window');page.mouse.click(S2['x'],S2['y']);page.wait_for_timeout(400)
            ops=page.evaluate(OPENINGS);new=[o for o in ops if o['id'] not in known and o['id']!=D['id']]
            if len(new)!=1 or new[0]['kind']!='window' or new[0]['wallId']!=W2['id']: fail(f'«+ Окно»: {new}')
            Wd=new[0]
            if dist(mid(Wd),S2['q'])>.05 or abs(width(Wd)-1.2)>.005 or abs(Wd['sillHeight']-.9)>.001: fail(f'окно: {dist(mid(Wd),S2["q"]):.3f} м от щелчка, ширина {width(Wd):.3f}, подоконник {Wd["sillHeight"]}')
            print(f'ok «+ Окно» -> {Wd["id"]} на {W2["id"]}, ширина {width(Wd):.2f}, подоконник {Wd["sillHeight"]:.2f}')
            added={D['id']:D2,Wd['id']:Wd}
            # 5. 3D: casing and leaf for every door
            page.click('#view-3d');page.wait_for_timeout(1200)
            parts=page.evaluate(DOOR_PARTS)
            if sorted(parts['casings'])!=sorted(parts['doors']) or sorted(parts['leaves'])!=sorted(parts['doors']): fail(f'3D: дверей {len(parts["doors"])}, коробок {len(parts["casings"])}, полотен {len(parts["leaves"])}')
            print(f'ok 3D: дверей {len(parts["doors"])} = коробок {len(parts["casings"])} = полотен {len(parts["leaves"])} (новая {D["id"]} среди них)')
            if shots:  # without the wall cut, from both sides of the new door, video panel hidden
                m=mid(D2);page.evaluate("()=>{const s=window.roomPlan.scene;s.cutaway=false;s.rebuild();const v=document.querySelector('#video-panel');if(v)v.hidden=true}");page.wait_for_timeout(800)
                for k,side in ((1,'a'),(-1,'b')):
                    page.evaluate("""([x,z,dx,dz,k])=>{const s=window.roomPlan.scene,n=[-dz,dx];s.select(null);s.camera.position.set(x+k*n[0]*3.4,1.5,z+k*n[1]*3.4);s.controls.target.set(x,1.05,z);s.controls.update();s.dirty=true}""",[m[0],m[1],dx/L,dz/L,k])
                    page.wait_for_timeout(1500);page.screenshot(path=f'{shots}/doors_3d_side_{side}.png')
                page.evaluate("()=>{const s=window.roomPlan.scene;s.cutaway=true;s.rebuild()}")
            page.click('#view-2d');page.wait_for_timeout(800)
            if shots: page.screenshot(path=f'{shots}/doors_2d.png')
            # 6. save -> reload
            page.click('#save-button');page.wait_for_function("()=>document.querySelector('#save-state').textContent==='Сохранено на сервере'",timeout=60000)
            page.reload(wait_until='domcontentloaded');page.wait_for_function(LOADED,timeout=120000)
            back={o['id']:o for o in page.evaluate(OPENINGS)}
            for oid,o in added.items():
                b=back.get(oid)
                if not b: fail(f'после перезагрузки нет проёма {oid}')
                err=max(dist(b['a'],o['a']),dist(b['b'],o['b']))
                if err>.01 or b['wallId']!=o['wallId']: fail(f'после перезагрузки {oid} сдвинулся на {err*100:.1f} см')
            print(f'ok сохранено и перезагружено: {", ".join(added)} на месте (<= 1 см)')
            # 7. the source has none of them
            page.click('#source-button');page.wait_for_selector('#source-banner:not([hidden])',timeout=30000);page.wait_for_timeout(300)
            src={o['id'] for o in page.evaluate(OPENINGS)}
            if src&set(added): fail(f'в «Исходнике» есть добавленные проёмы {src&set(added)}')
            if src!=known: fail(f'проёмы «Исходника» {len(src)} не совпали с исходными {len(known)}')
            page.click('#source-back');page.wait_for_selector('#source-banner',state='hidden',timeout=30000)
            print(f'ok «Исходник»: {len(src)} проёмов по видео, добавленных нет')
            # 8. Delete and undo
            page.click('#view-2d');page.wait_for_timeout(800)
            m=mid(back[D['id']]);x,y=page.evaluate(SCREEN,m);page.mouse.click(x,y);page.wait_for_timeout(300)
            if not page.locator('#delete-opening').count(): fail('щелчок по двери не открыл её инспектор')
            page.keyboard.press('Delete');page.wait_for_timeout(300)
            if D['id'] in {o['id'] for o in page.evaluate(OPENINGS)}: fail('Delete не удалил дверь')
            page.keyboard.press('Control+z');page.wait_for_timeout(500)
            u={o['id']:o for o in page.evaluate(OPENINGS)}.get(D['id'])
            if not u or dist(u['a'],back[D['id']]['a'])>.001: fail('отмена не вернула дверь')
            print('ok Delete удаляет дверь, Ctrl+Z возвращает')
            if errors: fail('ошибки страницы: '+'; '.join(errors[:3]))
            print('DOORS UI OK')
        finally:
            browser.close()

if __name__=='__main__': main()
