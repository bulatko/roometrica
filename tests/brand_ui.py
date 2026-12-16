#!/usr/bin/env python3
"""Branded interface in Chrome (Roometrica, AIRI 5 лет, AIJ 2026 palette): what can be checked without eyes, plus shots.

  brand_ui.py URL SLUG [SHOTS_DIR]

Checks: the name in the titles and in both headers, the AIRI logo is loaded and stands right of the name on one line,
Inter is loaded and rendered, the palette tokens are in :root, the library is open by default and the button
above the scene closes it (the scene takes exactly the width of the library) and opens it back.
Shots (for the eyes): projects screen, header close-up, editor 3D, library open, plan 2D, export dialog.
"""
import os, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
ASSETS = "()=>window.roomPlan.scene.pendingAssets.size===0"
PALETTE = {'--dark-blue': '#161c27', '--green': '#005a60', '--teal': '#2fbead', '--light-teal': '#84e0d5', '--paper': '#f2eee9',
           '--ivory': '#e9e3d8', '--grey': '#909393', '--neon-teal': '#3debcb'}
HEADER = """(root)=>{const h=document.querySelector(root+' .topbar'),r=e=>{const b=e.getBoundingClientRect();return {x:b.left,y:b.top,w:b.width,h:b.height,cy:b.top+b.height/2}};
  const brand=h.querySelector('.brand'),logo=h.querySelector('.airi-logo');
  return {bar:r(h),brand:r(brand),logo:r(logo),text:brand.textContent,loaded:logo.complete&&logo.naturalWidth>0,src:logo.getAttribute('src'),
          bg:getComputedStyle(h).backgroundColor,dividers:[...h.querySelectorAll('.top-divider')].map(r)}}"""


def fail(msg):
    print('BRAND UI FAIL: ' + msg); sys.exit(1)


def ok(msg):
    print('ok ' + msg)


def header(page, root, where):
    h = page.evaluate(HEADER, root)
    if h['text'] != 'roometrica': fail(f'{where}: имя в шапке «{h["text"]}», нужно «roometrica»')
    if not h['loaded']: fail(f'{where}: логотип AIRI не загрузился ({h["src"]})')
    if h['logo']['h'] < 36 or h['logo']['w'] < 80: fail(f'{where}: логотип AIRI мал: {h["logo"]}')
    if not h['brand']['x'] + h['brand']['w'] < h['logo']['x']: fail(f'{where}: логотип не справа от имени: {h["brand"]} {h["logo"]}')
    between = [d for d in h['dividers'] if h['brand']['x'] + h['brand']['w'] <= d['x'] <= h['logo']['x']]
    if len(between) != 1: fail(f'{where}: между именем и логотипом нужна одна черта, их {len(between)}')
    if abs(h['brand']['cy'] - h['bar']['cy']) > 3 or abs(h['logo']['cy'] - h['bar']['cy']) > 3: fail(f'{where}: имя и логотип не по центру шапки: {h}')
    if h['bg'] != 'rgb(22, 28, 39)': fail(f'{where}: фон шапки {h["bg"]}, нужен Dark Blue #161C27')
    ok(f'{where}: «roometrica | AIRI 5 лет», логотип {h["logo"]["w"]:.0f}×{h["logo"]["h"]:.0f} px, шапка Dark Blue')


