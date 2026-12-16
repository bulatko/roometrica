"""«Повтор обработки» frames the whole scene in the free part of the screen (Bulat 19.11 «маленькие сцены частично закрыты»).

usage: replay_fit_ui.py URL SLUGS(comma; «slug!» = no replay expected) SIZES(WxH,comma) [SHOT_PREFIX]

For each project and window size: open «/», click the showcase card, and on every animation frame of the replay measure
  act2 — act 2 after all the points are shown: the replay's cloud (all its points) and the camera path,
  act3 — act 3 after the furniture has grown: the visible meshes of the walls/floors and the furniture,
  end  — 2 s after the replay is over: the same, the editor's camera (its controls enabled again);
the 8 corners of the 3D box of that content projected through the scene's camera onto the screen. The free part = the scene's
rectangle less every visible absolute/fixed element over it (the outermost one; transparent layers covering ≥ 90 % of the scene
are layers, not panels), each cut off by the side strip that keeps the most area. Pass: in every measured frame the picture lies
inside the free part with a margin ≥ 4 % of its side on each side and spans ≥ 45 % of it along one side; console errors 0.
Prints «ok …» / «FAIL …» per moment and REPLAY FIT OK / REPLAY FIT FAIL last; shots SHOT_PREFIX_<slug>_<moment>.jpg (first size only).
"""
import json, os, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server', '--mute-audio', '--autoplay-policy=no-user-gesture-required']
MARGIN, FILL = .04, .45
SLOW = float(os.environ.get('FIT_SLOW', '2'))  # software WebGL draws ~1 frame/s, the holds last 2–3 s: while a measured moment is near, the replay's clock runs SLOW× slower
# the page's performance.now (the replay's only clock) with a rate the monitor sets: continuous and monotonic, 1 outside the measured windows
CLOCK = '(()=>{const now=performance.now.bind(performance);let r0=now(),v0=r0,k=1;window.__fitRate=x=>{const r=now();v0+=(r-r0)/k;r0=r;k=x};performance.now=()=>v0+(now()-r0)/k})()'

