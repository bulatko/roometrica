#!/bin/sh
# Oracle: «Повтор обработки» frames the whole scene in the free part of the screen (Bulat 19.11 «когда идёт повтор — маленькие сцены частично
# закрыты… надо, чтобы небольшие квартиры тоже было видно полностью»): web/scene.js framePose / replayHomePose, web/app.js freeRect.
# A local stand on port ${FIT_PORT:-8813}: the five demo archives of the Mac (md5 checked), showcase.json and covers, placeholder videos
# 300 s long (black; a placeholder shorter than the camera track ends the replay at its end: the replay's own seek past it reads as someone
# else's seek). tests/replay_fit_ui.py measures, on every frame, the 3D box of the content projected through the scene's camera:
#   act 2 after all the points (the cloud and the path), act 3 after the furniture, 2 s after the end (walls/floors and furniture) —
#   inside the scene less the panels over it with a margin ≥ 4 %, spanning ≥ 45 % of it along one side; console errors 0.
#  (а) HEAD: the five showcase projects in the window 1600×1000 (the Office has no replay — several levels, canReplay — and must stay so;
#      its opened view is printed for the record), «Квартира 1» and «Квартира 4» also in 1280×800; shots $SHOTS/fit_after_<slug>_<moment>.jpg;
#  (б) a saved copy of «Квартира 1» with every third wall removed (the owner's copies on the Mac have fewer walls): the card opens the copy,
#      its replay is framed the same;
#  (в) mutation: client and server of the base $BASE on the same stand — red for «Квартира 1» in 1600×1000; shots $SHOTS/fit_before_*;
#  (г) tests: python -m pytest tests — no test fails that passes on the base $BASE.
# tools/oracle_showcase.sh is a separate oracle (run on its own). ~10 min on 4 cores with software WebGL (FIT_SLOW=2); each phase prints its time.
set -u
cd "$(dirname "$0")/.." || exit 2
ROOT=$PWD
BASE=${FIT_BASE:-d89593c}
PORT=${FIT_PORT:-8813}
ARCH=${SHOW_ARCHIVES:-/root/workspace/rp_demo_20261110/show_stand/demo_project}
SHOTS=${FIT_SHOTS:-/tmp}
SLUGS=creek-beach-cad,binghatti-cad,ldivan-cad,bluewaters-cad,fac-building!
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; git -C "$ROOT" worktree remove --force "$TMP/base" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
T0=$(date +%s); el(){ echo "   [$(( $(date +%s) - T0 )) с]"; }
[ -x "${CHROME:-/opt/google/chrome/chrome}" ] || fail "нет Chrome"
UI_PY=${UI_PYTHON:-/usr/bin/python3}
"$UI_PY" -c 'import playwright' 2>/dev/null || fail "нет playwright у $UI_PY"
command -v ffmpeg > /dev/null || fail "нет ffmpeg (заглушки видео)"
git cat-file -e "$BASE^{commit}" 2>/dev/null || fail "нет коммита $BASE"
echo "== код $(git rev-parse --short HEAD), база $BASE"

