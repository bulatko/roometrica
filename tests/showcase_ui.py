"""Chrome check of the showcase on the projects screen (tools/oracle_showcase.sh):
  python3 tests/showcase_ui.py URL EXPECT.json MODE [SHOT_DIR]
EXPECT: {"cards": [{"id", "name", "area"}...], "own": [names of local projects], "foreign": [names that must not show],
         "stats": {"<demo id>": {"area": m², "rooms": n}}}
MODE: home — the screen only (cards, covers, areas, «Мои проекты», no other demo, shots);
      open — besides, every card is clicked on a fresh page: the project loads, its name is the card's, and for the ids of
      "stats" the scene's own figures (#area-stat, #rooms-stat) are checked.
Console errors and page errors anywhere: FAIL. Prints «ok …» lines and SHOWCASE UI OK / SHOWCASE UI FAIL: … (exit 1)."""
import json
import os
import re
import sys
from playwright.sync_api import sync_playwright

URL, EXPECT, MODE = sys.argv[1].rstrip('/'), json.load(open(sys.argv[2], encoding='utf-8')), sys.argv[3]
SHOTS = sys.argv[4] if len(sys.argv) > 4 else None
ARGS = ['--use-angle=swiftshader', '--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader', '--no-sandbox', '--no-proxy-server', '--mute-audio']
LOADED = "()=>window.roomPlan&&window.roomPlan.project&&document.querySelector('#projects-screen').hidden&&document.querySelector('#scene-loading').hidden"
errors = []


def fail(msg):
    print('SHOWCASE UI FAIL: ' + msg, flush=True); sys.exit(1)


def ok(msg):
    print('ok ' + msg, flush=True)


def page(b, w=1600, h=1000):
    pg = b.new_page(viewport={'width': w, 'height': h})
    pg.on('console', lambda m: errors.append(f'console.error {pg.url}: {m.text[:300]}') if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errors.append(f'pageerror {pg.url}: {str(e)[:300]}'))
    return pg


def home(pg):
    pg.goto(URL + '/', wait_until='domcontentloaded')
    pg.wait_for_function("()=>document.querySelectorAll('#showcase-grid .show-card').length>0||document.querySelector('#projects-grid').children.length>0", timeout=60000)
    pg.wait_for_function("()=>[...document.querySelectorAll('#showcase-grid img')].every(i=>i.complete)", timeout=60000)


def state(pg):
    return pg.evaluate("""()=>({
      cards:[...document.querySelectorAll('#showcase-grid .show-card')].map(c=>({id:c.dataset.open,name:c.querySelector('h3')?.textContent,
        sub:c.querySelector('.show-sub')?.textContent||'',area:Number(c.querySelector('.show-area')?.dataset.area),
        areaText:c.querySelector('.show-area')?.textContent,img:c.querySelector('.show-cover img')?.naturalWidth||0,
        imgH:c.querySelector('.show-cover img')?.naturalHeight||0,facts:[...c.querySelectorAll('.show-fact')].map(f=>f.innerText.replace(/\\s+/g,' '))})),
      showcaseHidden:document.querySelector('#showcase')?.hidden??true,
      ownHidden:document.querySelector('#own-projects')?.hidden??false,ownVisible:!!document.querySelector('#own-projects')?.offsetParent,
      ownTitle:document.querySelector('#own-title')?.textContent??null,
      own:[...document.querySelectorAll('#projects-grid .project-card')].map(c=>({id:c.dataset.id,name:c.querySelector('h3')?.textContent})),
      text:document.querySelector('#projects-screen').innerText,
      opens:[...document.querySelectorAll('[data-open]')].map(e=>e.dataset.open)})""")