MONITOR = r"""()=>{
const rp=window.roomPlan,S=rp.scene,V=S.camera.position.constructor,F=window.__fit={seen:{},worst:{},frames:{},errors:[]};
const free=()=>{const c=S.el.getBoundingClientRect(),r={left:0,top:0,right:c.width,bottom:c.height},all=[];
  for(const e of document.querySelectorAll('body *')){if(e.contains(S.el)||S.el.contains(e))continue;const s=getComputedStyle(e);
    if(!['absolute','fixed','sticky'].includes(s.position)||s.display==='none'||s.visibility!=='visible'||+s.opacity<.05)continue;
    const b=e.getBoundingClientRect();if(b.width<8||b.height<8)continue;
    const ix=Math.min(b.right,c.right)-Math.max(b.left,c.left),iy=Math.min(b.bottom,c.bottom)-Math.max(b.top,c.top);if(ix<=0||iy<=0)continue;
    if(ix*iy>=.9*c.width*c.height)continue;  // a layer over the whole scene (the replay's), not a panel
    all.push([e,b])}
  const panels=all.filter(([e])=>!all.some(([o])=>o!==e&&o.contains(e)));
  for(const [e,b] of panels){const o={left:b.left-c.left,top:b.top-c.top,right:b.right-c.left,bottom:b.bottom-c.top};
    if(o.right<=r.left||o.left>=r.right||o.bottom<=r.top||o.top>=r.bottom)continue;
    const cuts=[{...r,left:o.right},{...r,right:o.left},{...r,top:o.bottom},{...r,bottom:o.top}],area=q=>Math.max(0,q.right-q.left)*Math.max(0,q.bottom-q.top);
    Object.assign(r,cuts.reduce((m,q)=>area(q)>area(m)?q:m))}
  return {r,w:c.width,h:c.height,panels:panels.map(([e])=>e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+[...e.classList].map(k=>'.'+k).join(''))}};
const corners=(lo,hi)=>{const out=[];for(const x of [lo[0],hi[0]])for(const y of [lo[1],hi[1]])for(const z of [lo[2],hi[2]])out.push(new V(x,y,z));return out};
const grow=(b,v)=>{for(let k=0;k<3;k++){b[0][k]=Math.min(b[0][k],v[k]);b[1][k]=Math.max(b[1][k],v[k])}};
const content=moment=>{const b=[[Infinity,Infinity,Infinity],[-Infinity,-Infinity,-Infinity]];
  if(moment==='act2'){const R=S._replay,p=R.cloud.geometry.getAttribute('position');for(let i=0;i<p.count;i++)grow(b,[p.getX(i),p.getY(i),p.getZ(i)]);for(const f of R.track.frames)grow(b,f.p)}
  else for(const g of [S.architecture,S.furniture]){g.updateMatrixWorld(true);g.traverse(o=>{if(!o.isMesh||!o.geometry)return;for(let a=o;a;a=a.parent)if(!a.visible)return;
    o.geometry.computeBoundingBox();const bb=o.geometry.boundingBox;for(const v of corners(bb.min.toArray(),bb.max.toArray()))grow(b,v.applyMatrix4(o.matrixWorld).toArray())})}
  return b[0][0]<=b[1][0]?b:null};
F.measure=moment=>{const b=content(moment);if(!b)return {moment,error:'нет содержимого'};const fr=free(),cam=S.activeCamera||S.camera;cam.updateMatrixWorld();
  let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity,behind=0;
  for(const v of corners(b[0],b[1])){if(v.clone().applyMatrix4(cam.matrixWorldInverse).z>-cam.near)behind++;v.project(cam);const sx=(v.x+1)/2*fr.w,sy=(1-v.y)/2*fr.h;x0=Math.min(x0,sx);x1=Math.max(x1,sx);y0=Math.min(y0,sy);y1=Math.max(y1,sy)}
  const r=fr.r,rw=r.right-r.left,rh=r.bottom-r.top;
  return {moment,behind,free:[r.left,r.top,r.right,r.bottom].map(Math.round),scene:[fr.w,fr.h],panels:fr.panels,box:[x0,y0,x1,y1].map(Math.round),
    margin:Math.min((x0-r.left)/rw,(r.right-x1)/rw,(y0-r.top)/rh,(r.bottom-y1)/rh),fill:Math.max((x1-x0)/rw,(y1-y0)/rh),controls:S.controls.enabled}};
F.keep=m=>{F.frames[m.moment]=(F.frames[m.moment]||0)+1;F.seen[m.moment]||=m;const w=F.worst[m.moment];
  if(m.error||m.behind){F.worst[m.moment]=m;return}if(w&&(w.error||w.behind))return;
  if(!w||m.margin<w.margin)F.worst[m.moment]={...m,fill:Math.min(m.fill,w?w.fill:m.fill)};else w.fill=Math.min(w.fill,m.fill)};
const tick=()=>{try{const st=rp.replay?.state?.();
  if(st&&st.act===2&&st.revealed>=st.total&&st.total>0)F.keep(F.measure('act2'));
  if(st&&st.act===3&&st.furnitureProgress>=.999)F.keep(F.measure('act3'));
  if(st)window.__fitRate?.(st.act>=2||st.act===1&&st.phase==='hold'?%SLOW%:1);else window.__fitRate?.(1);  // slow from the hold after act 1 to the end of act 3
  if(st)F.lastAct=st.act;else if(F.lastAct&&!F.over)F.over=performance.now()}catch(e){F.errors.push(String(e))}
  if(!F.over)requestAnimationFrame(tick)};
requestAnimationFrame(tick);
const iv=setInterval(()=>{if(F.over)return clearInterval(iv);const st=rp.replay?.state?.();if(!st)return;  // frames are rare under software WebGL: the replay's own 100 ms timer moves the camera between them
  try{window.__fitRate?.(st.act>=2||st.act===1&&st.phase==='hold'?%SLOW%:1);
   if(st.act===2&&st.revealed>=st.total&&st.total>0)F.keep(F.measure('act2'));if(st.act===3&&st.furnitureProgress>=.999)F.keep(F.measure('act3'))}catch(e){F.errors.push(String(e))}},150)}"""


