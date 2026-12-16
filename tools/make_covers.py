"""Covers of the showcase on the projects screen (Bulat 19.11): a frame of the demo video and the CAD model seen by the same
camera at the same moment (web/camview.js trackCamera), composed into one picture <slug>.cover.jpg (1600×1000).
The moment: the grid of rays from the cover's camera (16×10 over the part where the model shows) — the share whose first hit
is furniture (not a wall), more for more distinct objects, less for walls closer than 1.3 m.

Runs against a live server that has the demo archives AND their videos (the Mac), in a headless Chrome with playwright:
  CHROME=~/rp_oracle/bin/chrome ~/rp_oracle/bin/python3 tools/make_covers.py --base http://127.0.0.1:8765 --out DIR [slug ...]
Slugs default to the showcase list of --showcase (data/demo_project/showcase.json). A showcase item may pin its moment
with "coverTime" (seconds) and, in a demo of several records (the office), "coverRecord" (record id); otherwise the moment is chosen by a score over the camera track (every 0.5 s, the first and last
4 % left out, see below); a camera looking at the floor or the ceiling and a fast-turning camera (motion blur in the
video) are penalised.

Composition: a landscape video — the video and the model aligned pixel to pixel (same pose, same intrinsics, scaled to the
cover), the video on the left, the model on the right, a slanted white seam between them; a portrait video (the office,
280×504) — the model fills the cover with the same camera and a wider sensor (fx, fy kept, principal point moved), the
video frame set into it as a framed window exactly where it sits in that wider view.
Writes <slug>.cover.jpg and <slug>.cover.json (time, score, composition) into --out; nothing else."""
import argparse
import base64
import io
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from playwright.sync_api import sync_playwright

W, H = 1600, 1000  # the cover
SS = 2  # the model is rendered SS times larger and scaled down (cleaner edges than the renderer's MSAA alone)
SEAM = .5, .11  # landscape: the seam's middle at x=.5·W, its top leaning .11·W to the right of its bottom
INSET_X = .1  # portrait: the video window's left edge at .1·W
ARGS = ['--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--no-sandbox', '--no-proxy-server',
        '--autoplay-policy=no-user-gesture-required', '--mute-audio']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"