def main():
  with sync_playwright() as pw:
      b = pw.chromium.launch(executable_path=os.environ.get('CHROME', '/opt/google/chrome/chrome'), args=ARGS)
      pg = page(b)
      home(pg)
      s = state(pg)
      want = EXPECT['cards']
      if s['showcaseHidden']: fail('витрина скрыта')
      got = [(c['id'], c['name']) for c in s['cards']]
      if got != [(c['id'], c['name']) for c in want]: fail(f'карточки витрины: {got}, ожидалось {[(c["id"], c["name"]) for c in want]}')
      ok(f'витрина: {len(got)} карточек по порядку: ' + ', '.join(c['name'] for c in s['cards']))
      for c, w in zip(s['cards'], want):
          if c['img'] < 800: fail(f'{c["name"]}: обложка naturalWidth {c["img"]} < 800')
          if not abs(c['area'] - w['area']) <= .5: fail(f'{c["name"]}: площадь в карточке {c["area"]}, ожидалось {w["area"]} ±0.5')
          if not c['sub']: fail(f'{c["name"]}: нет подзаголовка')
          ok(f'{c["name"]} · {c["sub"]}: обложка {c["img"]}×{c["imgH"]}, площадь {c["areaText"]} (ожидалось {w["area"]}); ' + ' | '.join(c['facts']))
      own = [o['name'] for o in s['own']]
      if EXPECT['own']:
          if s['ownHidden'] or not s['ownVisible'] or s['ownTitle'] != 'Мои проекты': fail(f'раздел «Мои проекты» не виден (hidden={s["ownHidden"]}, заголовок {s["ownTitle"]!r})')
          if sorted(own) != sorted(EXPECT['own']): fail(f'«Мои проекты»: {own}, ожидалось {EXPECT["own"]}')
          ok(f'«Мои проекты»: {own}')
      else:
          if not s['ownHidden'] or s['ownVisible'] or own: fail(f'без сохранённых проектов раздел «Мои проекты» виден (hidden={s["ownHidden"]}, карточек {own})')
          if 'Мои проекты' in s['text']: fail('текст «Мои проекты» на странице без сохранённых проектов')
          ok('сохранённых проектов нет — раздела «Мои проекты» нет')
      extra = [x for x in EXPECT.get('foreign', []) if x in s['text']]
      if extra: fail(f'на странице прочие демо: {extra}')
      stray = [i for i in s['opens'] if i.startswith('demo-') and i not in [c['id'] for c in want]]
      if stray: fail(f'открываемые прочие демо: {stray}')
      ok(f'прочих демо нет (проверены: {EXPECT.get("foreign", [])}; открываемых demo-* вне витрины 0)')
      if SHOTS:
          pg.screenshot(path=os.path.join(SHOTS, 'show_home.png'))
          pg.screenshot(path=os.path.join(SHOTS, 'show_home_full.png'), full_page=True)
          wide = page(b, 1920, 1080); home(wide); wide.screenshot(path=os.path.join(SHOTS, 'show_home_wide.png')); wide.close()
          ok(f'снимки: {SHOTS}/show_home.png (1600×1000), show_home_wide.png (1920×1080), show_home_full.png')
      pg.close()
      if MODE == 'open':
          for i, w in enumerate(want):
              pg = page(b)
              home(pg)
              pg.click(f'#showcase-grid .show-card:nth-child({i + 1})')
              pg.wait_for_function(LOADED, timeout=240000)
              pg.evaluate("()=>window.roomPlan.replay?.skip?.()")
              pg.wait_for_function("()=>!window.roomPlan.replay", timeout=60000)
              try: pg.wait_for_function("()=>window.roomPlan.scene.pendingAssets.size===0", timeout=90000)  # the office: 1400 models in software GL
              except Exception: pass  # loaded = the scene is shown with its furniture; models still coming are counted below
              info = pg.evaluate("()=>({name:window.roomPlan.project.name,url:location.search,objects:window.roomPlan.project.objects.length,area:document.querySelector('#area-stat').textContent,rooms:document.querySelector('#rooms-stat').textContent,children:window.roomPlan.scene.furniture.children.length,pending:window.roomPlan.scene.pendingAssets.size})")
              if info['name'] != w['name'] or info['url'] != '?project=' + w['id']: fail(f'клик по «{w["name"]}» открыл {info}')
              if info['children'] == 0: fail(f'«{w["name"]}»: в сцене нет мебели ({info})')
              msg = f'клик «{w["name"]}» → {info["url"]}, сцена: предметов {info["objects"]}, в сцене групп {info["children"]} (моделей ещё грузится {info["pending"]}), внизу «{info["area"]} · {info["rooms"]}»'
              st = EXPECT.get('stats', {}).get(w['id'])
              if st:
                  area = float(re.sub(r'[^\d,.]', '', info['area']).replace(',', '.'))
                  rooms = int(re.match(r'\d+', info['rooms']).group())
                  if abs(area - st['area']) > .5 or rooms != st['rooms']: fail(f'«{w["name"]}»: в сцене {area} м² · {rooms} помещений, ожидалось {st["area"]} · {st["rooms"]}')
                  msg += f' = ожидаемым {st["area"]} м² · {st["rooms"]}'
              ok(msg)
              pg.close()
      b.close()
try: main()
except Exception as e: fail(f'исключение {type(e).__name__}: {str(e)[:300]}')
if errors: fail(f'ошибок консоли {len(errors)}: ' + ' || '.join(errors[:5]))
ok('ошибок консоли 0')
print('SHOWCASE UI OK', flush=True)
