#!/usr/bin/env python3
"""Library previews: renders every item of roomplan/model.py CATALOG with the production makeFurniture() (web/furniture.js)
in headless Chrome (tools/render_library.html) and writes web/library/<id>.png — the pictures of the «Библиотека» cards.

  render_library.py [--out DIR] [--sheet PNG] [--views front,back,top] [--size 240x200]

  --out DIR     where to write <id>.png (default web/library)
  --sheet PNG   also a contact sheet of all pictures with ids (for the eyes)
  --ids LIST    diagnostic sheet only: these ids
  --views LIST  diagnostic sheet only: several camera angles per item (front = the library angle, back, top); no .png
Needs python3 with playwright and Pillow, Chrome at $CHROME (default /opt/google/chrome/chrome).
"""
import argparse, base64, functools, http.server, io, os, sys, threading
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from roomplan.model import CATALOG  # noqa: E402

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server']
VIEWS = {'front': dict(azimuth=32, elevation=28), 'back': dict(azimuth=212, elevation=28), 'top': dict(azimuth=0, elevation=89),
         'side': dict(azimuth=90, elevation=8)}
CARD_BG = (242, 238, 233)  # --paper, the card background in web/style.css


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def guess_type(self, path):
        return 'text/javascript' if str(path).endswith('.js') else super().guess_type(path)


def serve():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def render(views, size, catalog=CATALOG):
    srv = serve(); errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
            page = browser.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            page.goto(f'http://127.0.0.1:{srv.server_address[1]}/tools/render_library.html')
            page.wait_for_function('()=>window.libraryReady===true', timeout=60000)
            out = {}
            for v in views:
                res = page.evaluate('([c,o])=>renderLibrary(c,o)', [catalog, dict(VIEWS[v], width=size[0], height=size[1])])
                out[v] = {r['id']: Image.open(io.BytesIO(base64.b64decode(r['png'].split(',', 1)[1]))).convert('RGBA') for r in res}
            browser.close()
    finally:
        srv.shutdown()
    if errors: sys.exit('render_library: ошибки страницы: ' + ' | '.join(errors[:5]))
    return out


def sheet(rows, path, cols=6):
    """rows: [(id, [RGBA images])] -> one PNG, every picture on the card background, the id under it."""
    w, h = rows[0][1][0].size; per = len(rows[0][1]); cw = w * per + 8 * (per - 1); ch = h + 18
    img = Image.new('RGB', (cols * (cw + 12) + 12, ((len(rows) + cols - 1) // cols) * (ch + 12) + 12), (255, 255, 255))
    d = ImageDraw.Draw(img)
    for k, (ident, pics) in enumerate(rows):
        x = 12 + (k % cols) * (cw + 12); y = 12 + (k // cols) * (ch + 12)
        for j, p in enumerate(pics):
            bg = Image.new('RGBA', p.size, CARD_BG + (255,)); bg.alpha_composite(p.convert('RGBA'))
            img.paste(bg.convert('RGB'), (x + j * (w + 8), y))
        d.text((x + 2, y + h + 3), ident, fill=(40, 40, 40))
    img.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(ROOT / 'web' / 'library'))
    ap.add_argument('--sheet'); ap.add_argument('--views'); ap.add_argument('--size', default='240x200'); ap.add_argument('--ids', help='diagnostic: only these ids (comma-separated)')
    a = ap.parse_args()
    size = tuple(int(v) for v in a.size.split('x'))
    if a.views:
        views = a.views.split(','); items = [c for c in CATALOG if not a.ids or c['id'] in a.ids.split(',')]; pics = render(views, size, items)
        sheet([(c['id'], [pics[v][c['id']] for v in views]) for c in items], a.sheet or '/tmp/lib_views.png', cols=max(1, 6 // len(views)))
        return
    pics = render(['front'], size)['front']
    os.makedirs(a.out, exist_ok=True)
    for c in CATALOG:
        pics[c['id']].save(os.path.join(a.out, c['id'] + '.png'), 'PNG', optimize=True)
    print(f'render_library: {len(CATALOG)} картинок {size[0]}×{size[1]} -> {a.out}')
    if a.sheet: sheet([(c['id'], [pics[c['id']]]) for c in CATALOG], a.sheet)


if __name__ == '__main__':
    main()