# In the page: the best moment of the track by the score described above. Modules by the same URLs the page imported
# (the import map resolves 'three' to this file), so THREE is the page's own instance.
SCORE_JS = """async({pinned,K,x0,rec,step})=>{
  const THREE=await import('/web/vendor/three/build/three.module.js'),{trackCamera,trackPose}=await import('/web/camview.js');
  const cv=window.roomPlan.camview,rs=cv.rs,f0=rec?window.roomPlan.project.recordings.find(r=>r.id===rec).cameraTrack:cv.track;
  const track={...f0,intrinsics:K},f=track.frames;
  const t0=f[0].t,t1=f[f.length-1].t,cam=new THREE.PerspectiveCamera();
  rs.scene.updateMatrixWorld(true);
  const items=[];for(const o of rs.furniture.children){const b=new THREE.Box3().setFromObject(o);if(!b.isEmpty())items.push({o,b})}
  const arch=[];rs.architecture?.traverse(m=>{if(m.isMesh)arch.push(m)});
  const owner=new Map();for(const {o} of items)o.traverse(m=>owner.set(m,o));
  const ray=new THREE.Raycaster(),fwd=new THREE.Vector3(),frustum=new THREE.Frustum(),pm=new THREE.Matrix4(),ndc=new THREE.Vector2();
  const NX=16,NY=10;
  // The rays of a NX×NY grid over the part of the cover where the model shows (x from x0 of the width): what each hits first.
  const score=t=>{
    trackCamera(track,t,cam);pm.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);frustum.setFromProjectionMatrix(pm);
    cam.getWorldDirection(fwd);
    const near=items.filter(({b})=>frustum.intersectsBox(b)&&b.distanceToPoint(cam.position)<12).map(({o})=>o),targets=[...near,...arch];
    let furn=0,close=0;const seen=new Set(),dist=[];
    for(let j=0;j<NY;j++)for(let i=0;i<NX;i++){
      ndc.set(2*(x0+(1-x0)*(i+.5)/NX)-1,1-2*(j+.5)/NY);ray.setFromCamera(ndc,cam);ray.far=40;
      const hit=ray.intersectObjects(targets,true)[0];if(!hit)continue;dist.push(hit.distance);
      let o=hit.object;while(o&&!owner.has(o))o=o.parent;
      if(o){furn++;seen.add(owner.get(o))}else if(hit.distance<1.3)close++;
    }
    const n=NX*NY,a=trackPose(track,Math.max(t0,t-.2)).q,b=trackPose(track,Math.min(t1,t+.2)).q,turn=a.angleTo(b)*180/Math.PI;
    dist.sort((p,q)=>p-q);const depth=dist.length?dist[dist.length>>1]:0;  // a room seen across, not a cupboard up close
    let s=(furn/n)*(1+Math.min(seen.size,16)/4)*(1-close/n)*Math.max(.35,Math.min(1.2,depth/3.5));
    if(Math.abs(fwd.y)>.55)s*=.5;
    return {t,score:s/(1+turn/6),furniture:Math.round(100*furn/n),objects:seen.size,closeWall:Math.round(100*close/n),depth:Math.round(depth*10)/10,turn:Math.round(turn*10)/10,pitch:Math.round(Math.asin(fwd.y)*180/Math.PI)};
  };
  if(pinned!=null)return {best:score(pinned),pinned:true};
  const span=t1-t0,all=[];
  for(let t=t0+.04*span;t<=t1-.04*span;t+=step)all.push(score(t));
  all.sort((p,q)=>q.score-p.score);
  const top=[];for(const c of all)if(top.length<6&&top.every(o=>Math.abs(o.t-c.t)>3))top.push(c);  // distinct moments, for a pin
  return {best:all[0],top,samples:all.length,items:items.length,arch:arch.length};
}"""

# In the page: the video frame at t (native size, PNG) and the model with the camera of t and intrinsics K (PNG of K's size).
SHOT_JS = """async({t,K})=>{
  const THREE=await import('/web/vendor/three/build/three.module.js'),{trackCamera}=await import('/web/camview.js');
  const cv=window.roomPlan.camview,rs=cv.rs,v=document.querySelector('#video-panel video');
  v.pause();
  await new Promise(res=>{const done=()=>{v.removeEventListener('seeked',done);res()};v.addEventListener('seeked',done);v.currentTime=t;setTimeout(res,8000)});
  await new Promise(res=>{if(v.requestVideoFrameCallback){v.requestVideoFrameCallback(()=>res());setTimeout(res,1500)}else setTimeout(res,500)});
  const vc=document.createElement('canvas');vc.width=v.videoWidth;vc.height=v.videoHeight;vc.getContext('2d').drawImage(v,0,0);
  const video=vc.toDataURL('image/png');
  const r=rs.renderer,ratio=r.getPixelRatio(),size=r.getSize(new THREE.Vector2());
  cv.t=t;r.setPixelRatio(1);r.setSize(K.width,K.height,false);
  trackCamera({...cv.track,intrinsics:K},t,rs.camera);r.render(rs.scene,rs.camera);
  const model=r.domElement.toDataURL('image/png');
  r.setPixelRatio(ratio);r.setSize(size.x,size.y,false);rs.resize?.();rs.dirty=true;
  return {video,model,videoSize:[v.videoWidth,v.videoHeight],duration:v.duration};
}"""


def png(data_url):
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(',', 1)[1]))).convert('RGB')


