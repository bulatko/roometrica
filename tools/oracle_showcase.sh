#!/bin/sh
# Oracle: the showcase on the projects screen (Bulat 19.11) — five cards «Квартира 1…4», «Офис» in the order of showcase.json, each
# with its cover (tools/make_covers.py on the Mac, examples/showcase/) and facts; «Мои проекты» only when there are local projects.
# A local stand on port ${SHOW_PORT:-8811}: the five demo archives of the Mac (SHOW_ARCHIVES, md5 checked), a sixth demo outside the
# showcase that must not show, placeholder videos (black, the real ones live only on the Mac), data in a temporary directory.
#   (а) no local projects: 5 cards, covers ≥ 800 px, areas ±0.5 m², no «Мои проекты», shots /tmp/show_home*.png; every card opens
#       its project, the scene of «Квартира 4» says 122.4 m² · 14 rooms (floor patches out); console errors 0;
#   (б) a fixture: a saved copy of «Квартира 1» (the case that hid its demo from the list) — the showcase still 5, «Мои проекты» shows it;
#   (в) mutation: the same check against the client of the base 30e03a4 is red;
#   (г) tests: python -m pytest tests — no test fails that passes on the base 30e03a4.
set -u
cd "$(dirname "$0")/.." || exit 2
ROOT=$PWD
BASE=${SHOW_BASE:-30e03a4}
PORT=${SHOW_PORT:-8811}
ARCH=${SHOW_ARCHIVES:-/root/workspace/rp_demo_20261110/show_stand/demo_project}
SHOTS=${SHOW_SHOTS:-/tmp}
TMP=$(mktemp -d) || exit 2
SERVERS=
trap 'for p in $SERVERS; do kill "$p" 2>/dev/null; done; git -C "$ROOT" worktree remove --force "$TMP/base" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
[ -x "${CHROME:-/opt/google/chrome/chrome}" ] || fail "нет Chrome"
UI_PY=${UI_PYTHON:-/usr/bin/python3}
"$UI_PY" -c 'import playwright' 2>/dev/null || fail "нет playwright у $UI_PY"
command -v ffmpeg > /dev/null || fail "нет ffmpeg (заглушки видео)"