def one(b, slug, W, H, si, shots):
    """One opening of one project: (printed lines, failures, moments not caught)."""
    out, bad, missed = [], [0], [0]
    say = out.append
    def fail(line):
        out.append(line); bad[0] += 1
    norep = slug.endswith('!'); slug = slug.rstrip('!')
    pg = b.new_page(viewport={'width': W, 'height': H})
    pg.add_init_script(CLOCK)
    errs = []
    pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    tag = f'{slug} {W}x{H}'
    try:
        pg.goto(URL + '/', wait_until='networkidle')
        # the showcase card of the slug (by its cover: with an own saved copy the card opens the copy, its data-open is the copy's id)
        pg.click(f'#showcase-grid .show-card:has(img[src*="/api/showcase/{slug}/cover"])', timeout=60000)
        if norep:  # a project without a replay on opening (canReplay: several levels): it must stay so; its opened view is printed for the record
            pg.wait_for_function("()=>window.roomPlan&&window.roomPlan.project", timeout=120000); pg.wait_for_timeout(8000)
            st = pg.evaluate("()=>({replay:!!window.roomPlan.replay,loading:!document.querySelector('#scene-loading').hidden})")
            pg.evaluate(MONITOR.replace('%SLOW%', str(SLOW))); o = pg.evaluate("()=>window.__fit.measure('end')")
            if st['replay'] or st['loading']:
                fail(f'FAIL {tag}: повтор запустился у проекта без повтора {st}')
            else:
                say(f"ok {tag}: повтора нет (несколько этажей), вид открытия для сведения: поле {o.get('margin', 0)*100:.1f} %, занимает {o.get('fill', 0)*100:.1f} %, свободная {o.get('free')}")
            if errs:
                fail(f'FAIL {tag}: ошибки консоли {len(errs)}: {errs[:3]}')
            else:
                say(f'ok {tag}: ошибок консоли 0')
            pg.close(); return out, bad[0], missed[0]
        pg.wait_for_function("()=>window.roomPlan&&window.roomPlan.project&&window.roomPlan.replay", timeout=120000)
        say(f"   {tag}: открыт «{pg.evaluate('()=>window.roomPlan.project.name')}», стен {pg.evaluate('()=>window.roomPlan.project.walls.length')}")
        pg.evaluate(MONITOR.replace('%SLOW%', str(SLOW)))
        shot = {}
        for _ in range(1500):  # ≤ 300 s
            f = pg.evaluate("()=>({seen:Object.keys(window.__fit.seen),over:!!window.__fit.over})")
            for m in f['seen']:
                if shots and si == 0 and m not in shot:
                    shot[m] = 1; pg.screenshot(path=f'{shots}_{slug}_{m}.jpg', type='jpeg', quality=72)
            if f['over']:
                break
            pg.wait_for_timeout(200)
        else:
            raise RuntimeError('повтор не кончился за 300 с')
        pg.wait_for_timeout(2000)  # 2 s after the end (real time: the editor's own)
        end = pg.evaluate("()=>window.__fit.measure('end')")
        if shots and si == 0:
            pg.screenshot(path=f'{shots}_{slug}_end.jpg', type='jpeg', quality=72)
        F = pg.evaluate("()=>({worst:window.__fit.worst,frames:window.__fit.frames,errors:window.__fit.errors})")
    except Exception as e:  # noqa: BLE001
        fail(f'FAIL {tag}: {str(e)[:300]}'); pg.close(); return out, bad[0], missed[0]
    F['worst']['end'] = end; F['frames']['end'] = 1
    for m in ('act2', 'act3', 'end'):
        w = F['worst'].get(m)
        if not w:
            fail(f'FAIL {tag} {m}: момент не застан (кадров 0)'); missed[0] += 1; continue
        why = [w['error']] if w.get('error') else []
        if w.get('behind'): why.append(f"углов рамки за камерой {w['behind']}")
        if w.get('margin', -1) < MARGIN: why.append(f"поле {w['margin']*100:.1f} % < 4 % (рамка {w['box']} в свободной {w['free']})")
        if w.get('fill', 0) < FILL: why.append(f"занимает {w['fill']*100:.1f} % < 45 %")
        if m == 'end' and not w.get('controls'): why.append('управление камерой выключено')
        line = (f"{tag} {m}: кадров {F['frames'].get(m)}, худшее поле {w.get('margin', 0)*100:.1f} %, занимает ≥ {w.get('fill', 0)*100:.1f} %, "
                f"свободная {w.get('free')} из {w.get('scene')}, панели {','.join(w.get('panels') or []) or '—'}")
        if why:
            fail(f'FAIL {line} — ' + '; '.join(why))
        else:
            say(f'ok {line}')
    if F['errors']:
        fail(f"FAIL {tag}: ошибки монитора {F['errors'][:3]}")
    if errs:
        fail(f'FAIL {tag}: ошибки консоли {len(errs)}: {errs[:3]}')
    else:
        say(f'ok {tag}: ошибок консоли 0')
    pg.close()
    return out, bad[0], missed[0]


def main():
    url, slugs, sizes = sys.argv[1], sys.argv[2].split(','), [tuple(map(int, s.split('x'))) for s in sys.argv[3].split(',')]
    shots = sys.argv[4] if len(sys.argv) > 4 else None
    global URL
    URL = url
    bad = 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        for si, (W, H) in enumerate(sizes):
            for slug in slugs:
                out, n, missed = one(b, slug, W, H, si, shots)
                if n and n == missed:  # only moments not caught (a long stall of software WebGL), no frame out of place: one more opening
                    print(f"   {slug.rstrip('!')} {W}x{H}: момент не застан ({missed}), второй прогон")
                    out, n, missed = one(b, slug, W, H, si, shots)
                print('\n'.join(out), flush=True); bad += n
        b.close()
    print('REPLAY FIT OK' if bad == 0 else f'REPLAY FIT FAIL ({bad})')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