def placement(k):
    """-> (mode, s, ox, oy): the video (intrinsics pixels k.width×k.height) scaled by s at (ox, oy) of the cover."""
    if k['width'] >= k['height']:  # cover-fill, centred: the same crop for the video and the model
        s = max(W / k['width'], H / k['height'])
        return 'wipe', s, (W - k['width'] * s) / 2, (H - k['height'] * s) / 2
    s = H * .86 / k['height']  # portrait: a window 86 % of the cover's height, the model around it
    return 'window', s, W * INSET_X, (H - k['height'] * s) / 2


def model_intrinsics(k, s, ox, oy, ss=SS):
    return {'width': W * ss, 'height': H * ss, 'fx': k['fx'] * s * ss, 'fy': k['fy'] * s * ss,
            'cx': (k['cx'] * s + ox) * ss, 'cy': (k['cy'] * s + oy) * ss}


def compose(mode, s, ox, oy, k, video, model):
    model = model.resize((W, H), Image.LANCZOS)
    vw, vh = round(k['width'] * s), round(k['height'] * s)
    frame = video.resize((vw, vh), Image.LANCZOS)
    if mode == 'wipe':
        out = model.copy()
        mask = Image.new('L', (W, H), 0)
        x_mid, lean = SEAM[0] * W, SEAM[1] * W
        top, bottom = x_mid + lean / 2, x_mid - lean / 2
        ImageDraw.Draw(mask).polygon([(0, 0), (top, 0), (bottom, H), (0, H)], fill=255)
        layer = Image.new('RGB', (W, H))
        layer.paste(frame, (round(ox), round(oy)))
        out.paste(layer, (0, 0), mask)
        d = ImageDraw.Draw(out)
        d.line([(top, -2), (bottom, H + 2)], fill=(255, 255, 255), width=6)
        return out
    out = model.copy()
    x, y, border = round(ox), round(oy), 8
    shadow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(shadow).rectangle([x - border + 10, y - border + 14, x + vw + border + 10, y + vh + border + 14], fill=110)
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    out.paste(Image.new('RGB', (W, H), (22, 28, 39)), (0, 0), shadow)
    ImageDraw.Draw(out).rectangle([x - border, y - border, x + vw + border - 1, y + vh + border - 1], fill=(255, 255, 255))
    out.paste(frame, (x, y))
    return out


def showcase_items(path):
    try: data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    return {i['slug']: i for i in data.get('items', []) if isinstance(i, dict) and i.get('slug')}


