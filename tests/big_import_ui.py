#!/usr/bin/env python3
"""The loss the review of 7f16f7d found, end to end in headless Chrome: a saved copy A open → «Открыть проект ZIP» of the floor's exported
archive → the server stores a NEW project B and the page shows B (?project=B) → an edit and «Сохранить» change B; A stays byte for byte.

  big_import_ui.py URL DATA_DIR A_ID ZIP OUT_JSON [SHOTS_DIR]

DATA_DIR is the server's ROOMPLAN_DATA_DIR (read here: sha256 of projects/<id>/project.zip before and after). Facts to OUT_JSON; the judge is
tools/check_release.sh (5). A client without the handling of `stored` (web/ of 4342566) keeps A current: the save goes into A — red."""
import hashlib, json, os, platform, re, sys, time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

GL_SOFT = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader']
ARGS = ['--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required', '--mute-audio'] + ([] if platform.system() == 'Darwin' else GL_SOFT)
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None


def main():
    url, data, a_id, zip_path, out = sys.argv[1:6]; shots = sys.argv[6] if len(sys.argv) > 6 else None
    data = Path(data); proj = lambda pid: data / 'projects' / pid / 'project.zip'
    R = {'A': a_id, 'errors': [], 'zipSha': sha(zip_path)}
    before_ids = {d.name for d in (data / 'projects').iterdir() if re.fullmatch(r'[0-9a-f]{12}', d.name)}
    R['shaA0'] = sha(proj(a_id)); page_errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 1000}); page.on('pageerror', lambda e: page_errors.append(str(e)[:300]))
            page.goto(f'{url}?project={a_id}', wait_until='domcontentloaded')
            page.wait_for_function(f"()=>({LOADED})()||!!window.roomPlan?.replay", timeout=300000)
            if page.evaluate('()=>!!window.roomPlan.replay'): page.keyboard.press('Escape')
            page.wait_for_function(LOADED, timeout=300000); page.wait_for_function(ASSETS, timeout=600000, polling=500)
            R['openedA'] = page.evaluate('()=>window.roomPlan.project.name')
            # «Открыть проект ZIP»: the file input of the page, as the button does
            t0 = time.time(); page.set_input_files('#project-file', zip_path)
            deadline = time.time() + 600; new = set()
            while time.time() < deadline:
                new = {d.name for d in (data / 'projects').iterdir() if re.fullmatch(r'[0-9a-f]{12}', d.name)} - before_ids
                if new and page.evaluate(f"()=>window.roomPlan.project&&window.roomPlan.project.name!=={json.dumps(R['openedA'])}"): break
                page.wait_for_timeout(500)
            page.wait_for_function(LOADED, timeout=300000); page.wait_for_function(ASSETS, timeout=900000, polling=500)
            R['importSec'] = round(time.time() - t0, 1); R['newProjects'] = sorted(new)
            b_id = sorted(new)[0] if len(new) == 1 else None; R['B'] = b_id
            R['pageQuery'] = parse_qs(urlsplit(page.url).query).get('project', [None])[0]
            R['shownName'] = page.evaluate('()=>window.roomPlan.project.name')
            R['shownModels'] = page.evaluate("()=>window.roomPlan.project.assets.filter(a=>a.url).length")
            R['shaB0'] = sha(proj(b_id)) if b_id else None; R['sourceB'] = sha(data / 'projects' / b_id / 'source.zip') if b_id else None
            if shots: page.screenshot(path=os.path.join(shots, 'import_B.png'))
            # an edit (the ceiling height in «Пространство») and «Сохранить»
            h0 = page.evaluate('()=>window.roomPlan.project.ceilingHeight')
            page.evaluate("()=>{const i=document.querySelector('#ceiling-height');i.value='3.1';i.dispatchEvent(new Event('input',{bubbles:true}));i.dispatchEvent(new Event('change',{bubbles:true}))}")
            page.wait_for_timeout(500); R['ceiling'] = [h0, page.evaluate('()=>window.roomPlan.project.ceilingHeight')]
            shas = {pid: sha(proj(pid)) for pid in [a_id] + ([b_id] if b_id else [])}
            page.evaluate("()=>document.querySelector('#save-button').click()")
            deadline = time.time() + 300
            while time.time() < deadline and all(sha(proj(pid)) == s for pid, s in shas.items()): page.wait_for_timeout(500)
            page.wait_for_timeout(1500)
            R['shaA1'] = sha(proj(a_id)); R['shaB1'] = sha(proj(b_id)) if b_id else None
            if b_id:
                import zipfile
                with zipfile.ZipFile(proj(b_id)) as z: R['savedCeilingB'] = json.loads(z.read('project.json')).get('ceilingHeight')
            R['pageQueryAfter'] = parse_qs(urlsplit(page.url).query).get('project', [None])[0]
        except Exception as e:
            R['errors'].append(f'{type(e).__name__}: {str(e)[:400]}')
        finally:
            R['pageErrors'] = page_errors[:10]; browser.close()
            Path(out).write_text(json.dumps(R, ensure_ascii=False, indent=1))
    print('BIG IMPORT UI DONE' if not R['errors'] else 'BIG IMPORT UI ERROR: ' + R['errors'][0])


if __name__ == '__main__':
    main()
