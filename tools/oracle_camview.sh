#!/bin/sh
# Oracle: the model rendered beside the demo video by the video's camera (project.cameraTrack, web/camview.js).
#  (б) time: tract frame NNNNNN.jpg <-> app video t=(N-1)/30, from the cache sample/camview (no network)
#  (а)+(в) for 4 flats (projects from sample/diag/<id> built with --poses): the camera the app's JS builds against K*T_cw
#      (<= 1 px on 24 frames x 200 cloud points); Chrome: no examples list, video and render side by side and equal,
#      the render camera = track at t1, t2 and changes, canvas not flat, walls full height with «Срез стен», edits reach
#      the render; side-by-side shots -> $RPCAM_OUT/oracle/<id>_<t>.png
#  (г) -q: $RPCAM_OUT/<slug>/project.zip = after/project.zip except the track; mutation: track without the turn phi -> (а) red
# Writes only into a temporary directory and $RPCAM_OUT/oracle. Needs x4 data (HOME_RO: cad/<id>, videos/<id>.mp4) and -q inputs (RPCAM_Q).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
SERVER=
trap '[ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null; rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1 NODE_NO_WARNINGS=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
fail(){ echo "ORACLE FAIL: $*"; exit 1; }
OUT=${RPCAM_OUT:-../camview_out}; SHOTS=$OUT/oracle
DATA=${HOME_RO:-/home/jovyan/users/bulat/rp_phaseB/demo_20261110}
Q=${RPCAM_Q:-/root/workspace/rp_quality/post/out/app}
UI_PY=${UI_PYTHON:-/usr/bin/python3}
IDS="2pPWHjMF8kU JbrOYz25KJI GV4ikRNXDRo CFlpfqnn2sE"
echo "== код $(git rev-parse --short HEAD 2>/dev/null || echo "${RPCAM_SHA:-?}")"
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
PY=$TMP/v/bin/python
rm -rf "$SHOTS" && mkdir -p "$SHOTS" || fail "каталог снимков $SHOTS"
slug(){ case $1 in 2pPWHjMF8kU) echo creek-beach-q;; JbrOYz25KJI) echo binghatti-q;; GV4ikRNXDRo) echo bluewaters-q;; CFlpfqnn2sE) echo dubai-l-sofa-q;; esac; }
free_port(){ $PY -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1]);s.close()"; }
serve(){  # project.zip video slug -> SERVER, URL
  D=$TMP/data_$3
  ROOMPLAN_DATA_DIR=$D sh tools/install_demo.sh "$1" "$2" "$3" > "$TMP/inst.log" 2>&1 || { cat "$TMP/inst.log"; fail "установка $3"; }
  P=$(free_port)
  ROOMPLAN_DATA_DIR=$D $PY server.py --port "$P" > "$TMP/s_$3.log" 2>&1 &
  SERVER=$!
  n=0; until curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$P/api/health"; do n=$((n+1)); [ $n -gt 60 ] && fail "сервер $3 не поднялся"; sleep 1; done
  URL=http://127.0.0.1:$P/
}
stop(){ kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; SERVER=; }
build(){  # id tool out
  $PY "$2" --result "sample/diag/$1/result.json" --cad "$DATA/cad/$1" --cloud "sample/diag/$1/cloud.ply" --video "$DATA/videos/$1.mp4" \
    --source-url "https://www.youtube.com/watch?v=$1" --name "camview $1" --poses "sample/camview/$1/poses.json" --out "$3" > "$TMP/build.log" 2>&1 \
    || { tail -5 "$TMP/build.log"; fail "сборка $1 ($2)"; }
}

echo "== (б) время: кадр тракта N <-> видео приложения t=(N-1)/30 (кэш sample/camview, видео YouTube и видео -q)"
for i in $IDS; do for tag in yt q; do
  [ -f "sample/camview/$i/time_$tag.npz" ] || fail "нет кэша sample/camview/$i/time_$tag.npz (tools/camview_gate.py time-cache)"
  $PY tools/camview_gate.py time-check --id "$i" --tag "$tag" > "$TMP/t.log" 2>&1 || { cat "$TMP/t.log"; fail "время $i $tag"; }
  echo "ok $(tail -1 "$TMP/t.log"): $(grep -c '^ok' "$TMP/t.log") кадров, сдвиги $(grep -o 'best [-+0-9.]*' "$TMP/t.log" | cut -c6- | tr '\n' ' ')"