def make(pg, base, slug, out, pinned, pin_rec, log):
    t_start = time.time()
    pg.goto(f'{base}/?project=demo-{slug}', wait_until='domcontentloaded')
    pg.wait_for_function(LOADED, timeout=240000)
    pg.evaluate("()=>window.roomPlan.replay?.skip?.()")
    pg.wait_for_function("()=>!window.roomPlan.replay", timeout=60000)
    pg.wait_for_function("()=>window.roomPlan.scene.pendingAssets.size===0", timeout=240000)
    pg.evaluate("()=>{const p=document.querySelector('#video-panel');p.hidden=false;p.classList.remove('collapsed');window.roomPlan.camview?.show()}")
    pg.wait_for_function("()=>{const c=window.roomPlan.camview;return c&&c.track&&c.rs.project&&!c.stale&&c.rs.pendingAssets.size===0}", timeout=240000)
    pg.wait_for_function("()=>{const v=document.querySelector('#video-panel video');return v&&v.readyState>=1&&v.videoWidth>0}", timeout=120000)
    # several records (the office: 28 videos, each with its camera track): every one is scored, the best is shown
    recs = pg.evaluate("()=>{const R=window.roomPlan.project.recordings;return Array.isArray(R)&&R.length>1?R.filter(r=>r.cameraTrack?.frames?.length&&r.video?.file).map(r=>r.id):[]}")
    if pin_rec: recs = [r for r in recs if r == pin_rec] or recs
    pick = None
    for rec in recs or [None]:
        k = pg.evaluate("(rec)=>(rec?window.roomPlan.project.recordings.find(r=>r.id===rec).cameraTrack:window.roomPlan.camview.track).intrinsics", rec)
        mode, s, ox, oy = placement(k)
        # the score looks where the model shows: right of the seam's leftmost point for the wipe, the whole cover for the window
        p = pg.evaluate(SCORE_JS, {'pinned': pinned, 'K': model_intrinsics(k, s, ox, oy, 1), 'x0': SEAM[0] - SEAM[1] / 2 if mode == 'wipe' else 0,
                                   'rec': rec, 'step': 1.0 if len(recs) > 1 else .5})
        p['record'] = rec
        if pick is None or p['best']['score'] > pick['best']['score']: pick, place = p, (k, mode, s, ox, oy)
    k, mode, s, ox, oy = place
    t = pick['best']['t']
    if pick['record']:
        pg.evaluate("(rec)=>{const sel=document.querySelector('#record-select');sel.value=rec;sel.dispatchEvent(new Event('change'))}", pick['record'])
        pg.wait_for_function("(rec)=>{const c=window.roomPlan.camview,r=window.roomPlan.project.recordings.find(x=>x.id===rec),v=document.querySelector('#video-panel video');"
                             "return c&&c.track&&c.track.frames===r.cameraTrack.frames&&v&&v.readyState>=1&&v.videoWidth>0&&decodeURIComponent(v.currentSrc).endsWith(r.video.file)}", arg=pick['record'], timeout=120000)
    shot = pg.evaluate(SHOT_JS, {'t': t, 'K': model_intrinsics(k, s, ox, oy)})
    cover = compose(mode, s, ox, oy, k, png(shot['video']), png(shot['model']))
    cover.save(out / f'{slug}.cover.jpg', quality=88, optimize=True, progressive=True)
    info = {'slug': slug, 'time': round(t, 2), 'record': pick['record'], 'mode': mode, 'pick': pick, 'videoSize': shot['videoSize'],
            'size': [W, H], 'seconds': round(time.time() - t_start, 1), 'log': log[:20]}
    (out / f'{slug}.cover.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('slugs', nargs='*')
    ap.add_argument('--base', default='http://127.0.0.1:8765')
    ap.add_argument('--out', required=True)
    ap.add_argument('--showcase', default=str(Path(__file__).resolve().parent.parent / 'data' / 'demo_project' / 'showcase.json'))
    ap.add_argument('--time', action='append', default=[], metavar='SLUG=SECONDS', help='pin the moment (over the showcase\'s coverTime)')
    ap.add_argument('--record', action='append', default=[], metavar='SLUG=RECORD_ID', help='pin the record of a multi-record demo (over coverRecord)')
    a = ap.parse_args()
    times = {k: float(v) for k, _, v in (x.partition('=') for x in a.time)}
    recs = {k: v for k, _, v in (x.partition('=') for x in a.record)}
    items = showcase_items(a.showcase)
    slugs = a.slugs or list(items)
    if not slugs: sys.exit('no slugs: name them or give --showcase')
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    failed = 0
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=ARGS)
        for slug in slugs:
            log = []
            pg = b.new_page(viewport={'width': 1600, 'height': 1000})
            pg.on('console', lambda m: log.append(f'console.{m.type}: {m.text[:200]}') if m.type == 'error' else None)
            pg.on('pageerror', lambda e: log.append(f'pageerror: {str(e)[:200]}'))
            try:
                info = make(pg, a.base.rstrip('/'), slug, out, times.get(slug, items.get(slug, {}).get('coverTime')),
                            recs.get(slug, items.get(slug, {}).get('coverRecord')), log)
                print(json.dumps({k: info[k] for k in ['slug', 'time', 'record', 'mode', 'seconds']} | {'score': info['pick']['best']}, ensure_ascii=False), flush=True)
            except Exception as e:  # one demo failing leaves the others
                failed += 1
                print(json.dumps({'slug': slug, 'error': str(e)[:400], 'log': log[:10]}, ensure_ascii=False), flush=True)
            finally:
                pg.close()
        b.close()
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
