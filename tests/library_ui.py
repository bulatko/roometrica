#!/usr/bin/env python3
"""The furniture library panel in Chrome: every catalogue item has a card with a loaded 3D picture.

  library_ui.py URL N_CATALOG [--panel PNG] [--cards PNG] [--svg-ok]

Opens the editor with «+ Новый проект», «Все предметы»: N_CATALOG cards, each with <img> from web/library/ that is loaded
(complete, naturalWidth > 0) and shows (no SVG fallback, unless --svg-ok — the state before the 3D previews);
0 console errors / page errors / failed requests. --panel: shot of the library panel; --cards: all card pictures on one sheet.
Last line LIBRARY UI OK or LIBRARY UI FAIL: …
"""
import io, os, sys
from playwright.sync_api import sync_playwright

ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
        '--no-sandbox', '--no-proxy-server']
CARDS = """()=>[...document.querySelectorAll('#catalog .catalog-item')].map(b=>{const i=b.querySelector('.catalog-picture img');
  return {id:b.dataset.id,img:!!i,src:i&&i.getAttribute('src'),ok:!!i&&i.complete&&i.naturalWidth>0,w:i?i.naturalWidth:0,
          svg:!!b.querySelector('.catalog-picture svg'),box:i?i.getBoundingClientRect().width:0}})"""


def fail(msg):
    print('LIBRARY UI FAIL: ' + msg); sys.exit(1)


def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


def main():
    url, n = sys.argv[1], int(sys.argv[2]); svg_ok = '--svg-ok' in sys.argv
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
        page = browser.new_page(viewport={'width': 1600, 'height': 900}, device_scale_factor=2); errors = []
        page.on('pageerror', lambda e: errors.append('pageerror ' + str(e)))
        page.on('console', lambda m: errors.append('console ' + m.text) if m.type == 'error' else None)
        page.on('response', lambda r: errors.append(f'{r.status} {r.url}') if r.status >= 400 else None)
        page.goto(url, wait_until='domcontentloaded'); page.wait_for_selector('#new-project', timeout=60000)
        page.click('#new-project')
        page.wait_for_function("()=>document.querySelector('#projects-screen').hidden&&document.querySelectorAll('#catalog .catalog-item').length>0", timeout=60000)
        if page.inner_text('#category-title').strip() != 'Все предметы': fail('открыта не категория «Все предметы»')
        page.wait_for_function("()=>[...document.querySelectorAll('#catalog .catalog-picture img')].every(i=>i.complete)", timeout=60000)
        page.wait_for_timeout(500)
        cards = page.evaluate(CARDS)
        if len(cards) != n: fail(f'карточек {len(cards)}, в каталоге {n}')
        print(f'ok «Все предметы»: {len(cards)} карточек = каталог')
        if not svg_ok:
            bad = [c['id'] for c in cards if not c['ok'] or c['svg']]
            if bad: fail(f'картинка не загружена или показан SVG: {bad}')
            if any(not c['src'].startswith('/web/library/') for c in cards): fail('картинка не из web/library/')
            print(f"ok у всех {len(cards)} карточек загружена картинка web/library/<id>.png (naturalWidth {min(c['w'] for c in cards)}–{max(c['w'] for c in cards)} px, на экране {cards[0]['box']:.0f} px)")
            # the category filter keeps the pictures: «Кресла» shows its 2 cards with images
            page.click('[data-category="Кресла"]'); page.wait_for_timeout(300)
            sub = page.evaluate(CARDS)
            if not sub or not all(c['img'] for c in sub): fail('в категории «Кресла» нет картинок')
            page.click('[data-category="Все"]'); page.wait_for_function("()=>[...document.querySelectorAll('#catalog .catalog-picture img')].every(i=>i.complete)"); page.wait_for_timeout(300)
            print(f'ok категория «Кресла»: {len(sub)} карточки с картинками')
        if arg('--panel'):  # the library scrolled to «Все предметы»: the heading and the first rows of cards
            page.evaluate("()=>document.querySelector('#category-title').scrollIntoView({block:'start'})"); page.wait_for_timeout(300)
            page.locator('.library').screenshot(path=arg('--panel'))
        if arg('--cards'):
            from PIL import Image, ImageDraw
            page.add_style_tag(content='.library-footer{visibility:hidden}')  # the sticky footer covers the cards being shot
            pics = []
            for el in page.locator('#catalog .catalog-item').all():
                el.scroll_into_view_if_needed(); pics.append((el.get_attribute('data-id'), Image.open(io.BytesIO(el.screenshot()))))
            w = max(p.size[0] for _, p in pics); h = max(p.size[1] for _, p in pics); cols = 6
            sheet = Image.new('RGB', (cols * (w + 16) + 16, ((len(pics) + cols - 1) // cols) * (h + 34) + 16), 'white'); d = ImageDraw.Draw(sheet)
            for k, (ident, p) in enumerate(pics):
                x = 16 + (k % cols) * (w + 16); y = 16 + (k // cols) * (h + 34); sheet.paste(p, (x, y)); d.text((x, y + h + 4), ident, fill=(200, 40, 40))
            sheet.save(arg('--cards'))
        browser.close()
    if errors: fail(f'ошибки консоли/сети: {errors[:5]}')
    print('ok ошибок консоли и сети: 0')
    print('LIBRARY UI OK')


if __name__ == '__main__':
    main()
