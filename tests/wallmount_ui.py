"""Chrome check of wall-mounted items on a real demo archive (mouse in the 2D plan); runs under the system python (playwright).
Usage: wallmount_ui.py <app url> <demo slug>
Draws two new walls with "+ Стена" (W1, and W2 beyond the end of W1 across it) in the freest spot of the plan, then:
 attach: a catalog wardrobe and a CAD item switched to "На стене" next to a new wall, a TV dragged onto W1;
 grab:   the first 2 px of a drag do not move the item;
 slide:  along W1 the item keeps its wall, side, face contact and rotation; half its depth past the wall line it keeps the side,
         1.5 depths past it changes the side;
 hyst:   with the pointer 0.1 m nearer to W2 than to W1 the item stays on W1, 0.5 m nearer it goes to W2;
 resize: a side handle of the TV widens it by the pointer shift, the other side and the back on the wall stay;
 follow: W1 moved 0.3 m, its corner dragged, W1 deleted: its items follow it (face contact, place along) / go to the nearest wall;
 undo:   one Ctrl+Z after every gesture restores the plan exactly; save -> reload keeps wallId and place.
Every check prints "ok ..." or "DEFECT ..." with numbers; exit 1 if any DEFECT (the list on c67b33a is the reproduction)."""
import json
import math
import os
import sys
from playwright.sync_api import sync_playwright
from projects_ui import ARGS, GRAB, LOADED, SCREEN

OBJ="(id)=>{const o=window.roomPlan.project.objects.find(o=>o.id===id);return o?{id:o.id,name:o.name,mount:o.mount,wallId:o.wallId||null,position:o.position,rotation:o.rotation||0,size:o.size,assetId:o.assetId||null}:null}"
OBJS="()=>window.roomPlan.project.objects.map(o=>({id:o.id,name:o.name,mount:o.mount,wallId:o.wallId||null,position:o.position,rotation:o.rotation||0,size:o.size,assetId:o.assetId||null}))"
WALLS="()=>window.roomPlan.project.walls.map(w=>({id:w.id,a:w.a,b:w.b,thickness:w.thickness,height:w.height}))"
SNAP="()=>JSON.stringify({walls:window.roomPlan.project.walls,objects:window.roomPlan.project.objects,openings:window.roomPlan.project.openings||[],rooms:window.roomPlan.project.rooms})"
ROOMS="()=>window.roomPlan.project.rooms.map(r=>r.polygon)"
# a screen point on the item that picks this very item and no resize handle of it (sampled over its footprint)
PICK="""(id)=>{const s=window.roomPlan.scene,o=window.roomPlan.project.objects.find(o=>o.id===id),r=o.rotation||0,c=Math.cos(r),sn=Math.sin(r);
for(const fx of [0,.15,-.15,.3,-.3,.4,-.4])for(const fz of [0,.25,-.25,.4,-.4]){const lx=fx*o.size[0],lz=fz*o.size[2],q=[o.position[0]+lx*c+lz*sn,o.position[2]-lx*sn+lz*c],[x,y]=s.toScreen(q),
sel=s.selectionFromHit(s.pick({clientX:x,clientY:y}));if(sel&&sel.type==='object'&&sel.id===id&&document.elementFromPoint(x,y)===s.renderer.domElement&&!(s.resizeHit&&s.resizeHit({clientX:x,clientY:y})))return {x,y,q}}return null}"""
RHANDLES="""()=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect();if(!s.resizeHandles)return null;
 return s.resizeHandles.children.map(m=>{const v=m.position.clone().project(s.activeCamera);return {key:m.userData.resizeHandle,p:m.position.toArray(),x:r.left+(v.x+1)/2*r.width,y:r.top+(1-v.y)/2*r.height}})}"""
PROJ="""(p)=>{const s=window.roomPlan.scene,r=s.renderer.domElement.getBoundingClientRect(),v=new (s.camera.position.constructor)(p[0],p[1],p[2]).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}"""
DRAG="()=>{const d=window.roomPlan.scene.drag;return d?[d.offset.x,d.offset.z]:null}"
FREE="([x,y])=>document.elementFromPoint(x,y)===window.roomPlan.scene.renderer.domElement"
TOAST="()=>document.querySelector('#toast').textContent"