echo "== стенд: архивы, витрина, заглушки видео по 300 с"
for f in creek-beach-cad:5c52fe5db6d8121f5e6627c2b28adbc1 binghatti-cad:f3f2316234d0249bdc69b38af1c68527 ldivan-cad:e9cab210125f4e72fe5a711c8edf1b91 \
         bluewaters-cad:bcbda2e2bfba0979d0da5f2418363b79 fac-building:33b0a296a317b547b38a14c6a4eeab59; do
  slug=${f%%:*}; md5=${f#*:}
  [ "$(md5sum < "$ARCH/$slug.zip" 2>/dev/null | cut -d' ' -f1)" = "$md5" ] || fail "архив $ARCH/$slug.zip отсутствует или не тот (md5 мака $md5)"
done
echo "ok 5 архивов мака, md5 сверены"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
PY="$TMP/v/bin/python"
ffmpeg -loglevel error -f lavfi -i color=c=black:s=320x180:d=300:r=5 -c:v libx264 -pix_fmt yuv420p "$TMP/blank.mp4" || fail "ffmpeg mp4"
ffmpeg -loglevel error -f lavfi -i color=c=black:s=180x320:d=300:r=5 -c:v libvpx-vp9 "$TMP/blank.webm" || fail "ffmpeg webm"
stand(){  # data dir: the five archives, showcase.json and covers, placeholder videos
  mkdir -p "$1/demo_project" "$1/demo_videos"
  cp "$ARCH"/*.zip "$1/demo_project/" && cp examples/showcase/showcase.json examples/showcase/*.cover.jpg "$1/demo_project/" || fail "копия стенда"
  echo creek-beach-cad > "$1/demo_project/default"
  "$PY" -I - "$1" "$TMP" <<'EOF' || fail "заглушки видео"
import json,shutil,sys,zipfile
d,tmp=sys.argv[1],sys.argv[2];dp=d+'/demo_project/'
for slug in ['creek-beach-cad','binghatti-cad','ldivan-cad','bluewaters-cad','fac-building']:
    p=json.loads(zipfile.ZipFile(dp+slug+'.zip').read('project.json'))
    files={(p.get('demoVideo') or {}).get('file')}|{(r.get('video') or {}).get('file') for r in p.get('recordings') or []}
    for f in filter(None,files): shutil.copy(tmp+('/blank.webm' if f.endswith('.webm') else '/blank.mp4'),f'{d}/demo_videos/{slug}--{f}')
EOF
}
serve(){  # app dir, data dir
  (cd "$1" && ROOMPLAN_DATA_DIR=$2 exec "$PY" server.py --port "$PORT") > "$TMP/server.log" 2>&1 &
  SRV=$!; SERVERS="$SERVERS $SRV"
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/api/health"; do n=$((n+1)); [ $n -gt 30 ] && { tail "$TMP/server.log"; fail "сервер на $PORT не поднялся (занят?)"; }; sleep 1; done
}
stop(){ kill "$SRV" 2>/dev/null; wait "$SRV" 2>/dev/null; }
ui(){  # log, slugs, sizes, shot prefix
  timeout 3000 "$UI_PY" tests/replay_fit_ui.py "http://127.0.0.1:$PORT" "$2" "$3" "$4" > "$1" 2>&1; rc=$?
  grep -E '^(ok|FAIL|REPLAY|   )' "$1"; return $rc
}

el; echo "== (а) HEAD: пять проектов витрины в 1600×1000, Квартиры 1 и 4 в 1280×800"
stand "$TMP/d1"; serve "$ROOT" "$TMP/d1"
ui "$TMP/a.log" "$SLUGS" 1600x1000 "$SHOTS/fit_after"; rc=$?
[ $rc -eq 0 ] && tail -1 "$TMP/a.log" | grep -qx 'REPLAY FIT OK' || { tail -5 "$TMP/a.log"; fail "(а) вписывание на HEAD, 1600×1000"; }
ui "$TMP/a2.log" creek-beach-cad,bluewaters-cad 1280x800 ""; rc=$?
[ $rc -eq 0 ] && tail -1 "$TMP/a2.log" | grep -qx 'REPLAY FIT OK' || { tail -5 "$TMP/a2.log"; fail "(а) вписывание на HEAD, 1280×800"; }
stop

el; echo "== (б) сохранённая копия «Квартиры 1» с правками стен: карточка открывает копию, повтор вписан"
stand "$TMP/d2"; serve "$ROOT" "$TMP/d2"
"$PY" -I - "$PORT" <<'EOF' || fail "фикстура: копия Квартиры 1"
import json,subprocess,sys
port=sys.argv[1];u=f'http://127.0.0.1:{port}/api/projects/demo-creek-beach-cad'
p=json.loads(subprocess.run(['curl','-s','--noproxy','*',u],capture_output=True,check=True).stdout)['project']
gone={w['id'] for i,w in enumerate(p['walls']) if i%3==2};n0=len(p['walls'])
p['walls']=[w for w in p['walls'] if w['id'] not in gone];p['openings']=[o for o in p.get('openings') or [] if o.get('wallId') not in gone]
p['name']='Фикстура · копия Квартиры 1'
r=subprocess.run(['curl','-s','--noproxy','*','-X','POST','-H','Content-Type: application/json','--data-binary','@-',u+'/save'],input=json.dumps({'project':p}).encode(),capture_output=True,check=True).stdout
print(f"ok фикстура: локальная копия {json.loads(r)['id']}, стен {n0} -> {len(p['walls'])} (данные стенда, не владельца)")
EOF
ui "$TMP/b.log" creek-beach-cad 1600x1000 "$TMP/copy"; rc=$?
[ $rc -eq 0 ] && tail -1 "$TMP/b.log" | grep -qx 'REPLAY FIT OK' && grep -q 'открыт «Фикстура · копия Квартиры 1»' "$TMP/b.log" || { tail -5 "$TMP/b.log"; fail "(б) копия владельца"; }
stop

el; echo "== (в) мутация: клиент и сервер базы $BASE — красный хотя бы для «Квартиры 1»"
git worktree add -q --detach "$TMP/base" "$BASE" || fail "worktree базы"
stand "$TMP/d3"; serve "$TMP/base" "$TMP/d3"
ui "$TMP/m.log" creek-beach-cad 1600x1000 "$SHOTS/fit_before" > /dev/null; rc=$?
stop
grep -E '^FAIL creek-beach-cad 1600x1000 (act2|act3|end)' "$TMP/m.log" | cut -c1-260
[ $rc -eq 1 ] && grep -q '^FAIL creek-beach-cad 1600x1000 \(act2\|act3\|end\)' "$TMP/m.log" || { tail -8 "$TMP/m.log"; fail "мутация не красная для Квартиры 1 (код $rc)"; }
echo "ok мутация красная: $(grep -c '^FAIL' "$TMP/m.log") моментов не вписаны на $BASE"

el; echo "== (г) тесты репозитория: падения HEAD ⊆ падения базы $BASE"
fails(){ (cd "$1" && "$PY" -m pytest -q -p no:cacheprovider --color=no -W ignore tests > "$2" 2>&1); grep -E '^(FAILED|ERROR) ' "$2" | sed 's/ - .*//' | sort -u; }
fails "$ROOT" "$TMP/t_head.log" > "$TMP/f_head"; fails "$TMP/base" "$TMP/t_base.log" > "$TMP/f_base"
echo "ok HEAD: $(tail -1 "$TMP/t_head.log")"
echo "ok база: $(tail -1 "$TMP/t_base.log")"
NEW=$(comm -23 "$TMP/f_head" "$TMP/f_base")
[ -z "$NEW" ] || { echo "$NEW"; fail "новые падения тестов против $BASE"; }
grep -q 'passed' "$TMP/t_head.log" || fail "pytest не прошёл ни одного теста"
echo "ok новых падений 0 (падают и на базе: $(wc -l < "$TMP/f_base"))"

el
echo "ORACLE OK"