echo "== стенд: архивы, витрина, заглушки видео"
for f in creek-beach-cad:5c52fe5db6d8121f5e6627c2b28adbc1 binghatti-cad:f3f2316234d0249bdc69b38af1c68527 ldivan-cad:e9cab210125f4e72fe5a711c8edf1b91 \
         bluewaters-cad:bcbda2e2bfba0979d0da5f2418363b79 fac-building:33b0a296a317b547b38a14c6a4eeab59; do
  slug=${f%%:*}; md5=${f#*:}
  [ "$(md5sum < "$ARCH/$slug.zip" 2>/dev/null | cut -d' ' -f1)" = "$md5" ] || fail "архив $ARCH/$slug.zip отсутствует или не тот (md5 мака $md5)"
done
echo "ok 5 архивов мака, md5 сверены"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy trimesh pytest || fail "uv pip"
PY="$TMP/v/bin/python"
ffmpeg -loglevel error -f lavfi -i color=c=black:s=320x180:d=2 -c:v libx264 -pix_fmt yuv420p "$TMP/blank.mp4" || fail "ffmpeg mp4"
ffmpeg -loglevel error -f lavfi -i color=c=black:s=180x320:d=2 -c:v libvpx-vp9 "$TMP/blank.webm" || fail "ffmpeg webm"
stand(){  # data dir: the five archives, a sixth demo outside the showcase, showcase.json and covers, placeholder videos
  mkdir -p "$1/demo_project" "$1/demo_videos"
  cp "$ARCH"/*.zip "$1/demo_project/" && cp examples/showcase/showcase.json examples/showcase/*.cover.jpg "$1/demo_project/" || fail "копия стенда"
  echo creek-beach-cad > "$1/demo_project/default"
  "$PY" - "$1" "$TMP" <<'EOF' || fail "шестое демо и заглушки видео"
import json,shutil,sys,zipfile
d,tmp=sys.argv[1],sys.argv[2];dp=d+'/demo_project/'
with zipfile.ZipFile(dp+'ldivan-cad.zip') as zi,zipfile.ZipFile(dp+'extra-demo.zip','w',zipfile.ZIP_DEFLATED) as zo:
    for i in zi.infolist():
        b=zi.read(i.filename)
        if i.filename=='project.json': p=json.loads(b);p['name']='Лишнее демо вне витрины';b=json.dumps(p,ensure_ascii=False).encode()
        zo.writestr(i,b)
for slug in ['creek-beach-cad','binghatti-cad','ldivan-cad','bluewaters-cad','fac-building','extra-demo']:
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
cat > "$TMP/expect.json" <<'EOF'
{"cards":[{"id":"demo-creek-beach-cad","name":"Квартира 1","area":39.7},{"id":"demo-binghatti-cad","name":"Квартира 2","area":50.6},
 {"id":"demo-ldivan-cad","name":"Квартира 3","area":54.8},{"id":"demo-bluewaters-cad","name":"Квартира 4","area":122.4},
 {"id":"demo-fac-building","name":"Офис","area":1174.6}],
 "own":[],"foreign":["Лишнее демо вне витрины","Факультет","Creek Beach · CAD"],
 "stats":{"demo-bluewaters-cad":{"area":122.4,"rooms":14},"demo-creek-beach-cad":{"area":39.7,"rooms":4}}}
EOF
stand "$TMP/d1"
echo "== (а) без сохранённых проектов: витрина, обложки, площади, клики, сцена «Квартиры 4»"
serve "$ROOT" "$TMP/d1"
curl -s --noproxy '*' "http://127.0.0.1:$PORT/api/projects" | "$PY" -c 'import json,sys;p=json.load(sys.stdin)["projects"];print("ok /api/projects: "+", ".join(x["name"] for x in p))'
timeout 900 "$UI_PY" tests/showcase_ui.py "http://127.0.0.1:$PORT" "$TMP/expect.json" open "$SHOTS" > "$TMP/ui1.log" 2>&1; rc=$?
cat "$TMP/ui1.log" | grep -E '^(ok|SHOWCASE)'
[ $rc -eq 0 ] && tail -1 "$TMP/ui1.log" | grep -qx 'SHOWCASE UI OK' || { tail -5 "$TMP/ui1.log"; fail "(а) витрина без сохранённых проектов"; }
PATH="$TMP/v/bin:$PATH" sh tools/release_check.sh "http://127.0.0.1:$PORT/" > "$TMP/rel.log" 2>&1 || { cat "$TMP/rel.log"; fail "release_check.sh на стенде"; }
grep -c '^ok ' "$TMP/rel.log" | sed 's/^/ok release_check.sh: проверок ok — /'; tail -1 "$TMP/rel.log"
echo "== (б) фикстура: сохранённая копия «Квартиры 1» — витрина всё равно из 5, «Мои проекты» её показывают"
P=$(curl -s --noproxy '*' "http://127.0.0.1:$PORT/api/projects/demo-creek-beach-cad" | "$PY" -c 'import json,sys;r=json.load(sys.stdin);p=r["project"];p["name"]="Фикстура · моя копия";print(json.dumps({"project":p}))')
ID=$(printf '%s' "$P" | curl -s --noproxy '*' -X POST -H 'Content-Type: application/json' --data-binary @- "http://127.0.0.1:$PORT/api/projects/demo-creek-beach-cad/save" | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["id"])') || fail "сохранение фикстуры"
echo "ok фикстура: локальная копия $ID (demoSlug creek-beach-cad) в $TMP/d1/projects — данные стенда, не владельца"
curl -s --noproxy '*' "http://127.0.0.1:$PORT/api/projects" | "$PY" -c 'import json,sys;p=json.load(sys.stdin)["projects"];print("ok /api/projects теперь (прежний список прячет демо с копией): "+", ".join(x["name"] for x in p))'
# the card «Квартира 1» opens the owner's newest copy of its demo (1b197d7, Bulat 19.11 «сохранения сбрасываются»): its data-open is the copy's id
sed -e 's/"own":\[\]/"own":["Фикстура · моя копия"]/' -e "s/\"id\":\"demo-creek-beach-cad\"/\"id\":\"$ID\"/" "$TMP/expect.json" > "$TMP/expect_own.json"
timeout 300 "$UI_PY" tests/showcase_ui.py "http://127.0.0.1:$PORT" "$TMP/expect_own.json" home "$TMP" > "$TMP/ui2.log" 2>&1; rc=$?
grep -E '^(ok|SHOWCASE)' "$TMP/ui2.log" | grep -v 'снимки'
[ $rc -eq 0 ] && tail -1 "$TMP/ui2.log" | grep -qx 'SHOWCASE UI OK' || { tail -5 "$TMP/ui2.log"; fail "(б) витрина с фикстурой"; }
cp "$TMP/show_home_full.png" "$SHOTS/show_home_own.png" 2>/dev/null && echo "ok снимок с фикстурой: $SHOTS/show_home_own.png"
stop
echo "== (в) мутация: клиент и сервер базы $BASE на том же стенде — красный"
git worktree add -q --detach "$TMP/base" "$BASE" || fail "worktree базы"
stand "$TMP/d2"; serve "$TMP/base" "$TMP/d2"
timeout 300 "$UI_PY" tests/showcase_ui.py "http://127.0.0.1:$PORT" "$TMP/expect.json" home > "$TMP/mut.log" 2>&1; rc=$?
stop
[ $rc -eq 1 ] && grep -q '^SHOWCASE UI FAIL' "$TMP/mut.log" || { tail -5 "$TMP/mut.log"; fail "мутация не красная (код $rc)"; }
echo "ok мутация: $(grep '^SHOWCASE UI FAIL' "$TMP/mut.log" | cut -c1-160)"
echo "== (г) тесты репозитория: падения HEAD ⊆ падения базы $BASE"
fails(){ (cd "$1" && "$PY" -m pytest -q -p no:cacheprovider --color=no -W ignore tests > "$2" 2>&1); grep -E '^(FAILED|ERROR) ' "$2" | sed 's/ - .*//' | sort -u; }
fails "$ROOT" "$TMP/t_head.log" > "$TMP/f_head"; fails "$TMP/base" "$TMP/t_base.log" > "$TMP/f_base"
echo "ok HEAD: $(tail -1 "$TMP/t_head.log")"
echo "ok база: $(tail -1 "$TMP/t_base.log")"
NEW=$(comm -23 "$TMP/f_head" "$TMP/f_base")
[ -z "$NEW" ] || { echo "$NEW"; fail "новые падения тестов против $BASE"; }
grep -q 'passed' "$TMP/t_head.log" || fail "pytest не прошёл ни одного теста"
echo "ok новых падений 0 (падают и на базе: $(wc -l < "$TMP/f_base"))"
echo "ORACLE OK"