defects=[]
def ok(msg): print('ok',msg,flush=True)
def defect(msg): defects.append(msg);print('DEFECT',msg,flush=True)
def check(cond,okmsg,badmsg):
    (ok if cond else defect)(okmsg if cond else badmsg);return cond

def frame(w):
    dx,dz=w['b'][0]-w['a'][0],w['b'][1]-w['a'][1];L=math.hypot(dx,dz);u=(dx/L,dz/L);return w['a'],u,(-u[1],u[0]),L
def rel(o,w):
    """along W from a, signed distance from the wall line, face gap (0 = flush), side, rotation error vs facing away from W."""
    a,u,n,L=frame(w);d=(o['position'][0]-a[0],o['position'][2]-a[1])
    along=d[0]*u[0]+d[1]*u[1];s=d[0]*n[0]+d[1]*n[1];side=1 if s>=0 else -1
    gap=abs(s)-(w['thickness']/2+o['size'][2]/2)
    want=-math.atan2(u[1],u[0])+(math.pi if side<0 else 0);rot=abs((o['rotation']-want+math.pi)%(2*math.pi)-math.pi)
    return dict(along=along,s=s,gap=gap,side=side,rot=rot,L=L)
def fit_dist(p,w,width):
    """distance from p to the nearest centre point of an item of this width on the wall line (the rule of normalizePlacement)."""
    a,u,n,L=frame(w);t=(p[0]-a[0])*u[0]+(p[1]-a[1])*u[1];t=min(max(t,width/2),L-width/2)
    return math.hypot(p[0]-a[0]-u[0]*t,p[1]-a[1]-u[1]*t)
def seg_pt(p,a,b):
    dx,dz=b[0]-a[0],b[1]-a[1];l2=dx*dx+dz*dz;t=0 if l2<1e-12 else min(1,max(0,((p[0]-a[0])*dx+(p[1]-a[1])*dz)/l2))
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dz)
def inside(p,poly):
    c=False;j=len(poly)-1
    for i in range(len(poly)):
        (xi,zi),(xj,zj)=poly[i],poly[j]
        if (zi>p[1])!=(zj>p[1]) and p[0]<(xj-xi)*(p[1]-zi)/(zj-zi)+xi: c=not c
        j=i
    return c

# the new walls in a local frame (x along e1, z along e2 = left normal of W1): W1 2.0 m, W2 1.6 m across beyond its end b
W1L=((-1.2,0),(0.8,0));W2L=((1.4,-0.8),(1.4,0.8))
def site(walls,rooms):
    xs=[p[0] for w in walls for p in (w['a'],w['b'])];zs=[p[1] for w in walls for p in (w['a'],w['b'])];best=[]
    for k in range(4):
        e1=(math.cos(k*math.pi/2),math.sin(k*math.pi/2));e2=(-e1[1],e1[0])
        x=min(xs)
        while x<=max(xs):
            z=min(zs)
            while z<=max(zs):
                if any(inside((x,z),r) for r in rooms):
                    to=lambda q,x=x,z=z,e1=e1,e2=e2:(round(x+q[0]*e1[0]+q[1]*e2[0],2),round(z+q[0]*e1[1]+q[1]*e2[1],2))
                    pts=[]
                    for A,B in (W1L,W2L):
                        for i in range(21): pts.append(to((A[0]+(B[0]-A[0])*i/20,A[1]+(B[1]-A[1])*i/20)))
                    for q in ((-1.2,-.5),(1.8,0),(-1.0,1.0),(0.6,1.0)): pts.append(to(q))
                    score=min(seg_pt(p,w['a'],w['b']) for p in pts for w in walls)
                    if score>=.6: best.append((score,(x,z),e1,e2,to,pts))
                z+=.1
            x+=.1
    return sorted(best,key=lambda c:-c[0])