def main():
    url, slug = sys.argv[1], sys.argv[2]; shots = sys.argv[3] if len(sys.argv) > 3 else None
    if shots: os.makedirs(shots, exist_ok=True)
    def shot(page, name, **kw):
        if shots: page.screenshot(path=os.path.join(shots, name), **kw)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        try:
            page = browser.new_page(viewport={'width': 1600, 'height': 900}, device_scale_factor=2); errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            failed = []; page.on('response', lambda r: failed.append(f'{r.status} {r.url}') if r.status >= 400 else None)
            page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector(f'[data-open="demo-{slug}"]', timeout=60000)
            page.evaluate('()=>document.fonts.ready.then(()=>true)'); page.wait_for_timeout(500)

            # the first screen: projects
            if page.title() != 'Roometrica — проекты': fail(f'заголовок экрана проектов «{page.title()}»')
            header(page, '#projects-screen', 'экран проектов')
            fonts = page.evaluate("()=>[...document.fonts].filter(f=>f.status==='loaded').map(f=>f.family.replace(/\"/g,'')+' '+f.weight).sort()")
            if not {'Inter 400', 'Inter 500', 'Inter 600'} <= set(fonts): fail(f'Inter 400/500/600 не загружен: {fonts}')
            family = page.evaluate("()=>getComputedStyle(document.body).fontFamily")
            if not family.startswith('Inter'): fail(f'шрифт страницы {family}')
            ok(f'шрифт: {", ".join(fonts)}; страница — {family.split(",")[0]}')
            tokens = page.evaluate("(names)=>Object.fromEntries(names.map(n=>[n,getComputedStyle(document.documentElement).getPropertyValue(n).trim().toLowerCase()]))", list(PALETTE))
            if tokens != PALETTE: fail(f'палитра в :root: {tokens}')
            ok('палитра AIJ 2026 в :root: ' + ' '.join(f'{k[2:]} {v}' for k, v in tokens.items()))
            shot(page, '01_projects.png')
            shot(page, '00_header.png', clip={'x': 0, 'y': 0, 'width': 800, 'height': 76})

            # the editor
            page.click(f'[data-open="demo-{slug}"]'); page.wait_for_function(LOADED, timeout=120000); page.wait_for_function(ASSETS, timeout=300000, polling=500)
            page.wait_for_timeout(1500)
            if not page.title().endswith(' — Roometrica'): fail(f'заголовок проекта «{page.title()}»')
            header(page, 'body >', 'редактор')
            width = "()=>document.querySelector('#scene canvas').getBoundingClientRect().width"
            lib = page.locator('.library'); toggle = page.locator('#library-toggle')
            # the library is open by default (Bulat 17.11: «левая панель должна быть открыта, правая — закрыта»); the button closes and reopens it
            if not lib.is_visible() or toggle.get_attribute('aria-pressed') != 'true': fail('библиотека закрыта при открытии проекта')
            w0 = page.evaluate(width); lw = page.evaluate("()=>document.querySelector('.library').getBoundingClientRect().width")
            if not page.locator('.catalog-item').first.is_visible(): fail('каталог мебели не виден в открытой библиотеке')
            shot(page, '02_editor_3d.png'); shot(page, '03_library_open.png')
            toggle.click(); page.wait_for_timeout(600)
            if lib.is_visible() or toggle.get_attribute('aria-pressed') != 'false': fail('кнопка «Библиотека» не закрыла библиотеку')
            w1 = page.evaluate(width)
            if abs((w1 - w0) - lw) > 2 or lw < 150: fail(f'сцена не забрала ширину библиотеки: {w0} -> {w1}, библиотека {lw}')
            toggle.click(); page.wait_for_timeout(600)
            if not lib.is_visible() or abs(page.evaluate(width) - w0) > 2: fail('кнопка «Библиотека» не открыла библиотеку снова')
            ok(f'библиотека: открыта по умолчанию, сцена {w0:.0f} px; закрыта — {w1:.0f} px (библиотека {lw:.0f} px); открыта снова')
            if page.locator('#video-panel-body').is_visible(): page.click('#video-panel-toggle'); page.wait_for_timeout(300)
            page.click('#view-2d'); page.wait_for_timeout(1200)
            shot(page, '04_plan_2d.png')
            page.click('#view-3d'); page.wait_for_timeout(800)
            page.click('#export-button'); page.wait_for_timeout(500)
            shot(page, '05_export.png')
            page.click('#modal-close')
            if errors: fail(f'ошибки страницы: {errors[:3]}')
            if failed: fail(f'не загрузилось: {failed[:5]}')
            print('BRAND UI OK')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