done; done

for i in $IDS; do
  echo "== (а)+(в) $i"
  build "$i" tools/build_demo_project.py "$TMP/$i.zip"
  $PY tools/camview_check.py times --poses "sample/camview/$i/poses.json" --n 24 --out "$TMP/times_$i.json" || fail "times $i"
  serve "$TMP/$i.zip" "$DATA/videos/$i.mp4" "cv$i"
  $UI_PY tests/camview_ui.py "$URL" "$TMP/ui_$i.json" --times "$TMP/times_$i.json" --shots "$SHOTS" --tag "$i" > "$TMP/ui.log" 2>&1 \
    || { tail -15 "$TMP/ui.log"; fail "UI $i"; }
  grep '^ok' "$TMP/ui.log" | sed 's/^/   /'
  stop
  $PY tools/camview_check.py geom --project "$TMP/$i.zip" --poses "sample/camview/$i/poses.json" --cloud "sample/diag/$i/cloud.ply" --cams "$TMP/ui_$i.json" > "$TMP/g.log" 2>&1 \
    || { grep -v '^ok' "$TMP/g.log" | tail -8; fail "геометрия $i"; }
  echo "ok $(tail -1 "$TMP/g.log")"
done

echo "== (г) -q: camview_out/<slug>/project.zip = after/project.zip, кроме трека"
for i in $IDS; do
  Z=$OUT/$(slug "$i")/project.zip
  [ -f "$Z" ] || fail "нет $Z (tools/camview_q.sh)"
  $PY tools/camview_check.py q-same --a "$Z" --b "$Q/$i/after/project.zip" --poses "sample/camview/$i/poses.json" > "$TMP/q.log" 2>&1 || { cat "$TMP/q.log"; fail "-q $i"; }
  echo "ok $(tail -1 "$TMP/q.log")"
done

echo "== мутация: трек без поворота phi -> (а) красный"
i=2pPWHjMF8kU
M=$TMP/mut; mkdir -p "$M" && cp -r roomplan tools "$M"/ || fail "копия"
sed "s|p\['cameraTrack'\]=camera_track(json.loads(Path(poses_path).read_text(encoding='utf-8')),M)|p['cameraTrack']=camera_track(json.loads(Path(poses_path).read_text(encoding='utf-8')),project_matrix({**al,'rotationRad':0.}))|" \
  tools/build_demo_project.py > "$M/tools/build_demo_project.py"
cmp -s tools/build_demo_project.py "$M/tools/build_demo_project.py" && fail "мутация ничего не изменила"
build "$i" "$M/tools/build_demo_project.py" "$TMP/mut.zip"
PHI=$($PY -c "import json,sys,zipfile;print(json.loads(zipfile.ZipFile(sys.argv[1]).read('project.json'))['provenance']['alignment']['rotationRad'])" "$TMP/mut.zip")
serve "$TMP/mut.zip" "$DATA/videos/$i.mp4" "mut"
$UI_PY tests/camview_ui.py "$URL" "$TMP/ui_mut.json" --times "$TMP/times_$i.json" --cams-only > "$TMP/ui.log" 2>&1 || { tail -15 "$TMP/ui.log"; fail "UI мутанта"; }
stop
$PY tools/camview_check.py geom --project "$TMP/mut.zip" --poses "sample/camview/$i/poses.json" --cloud "sample/diag/$i/cloud.ply" --cams "$TMP/ui_mut.json" > "$TMP/g.log" 2>&1 \
  && fail "мутация (трек без phi=$PHI): геометрия зелёная"
grep -q '^GEOM FAIL' "$TMP/g.log" || { tail -5 "$TMP/g.log"; fail "мутация красная не из-за геометрии"; }
echo "ok мутация: phi=$PHI не применён к треку -> $(tail -1 "$TMP/g.log")"
echo "снимки: $(ls "$SHOTS" | wc -l) в $SHOTS"
echo "ORACLE OK"
