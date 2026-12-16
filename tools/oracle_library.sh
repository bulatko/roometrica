#!/bin/sh
# Oracle: the «Библиотека» furniture cards show 3D renders of the scene models (web/library/<id>.png made by
# tools/render_library.py from web/furniture.js makeFurniture()), one per catalogue id of roomplan/model.py.
#  (а) the generator re-renders all items into a temp dir; the committed pictures match it (mean |Δ| ≤ 1.5/255 and
#      ≤ 0.5 % pixels off by > 24/255 per picture), no extra/missing files
#  (б) every picture: not empty; the item (pixels alpha ≥ 128 — the soft shadow is semi-transparent by design) takes
#      35–90 % of the frame on its larger relative side, the centre of its box within 10 % of the frame centre, ≥ 4 % to every edge
#  (в) Chrome on a stand at :8812 (empty data dir, «+ Новый проект»): tests/library_ui.py — «Все предметы» has as many cards as
#      ids, every <img> loaded (naturalWidth > 0), 0 console/page/network errors; shots -> /tmp/lib_after.png, /tmp/lib_panel.png
#  (г) python -m unittest discover -s tests: the failing set at HEAD ⊆ the failing set at 30e03a4 (the base already has
#      environment-bound failures)
# Needs: python3 with playwright + Pillow (the system one), uv (python 3.12 for server.py), Chrome at $CHROME. Port 8812 must be free.
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
BASE=30e03a4; PORT=8812; GEN_PY=${GEN_PYTHON:-/usr/bin/python3}
echo "== код $(git rev-parse --short HEAD) $(git status --porcelain | grep -q . && echo '(есть незакоммиченное)' || echo '(чисто)')"

echo "== (а) генератор против закоммиченных картинок"
$GEN_PY tools/render_library.py --out "$TMP/gen" > "$TMP/gen.log" 2>&1 || { cat "$TMP/gen.log"; fail "tools/render_library.py"; }
$GEN_PY - "$TMP/gen" <<'EOF' || fail "(а)/(б)"
import sys, os
import numpy as np
from PIL import Image
sys.path.insert(0, '.')
from roomplan.model import CATALOG
gen = sys.argv[1]; ids = [c['id'] for c in CATALOG]; bad = []
have = sorted(f for f in os.listdir('web/library') if f.endswith('.png'))
extra = sorted(set(have) - {i + '.png' for i in ids})
if extra: bad.append(f'лишние картинки: {extra}')
worst = (0, 0, '')
for i in ids:
    p = f'web/library/{i}.png'
    if not os.path.isfile(p) or os.path.getsize(p) == 0: bad.append(f'{i}: нет картинки'); continue
    a = np.asarray(Image.open(p).convert('RGBA')).astype(int); b = np.asarray(Image.open(f'{gen}/{i}.png').convert('RGBA')).astype(int)
    if a.shape != b.shape: bad.append(f'{i}: размер {a.shape} против генератора {b.shape}'); continue
    d = np.abs(a - b); mean = d.mean(); off = (d.max(axis=2) > 24).mean()
    worst = max(worst, (mean, off, i))
    if mean > 1.5 or off > .005: bad.append(f'{i}: расходится с генератором (|Δ| {mean:.2f}, {off*100:.2f} % пикселей)')
print(f'ok {len(ids)} картинок = id каталога, лишних нет; худшее расхождение с генератором: {worst[2]} |Δ| {worst[0]:.3f}, {worst[1]*100:.3f} % пикселей')
print('== (б) вписанность: доля 35–90 %, центр ≤ 10 %, поля ≥ 4 %')
rows = []
for i in ids:
    p = f'web/library/{i}.png'
    if not os.path.isfile(p): continue
    a = np.asarray(Image.open(p).convert('RGBA')); H, W = a.shape[:2]; m = a[:, :, 3] >= 128
    if m.sum() < 50: bad.append(f'{i}: картинка пустая'); continue
    ys, xs = np.nonzero(m); x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    fill = max((x1 - x0) / W, (y1 - y0) / H); cx = abs((x0 + x1) / 2 - W / 2) / W; cy = abs((y0 + y1) / 2 - H / 2) / H
    pad = min(x0 / W, y0 / H, (W - x1) / W, (H - y1) / H)
    rows.append((i, fill, max(cx, cy), pad))
    if not .35 <= fill <= .90: bad.append(f'{i}: предмет занимает {fill*100:.0f} % кадра')
    if max(cx, cy) > .10: bad.append(f'{i}: центр смещён на {max(cx, cy)*100:.1f} %')
    if pad < .04: bad.append(f'{i}: поле до края {pad*100:.1f} %')
f = [r[1] for r in rows]; c = [r[2] for r in rows]; g = [r[3] for r in rows]
print(f'ok доля кадра {min(f)*100:.0f}–{max(f)*100:.0f} %, смещение центра ≤ {max(c)*100:.1f} %, поле ≥ {min(g)*100:.1f} %  ({len(rows)} картинок)')
if bad: print('\n'.join('   ' + b for b in bad)); sys.exit(1)
EOF

echo "== (в) Chrome: панель «Библиотека» на :$PORT"
curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/" && fail "порт $PORT занят"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
( ROOMPLAN_DATA_DIR=$TMP/data exec $PY server.py --port $PORT ) > "$TMP/server.log" 2>&1 &
SERVER=$!
n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/api/health"; do n=$((n+1)); [ $n -gt 60 ] && { cat "$TMP/server.log"; fail "стенд не поднялся"; }; sleep 1; done
N=$($GEN_PY -c "import sys;sys.path.insert(0,'.');from roomplan.model import CATALOG;print(len(CATALOG))")
$GEN_PY tests/library_ui.py "http://127.0.0.1:$PORT/" "$N" --cards /tmp/lib_after.png --panel /tmp/lib_panel.png > "$TMP/ui.log" 2>&1; rc=$?
kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=
sed 's/^/   /' "$TMP/ui.log"
[ $rc -eq 0 ] && tail -1 "$TMP/ui.log" | grep -qx 'LIBRARY UI OK' || fail "tests/library_ui.py"

echo "== (г) unittest: HEAD против $BASE"
failing(){ ( cd "$1" && $PY -m unittest discover -s tests 2>&1 ) | sed -n 's/^\(FAIL\|ERROR\): \(.*\)$/\2/p' | sort -u; }
git archive "$BASE" | ( mkdir -p "$TMP/base" && tar -x -C "$TMP/base" ) || fail "git archive $BASE"
failing "$TMP/base" > "$TMP/f_base"; failing . > "$TMP/f_head"
NEW=$(comm -13 "$TMP/f_base" "$TMP/f_head")
[ -z "$NEW" ] || { echo "$NEW" | sed 's/^/   /'; fail "новые падения unittest против $BASE"; }
echo "ok новых падений нет (на $BASE падают $(wc -l < "$TMP/f_base"), на HEAD $(wc -l < "$TMP/f_head"))"
echo "ORACLE OK"
