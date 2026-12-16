"""Chrome check of T-junctions on a real demo archive; runs under the system python (playwright).
Usage: tjunction_ui.py <app url> <demo slug>
Finds a wall with a partition ending on its middle, moves the wall >= 0.3 m in 2D, saves, reloads: the partition end is still on the wall
(its gap to the wall line and its place along the wall as recognized from video, <= 1 cm), its other end stayed, its length changed by the shift."""
import math
import os
import sys
from playwright.sync_api import sync_playwright
from projects_ui import ARGS, GRAB, LOADED, SCREEN, STATE, dist, fail, wall

def tees(state):
    """[(wall id, partition id, end key, t, gap)] by the rule of web/editing.js tees()."""
    out=[]
    for v in state['walls']:
        vx,vz=v['b'][0]-v['a'][0],v['b'][1]-v['a'][1];vl=math.hypot(vx,vz)
        for w in state['walls']:
            if w is v: continue
            wx,wz=w['b'][0]-w['a'][0],w['b'][1]-w['a'][1];wl=math.hypot(wx,wz)
            if wl<1e-7 or abs((vx*wx+vz*wz)/(vl*wl))>=.3: continue
            for k in 'ab':
                p=w[k];s=((p[0]-v['a'][0])*vx+(p[1]-v['a'][1])*vz)/vl;gap=((p[1]-v['a'][1])*vx-(p[0]-v['a'][0])*vz)/vl
                if .17<=s<=vl-.17 and abs(gap)<=min(.2,v['thickness']+.03): out.append((v['id'],w['id'],k,s/vl,gap))
    return out
def place(v,p):
    vx,vz=v['b'][0]-v['a'][0],v['b'][1]-v['a'][1];vl=math.hypot(vx,vz)
    return ((p[0]-v['a'][0])*vx+(p[1]-v['a'][1])*vz)/vl/vl,((p[1]-v['a'][1])*vx-(p[0]-v['a'][0])*vz)/vl

def main():
    url,slug=sys.argv[1],sys.argv[2]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
        try:
            page=browser.new_page(viewport={'width':1400,'height':860});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url,wait_until='domcontentloaded');page.wait_for_selector(f'[data-open="demo-{slug}"]',timeout=60000)
            page.click(f'[data-open="demo-{slug}"]');page.wait_for_function(LOADED,timeout=120000)
            page.click('#view-2d');page.wait_for_timeout(800)
            orig=page.evaluate(STATE);found=tees(orig)
            if not found: fail('в демо-архиве нет Т-примыканий')
            print('ok Т-примыкания в архиве:',', '.join(f'{p}.{k} на {v} (t={t:.2f}, зазор {g*100:.1f} см)' for v,p,k,t,g in found))
            for vid,pid,key,t,gap in found:
                g=page.evaluate(GRAB,[vid,.3])
                if g: break
            else: fail('ни за одну стену с Т-примыканием нельзя взяться')
            V=wall(orig,vid);P=wall(orig,pid);other='b' if key=='a' else 'a'
            dx,dz=V['b'][0]-V['a'][0],V['b'][1]-V['a'][1];L=math.hypot(dx,dz);n=(-dz/L,dx/L);side=1 if (P[other][0]-P[key][0])*n[0]+(P[other][1]-P[key][1])*n[1]<0 else -1
            to=page.evaluate(SCREEN,[g['q'][0]-side*n[0]*.42,g['q'][1]-side*n[1]*.42])  # away from the partition: it gets longer
            if not page.evaluate("([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement",to):
                to=page.evaluate(SCREEN,[g['q'][0]+side*n[0]*.42,g['q'][1]+side*n[1]*.42])
            page.mouse.move(g['x'],g['y']);page.mouse.down();page.mouse.move(to[0],to[1],steps=12);page.mouse.up();page.wait_for_timeout(300)
            st=page.evaluate(STATE);v1=wall(st,vid);off=abs((v1['a'][0]-V['a'][0])*n[0]+(v1['a'][1]-V['a'][1])*n[1])
            if off<.3: fail(f'стена {vid} перенесена на {off:.3f} м (< 0.3)')
            page.click('#save-button');page.wait_for_function("()=>document.querySelector('#save-state').textContent==='Сохранено на сервере'",timeout=60000)
            page.reload(wait_until='domcontentloaded');page.wait_for_function(LOADED,timeout=120000)
            back=page.evaluate(STATE);v2=wall(back,vid);p2=wall(back,pid)
            off2=abs((v2['a'][0]-V['a'][0])*n[0]+(v2['a'][1]-V['a'][1])*n[1])
            if abs(off2-off)>.01: fail(f'после перезагрузки стена {vid} на {off2:.3f} м вместо {off:.3f}')
            t2,gap2=place(v2,p2[key])
            if abs(gap2-gap)>.01 or abs(t2-t)*L>.01: fail(f'конец {pid}.{key} отстал от стены {vid}: зазор {gap*100:.1f} -> {gap2*100:.1f} см, вдоль {abs(t2-t)*L*100:.1f} см')
            if dist(p2[other],P[other])>.001: fail(f'второй конец перегородки {pid} сдвинулся')
            dl=dist(p2['a'],p2['b'])-dist(P['a'],P['b']);moved=dist(p2[key],P[key])
            if abs(abs(dl)-moved)>.01: fail(f'длина {pid} изменилась на {dl:.3f} м, конец сдвинут на {moved:.3f} м')
            print(f'ok стена {vid} перенесена на {off2:.3f} м; после перезагрузки конец {pid}.{key} на стене: зазор {gap*100:.1f} -> {gap2*100:.1f} см, вдоль {abs(t2-t)*L*1000:.1f} мм; длина {pid} {dl:+.3f} м')
            if errors: fail('ошибки страницы: '+'; '.join(errors[:3]))
            print('TJUNCTION UI OK')
        finally: browser.close()

if __name__=='__main__': main()