def add_from_library(page, item):
    """Since 17.11 a library item is added by dragging its tile into the scene (before: a click, which put it at the plan's centre):
    drag it to the plan's centre; if nothing was added (an older app.js in a mutation), click it as before."""
    tile = f'.catalog-item[data-id="{item}"]'; n = page.evaluate("()=>window.roomPlan.project.objects.length")
    page.locator(tile).scroll_into_view_if_needed(); b = page.locator(tile).bounding_box()
    c = page.evaluate("()=>{const s=window.roomPlan.scene,c=s.center||{x:3,z:3},r=s.renderer.domElement.getBoundingClientRect(),v=s.camera.position.clone().set(c.x,0,c.z).project(s.activeCamera);return [r.left+(v.x+1)/2*r.width,r.top+(1-v.y)/2*r.height]}")
    page.mouse.move(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2); page.mouse.down(); page.mouse.move(c[0], c[1], steps=12); page.mouse.up(); page.wait_for_timeout(300)
    if page.evaluate("()=>window.roomPlan.project.objects.length") == n:
        print(f'note: dragging {item} added nothing (an older page); clicked the tile as before'); page.click(tile)

def main():
    url,slug=sys.argv[1],sys.argv[2]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROME','/opt/google/chrome/chrome'),args=ARGS)
        try:
            page=browser.new_page(viewport={'width':1400,'height':860});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url,wait_until='domcontentloaded');page.wait_for_selector(f'[data-open="demo-{slug}"]',timeout=60000)
            page.click(f'[data-open="demo-{slug}"]');page.wait_for_function(LOADED,timeout=120000)
            # the inspector is closed by default (Bulat 17.11): open it before using its fields; a mutation may pair an old app.js with
            # the new page (the button is there, nothing handles it) -> open it the way the button does (the button: tests/layout_ui.py)
            if page.locator('#inspector-toggle').count() and not page.locator('.inspector').is_visible():
                page.click('#inspector-toggle'); page.wait_for_timeout(400)
                if not page.locator('.inspector').is_visible():
                    page.evaluate("()=>document.querySelector('.workspace').classList.remove('inspector-closed')"); print('note: the «Параметры» button did not open the inspector; opened as the button does'); page.wait_for_timeout(400)
            # the catalogue is needed below; the library is closed by default (no such button before the branding: there it is always open)
            if page.locator('#library-toggle').count() and not page.locator('.library').is_visible(): page.click('#library-toggle')
            # the oracle's mutation puts app.js of before the branding next to the branded index.html: the button is there but
            # nothing handles it -> open the library the way the button does (the button itself is checked by tests/brand_ui.py)
            if not page.locator('.library').is_visible():
                ev0=page.evaluate("()=>{const w=document.querySelector('.workspace');const c=w.classList.contains('library-closed');w.classList.remove('library-closed');return c}")
                print(f'note: the library button did not open the library (library-closed was {ev0}); opened as the button does');page.wait_for_timeout(400)
            page.click('#view-2d');page.wait_for_timeout(800)
            ev=page.evaluate
            scr=lambda q:ev(SCREEN,[q[0],q[1]])
            walls0=ev(WALLS);found=None
            for cand in site(walls0,ev(ROOMS)):  # the freest spot whose points are all on the free canvas
                if all(ev(FREE,scr(q)) for q in cand[5]): found=cand;break
            if not found: print('WALLMOUNT UI FAIL: нет свободного видимого места под две новые стены');sys.exit(2)
            score,c,e1,e2,to,_=found;print(f'site: centre {c[0]:.2f},{c[1]:.2f} e1 {e1[0]:.0f},{e1[1]:.0f}; clearance to existing walls {score:.2f} m')
            def toW(q): return to(q)
            def snap(): return json.loads(ev(SNAP))
            def wallby(i): return next((w for w in ev(WALLS) if w['id']==i),None)
            blur=lambda:ev("()=>document.activeElement&&document.activeElement.blur()")
            def undo_check(before,what):
                blur();page.keyboard.press('Control+z');page.wait_for_timeout(300);after=snap()
                bad=[k for k in before if before[k]!=after[k]]
                check(not bad,f'{what}: один Ctrl+Z вернул план точно',f'{what}: после одного Ctrl+Z отличаются {bad}')
            def draw(A,B):
                ids={w['id'] for w in ev(WALLS)}
                if ev("()=>window.roomPlan.scene.tool")!='wall': page.click('#add-wall')
                sa,sb=scr(toW(A)),scr(toW(B))
                page.mouse.move(*sa);page.mouse.down();page.mouse.move(*sb,steps=10);page.mouse.up();page.wait_for_timeout(300)
                new=[w for w in ev(WALLS) if w['id'] not in ids]
                if len(new)!=1: print('WALLMOUNT UI FAIL: стена не нарисована',toW(A),toW(B),sa,sb,'tool',ev("()=>window.roomPlan.scene.tool"),'free',ev(FREE,sa),ev(FREE,sb),'toast',ev(TOAST));sys.exit(2)
                return new[0]['id']
            def grab(oid):
                p=ev(PICK,oid)
                if not p: return None
                page.mouse.move(p['x'],p['y']);page.mouse.down();page.wait_for_timeout(50);off=ev(DRAG)
                if off is None: page.mouse.up();page.wait_for_timeout(200)  # not an item drag (e.g. a wall tool took the press)
                return off
            def move_to(off,T,steps=6):
                if off is None: raise RuntimeError('предмет не взять мышью')
                s=scr((T[0]-off[0],T[1]-off[1]));page.mouse.move(*s,steps=steps);page.wait_for_timeout(120)
            def release(): page.mouse.up();page.wait_for_timeout(300)
            def floor_drag(oid,T):
                off=grab(oid)
                if off is None: return False
                move_to(off,T,10);release();return True
            def mount_wall(oid):
                p=ev(PICK,oid);page.mouse.click(p['x'],p['y']);page.wait_for_timeout(200)
                page.select_option('#mount-type','wall');page.wait_for_timeout(300)

            # --- new walls; «+ Стена» draws one wall per press: then the tool is off and a drag of an item moves it (no new wall)
            TOOL="()=>[window.roomPlan.scene.tool||null,document.querySelector('#add-wall').classList.contains('active')]"
            n0={o['id'] for o in ev(OBJS)};add_from_library(page,'wardrobe-2');page.wait_for_timeout(400)
            ward=[o['id'] for o in ev(OBJS) if o['id'] not in n0][0]
            W1=draw(*W1L);tool=ev(TOOL)
            check(tool==[None,False],'«+ Стена» после нарисованной стены выключен (кнопка не активна)',f'«+ Стена» после нарисованной стены остаётся включённым: tool {tool[0]}, кнопка активна {tool[1]}')
            nw=len(ev(WALLS));p0=ev(OBJ,ward)['position'];moved=floor_drag(ward,toW((-0.5,0.55)));p1=ev(OBJ,ward)['position'];nw1=len(ev(WALLS))
            d=math.dist((p0[0],p0[2]),(p1[0],p1[2]))
            check(moved and nw1==nw and d>.3,f'жест по предмету после стены — перенос: шкаф сдвинут на {d:.2f} м, стен {nw}->{nw1}',
                  f'жест по предмету после стены — не перенос: шкаф сдвинут на {d:.2f} м, стен {nw}->{nw1} (взят мышью: {moved})')
            blur();page.keyboard.press('Escape');page.wait_for_timeout(200)
            if not moved: floor_drag(ward,toW((-0.5,0.55)))
            nw=len(ev(WALLS));page.click('#add-wall');sa,sb=scr(toW((-1.0,1.0))),scr(toW((0.6,1.0)))
            page.mouse.move(*sa);page.mouse.down();page.mouse.move(*sb,steps=8);blur();page.keyboard.press('Escape');page.mouse.up();page.wait_for_timeout(300)
            nw1=len(ev(WALLS));tool=ev(TOOL)
            check(nw1==nw and tool==[None,False],f'Esc до отпускания отменяет стену: стен {nw}->{nw1}, режим выключен',f'Esc до отпускания не отменил: стен {nw}->{nw1}, tool {tool}')
            if nw1!=nw: page.keyboard.press('Control+z');page.wait_for_timeout(300)
            blur();page.keyboard.press('Escape');page.wait_for_timeout(200)
            W2=draw(*W2L)
            blur();page.keyboard.press('Escape');page.wait_for_timeout(200)
            print(f'ok новые стены {W1}: {wallby(W1)["a"]}->{wallby(W1)["b"]}, {W2}: {wallby(W2)["a"]}->{wallby(W2)["b"]}')

            # --- attach: catalog wardrobe on the +1 side of W1 by "На стене"
            mount_wall(ward);o=ev(OBJ,ward);r=rel(o,wallby(W1))
            check(o['wallId']==W1 and abs(r['gap'])<.005 and r['side']==1 and r['rot']<1e-3,
                  f'«На стене» у новой стены (каталожный шкаф): wallId {W1}, зазор {r["gap"]*1000:.1f} мм, сторона +1',
                  f'«На стене» у новой стены (каталожный шкаф): wallId {o["wallId"]} вместо {W1}, зазор {r["gap"]*1000:.1f} мм, сторона {r["side"]}, поворот {math.degrees(r["rot"]):.1f}°')
            # CAD item on W2, outer side
            hw=min(w['height'] for w in ev(WALLS) if w['id'] in (W1,W2))
            cads=sorted([o for o in ev(OBJS) if o['assetId'] and o['mount']=='floor' and o['size'][0]<=1.5 and o['size'][1]<=hw-.05],key=lambda o:o['size'][0]*o['size'][2])
            cad=None
            for cand in cads:
                if ev(PICK,cand['id']): cad=cand['id'];break
            if not cad: defect('нет доступного мышью CAD-предмета подходящего размера')
            else:
                floor_drag(cad,toW((1.4+.35,0)));mount_wall(cad);o=ev(OBJ,cad);r=rel(o,wallby(W2))
                check(o['wallId']==W2 and abs(r['gap'])<.005 and r['rot']<1e-3,
                      f'«На стене» у новой стены (CAD «{o["name"]}»): wallId {W2}, зазор {r["gap"]*1000:.1f} мм',
                      f'«На стене» у новой стены (CAD «{o["name"]}»): wallId {o["wallId"]} вместо {W2}, зазор {r["gap"]*1000:.1f} мм, поворот {math.degrees(r["rot"]):.1f}°')

            # --- TV: cabinet + TV, "На стене", then dragged onto W1 (side -1)
            n0={o['id'] for o in ev(OBJS)};add_from_library(page,'cabinet-2');page.wait_for_timeout(400)
            add_from_library(page,'tv-2');page.wait_for_timeout(400)
            tv=[o['id'] for o in ev(OBJS) if o['id'] not in n0 and o['name'] and ev(OBJ,o['id'])['size'][2]<.2][0]
            mount_wall(tv);t0=ev(OBJ,tv)
            if t0['mount']!='wall' or not t0['wallId']: defect(f'ТВ не стал навесным: {t0["mount"]} {t0["wallId"]}')
            off=grab(tv);p=ev(PICK,tv)
            page.mouse.move(p['x']+2,p['y']+1);page.wait_for_timeout(150);t1=ev(OBJ,tv)
            jump=math.dist((t0['position'][0],t0['position'][2]),(t1['position'][0],t1['position'][2]))
            mpp=1/math.dist(scr((0,0)),scr((1,0)))  # metres per pixel of the plan
            check(jump<=2.3*mpp+.01 and t1['wallId']==t0['wallId'],f'начало переноса: предмет сдвинулся на {jump*100:.1f} см (указатель 2 px = {2.24*mpp*100:.1f} см)',
                  f'начало переноса: предмет прыгнул на {jump*100:.1f} см (указатель 2 px), стена {t0["wallId"]} -> {t1["wallId"]}')
            move_to(off,toW((-0.5,-0.4)),12);release();o=ev(OBJ,tv);w1=wallby(W1);r=rel(o,w1)
            check(o['wallId']==W1 and abs(r['gap'])<.005 and r['side']==-1 and r['rot']<1e-3,
                  f'ТВ перетащен к новой стене: wallId {W1}, зазор {r["gap"]*1000:.1f} мм, сторона -1, вдоль {r["along"]:.2f}',
                  f'ТВ перетащен к новой стене: wallId {o["wallId"]} (ждали {W1}), зазор {r["gap"]*1000:.1f} мм, сторона {r["side"]} (ждали -1), поворот {math.degrees(r["rot"]):.1f}°')

            if not (o['wallId']==W1 and r['side']==-1):  # the rest needs the TV on the -1 side of W1: put it there directly (not a user path)
                ev("""([id,w,a,n,off])=>{const o=window.roomPlan.project.objects.find(o=>o.id===id);const p=[a[0],a[1]];o.position=[p[0]-n[0]*off,o.position[1],p[1]-n[1]*off];o.rotation=Math.atan2(n[0],n[1])+Math.PI;o.wallId=w;window.roomPlan.scene.rebuild()}""",
                   [tv,W1,list(toW((-0.5,0))),list(frame(w1)[2]),w1['thickness']/2+o['size'][2]/2]);o=ev(OBJ,tv);r=rel(o,w1)
                print(f'note: ТВ поставлен на сторону -1 стены {W1} напрямую: зазор {r["gap"]*1000:.1f} мм, поворот {math.degrees(r["rot"]):.2f}°')

            # --- slide along W1 and across its line, one gesture
            try:
                before=snap();off=grab(tv);depth=o['size'][2];worst=dict(gap=0,rot=0,wall=0,side=0)
                for x in (-0.4,-0.2,0.0,0.2):
                    move_to(off,toW((x,-0.25)),4);q=ev(OBJ,tv);r=rel(q,wallby(W1))
                    worst['gap']=max(worst['gap'],abs(r['gap']));worst['rot']=max(worst['rot'],r['rot'])
                    worst['wall']+=q['wallId']!=W1;worst['side']+=r['side']!=-1
                check(not worst['wall'] and not worst['side'] and worst['gap']<.005 and worst['rot']<1e-3,
                      f'скольжение вдоль своей стены (4 шага): зазор ≤ {worst["gap"]*1000:.1f} мм, поворот ≤ {math.degrees(worst["rot"]):.2f}°',
                      f'скольжение вдоль своей стены (4 шага): не на {W1} {worst["wall"]} раз, не та сторона {worst["side"]} раз, зазор до {worst["gap"]*1000:.0f} мм, поворот до {math.degrees(worst["rot"]):.1f}°')
                move_to(off,toW((0.0,0.5*depth)),4);q=ev(OBJ,tv);r=rel(q,wallby(W1))
                check(q['wallId']==W1 and r['side']==-1,f'центр за линией стены на 0.5 глубины: сторона та же (-1)',
                      f'центр за линией стены на 0.5 глубины: сторона {r["side"]} (ждали -1), стена {q["wallId"]}')
                move_to(off,toW((0.0,1.5*depth+.05)),4);q=ev(OBJ,tv);r=rel(q,wallby(W1))
                check(q['wallId']==W1 and r['side']==1 and abs(r['gap'])<.005 and r['rot']<1e-3,f'центр за линией стены на 1.5 глубины (+5 см на пиксели): сторона сменилась (+1), зазор {r["gap"]*1000:.1f} мм',
                      f'центр за линией стены на 1.5 глубины: сторона {r["side"]} (ждали +1), стена {q["wallId"]}, зазор {r["gap"]*1000:.1f} мм')
                release();undo_check(before,'скольжение')
            except Exception as e:
                page.mouse.up();defect(('slide along W1 and across its line, one gesture: сценарий сорвался: '+repr(e))[:300])

            # --- hysteresis near W2
            try:
                o=ev(OBJ,tv);w1,w2=wallby(W1),wallby(W2);width=o['size'][0];zoff=-(w1['thickness']/2+depth/2)
                def target(delta):  # local x on z=zoff where the pointer is delta nearer to W2 than to W1
                    lo,hi=0.0,1.4
                    for _ in range(60):
                        mid=(lo+hi)/2;p=toW((mid,zoff))
                        if fit_dist(p,w1,width)-fit_dist(p,w2,width)<delta: lo=mid
                        else: hi=mid
                    return toW((lo,zoff))
                before=snap();off=grab(tv)
                move_to(off,target(.1),8);q=ev(OBJ,tv)
                check(q['wallId']==W1,f'указатель ближе к соседней стене на 0.1 м: остался на {W1}',f'указатель ближе к соседней стене на 0.1 м: перескочил на {q["wallId"]}')
                move_to(off,target(.5),6);q=ev(OBJ,tv);r=rel(q,wallby(W2))
                check(q['wallId']==W2 and abs(r['gap'])<.005,f'указатель ближе к соседней стене на 0.5 м: перешёл на {W2}, зазор {r["gap"]*1000:.1f} мм',
                      f'указатель ближе к соседней стене на 0.5 м: стена {q["wallId"]} (ждали {W2}), зазор {r["gap"]*1000:.1f} мм')
                release();undo_check(before,'гистерезис')
            except Exception as e:
                page.mouse.up();defect(('hysteresis near W2: сценарий сорвался: '+repr(e))[:300])

            # --- W1 moved 0.3 m (towards the wardrobe side): TV and wardrobe follow
            try:
                mates=[i for i in (tv,ward)]
                def rels(i,w): return rel(ev(OBJ,i),w)
                r0={i:rels(i,wallby(W1)) for i in mates};w1=wallby(W1);a,u,n,L=frame(w1)
                g=ev(GRAB,[W1,.6]);before=snap()
                if not g: defect(f'за стену {W1} не взяться мышью')
                else:
                    tgt=scr((g['q'][0]+n[0]*.3,g['q'][1]+n[1]*.3));page.mouse.move(g['x'],g['y']);page.mouse.down();page.mouse.move(*tgt,steps=10);release()
                    w1m=wallby(W1);moved=(w1m['a'][0]-w1['a'][0])*n[0]+(w1m['a'][1]-w1['a'][1])*n[1]
                    for i in mates:
                        q=ev(OBJ,i);r=rel(q,w1m);name=q['name']
                        check(moved>.25 and q['wallId']==W1 and abs(r['gap'])<.005 and abs(r['along']-r0[i]['along'])<.005 and r['side']==r0[i]['side'],
                              f'стена перенесена на {moved:.2f} м: «{name}» вплотную ({r["gap"]*1000:.1f} мм), вдоль {abs(r["along"]-r0[i]["along"])*1000:.1f} мм',
                              f'стена перенесена на {moved:.2f} м: «{name}» не едет за ней — зазор {r["gap"]*1000:.0f} мм, вдоль {abs(r["along"]-r0[i]["along"])*1000:.0f} мм, сторона {r0[i]["side"]}->{r["side"]}, стена {q["wallId"]}')
                    undo_check(before,'перенос стены')
            except Exception as e:
                page.mouse.up();defect(('W1 moved 0.3 m (towards the wardrobe side): TV and wardrobe follow: сценарий сорвался: '+repr(e))[:300])

            # --- corner b of W1 dragged: W1 shorter and turned
            try:
                g=ev(GRAB,[W1,.6]);page.mouse.click(g['x'],g['y']);page.wait_for_timeout(200);before=snap();w1=wallby(W1)
                sb=scr(w1['b']);tb=scr(toW((0.8-0.7,0.35)));page.mouse.move(*sb);page.mouse.down();page.mouse.move(*tb,steps=10);release()
                w1c=wallby(W1);L1=frame(w1c)[3]
                check(abs(L1-frame(w1)[3])>.3,f'угол стены перетащен: длина {frame(w1)[3]:.2f} -> {L1:.2f} м',f'угол стены не перетащился (длина {L1:.2f})')
                for i in mates:
                    q=ev(OBJ,i);r=rel(q,w1c);hw2=q['size'][0]/2
                    check(q['wallId']==W1 and abs(r['gap'])<.005 and r['rot']<1e-3 and hw2-.005<=r['along']<=L1-hw2+.005,
                          f'угол стены перетащен: «{q["name"]}» вплотную ({r["gap"]*1000:.1f} мм), в пределах стены (вдоль {r["along"]:.2f} из {L1:.2f})',
                          f'угол стены перетащен: «{q["name"]}» зазор {r["gap"]*1000:.0f} мм, поворот {math.degrees(r["rot"]):.1f}°, вдоль {r["along"]:.2f} при длине {L1:.2f} (ширина {2*hw2:.2f}), стена {q["wallId"]}')
                undo_check(before,'перенос угла')
            except Exception as e:
                page.mouse.up();defect(('corner b of W1 dragged: W1 shorter and turned: сценарий сорвался: '+repr(e))[:300])

            # --- W1 deleted
            try:
                g=ev(GRAB,[W1,.6]);page.mouse.click(g['x'],g['y']);page.wait_for_timeout(200);before=snap()
                blur();page.keyboard.press('Delete');page.wait_for_timeout(300);ids={w['id']:w for w in ev(WALLS)}
                if W1 in ids: defect('стена не удалилась клавишей Delete')
                for i in mates:
                    q=ev(OBJ,i)
                    if q['mount']=='wall' and q['wallId'] in ids:
                        r=rel(q,ids[q['wallId']]);check(abs(r['gap'])<.005 and r['rot']<1e-3,f'стена удалена: «{q["name"]}» на ближайшей стене {q["wallId"]}, зазор {r["gap"]*1000:.1f} мм',
                                                        f'стена удалена: «{q["name"]}» на {q["wallId"]} с зазором {r["gap"]*1000:.0f} мм')
                    elif q['mount']=='floor' and abs(q['position'][1])<1e-9: ok(f'стена удалена: «{q["name"]}» на полу, сообщение: {ev(TOAST)}')
                    else: defect(f'стена удалена: «{q["name"]}» висит — mount {q["mount"]}, wallId {q["wallId"]} (стены нет), высота {q["position"][1]:.2f}')
                undo_check(before,'удаление стены')
            except Exception as e:
                page.mouse.up();defect(('W1 deleted: сценарий сорвался: '+repr(e))[:300])

            # --- resize handle of the wall-mounted TV: a side handle pulled 0.3 m along W1 widens it, the other side stays, the back stays on the wall
            try:
                ev("id=>window.roomPlan.scene.select({type:'object',id})",tv);page.wait_for_timeout(300)
                o=ev(OBJ,tv);w1=wallby(W1);a,u,n,L=frame(w1);r0=rel(o,w1);hs=ev(RHANDLES) or []
                side=[h for h in hs if h['key'] in ('1,0','-1,0')]
                if len(side)!=2: raise RuntimeError(f'нет боковых ручек: {[h["key"] for h in hs]}')
                h=max(side,key=lambda h:(h['p'][0]-a[0])*u[0]+(h['p'][2]-a[1])*u[1])  # the side towards b: W1 has room there
                if not ev(FREE,[h['x'],h['y']]): raise RuntimeError('боковая ручка закрыта')
                q=[h['p'][0]+u[0]*.3,h['p'][1],h['p'][2]+u[1]*.3];tq=ev(PROJ,q);before=snap()
                page.mouse.move(h['x'],h['y']);page.mouse.down();page.mouse.move(tq[0],tq[1],steps=10);release()
                o2=ev(OBJ,tv);r=rel(o2,wallby(W1))
                dw=o2['size'][0]-o['size'][0];fixed=(r['along']-o2['size'][0]/2)-(r0['along']-o['size'][0]/2)
                check(o2['wallId']==W1 and abs(dw-.3)<=.01 and abs(fixed)<=.01 and abs(r['gap'])<=.001 and r['side']==r0['side'] and r['rot']<1e-3,
                      f'ручка размера навесного ТВ: ширина {o["size"][0]:.3f}->{o2["size"][0]:.3f} (+{dw*100:.1f} см при сдвиге 30 см), противоположная сторона {fixed*1000:+.1f} мм, задник у стены {r["gap"]*1000:.1f} мм, wallId {W1}',
                      f'ручка размера навесного ТВ: ширина +{dw*100:.1f} см (ждали 30±1), противоположная сторона {fixed*1000:+.1f} мм, зазор {r["gap"]*1000:.1f} мм, сторона {r0["side"]}->{r["side"]}, wallId {o2["wallId"]}')
                undo_check(before,'ручка размера')
            except Exception as e:
                page.mouse.up();defect(('resize handle of the wall-mounted TV: сценарий сорвался: '+repr(e))[:300])

            # --- save -> reload
            keep={i:ev(OBJ,i) for i in mates+([cad] if cad else [])}
            page.click('#save-button');page.wait_for_function("()=>document.querySelector('#save-state').textContent==='Сохранено на сервере'",timeout=60000)
            page.reload(wait_until='domcontentloaded');page.wait_for_function(LOADED,timeout=120000)
            for i,o in keep.items():
                q=ev(OBJ,i);d=max(abs(q['position'][k]-o['position'][k]) for k in range(3)) if q else 9
                check(q and q['wallId']==o['wallId'] and d<=.001,f'сохранение и перезагрузка: «{o["name"]}» wallId {o["wallId"]}, место ±{d*1000:.2f} мм',
                      f'сохранение и перезагрузка: «{o["name"]}» wallId {q and q["wallId"]} (было {o["wallId"]}), место {d*1000:.1f} мм')
            if errors: defect('ошибки страницы: '+'; '.join(errors[:3]))
            print(f'defects: {len(defects)}')
            if defects: print('WALLMOUNT UI FAIL');sys.exit(1)
            print('WALLMOUNT UI OK')
        finally: browser.close()

if __name__=='__main__': main()
