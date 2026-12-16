#!/bin/sh
# Rebuild the 4 «· качество 12.11» (-q) projects with the camera track: inputs of rp_quality post/out/app/<id>
# (after/result.json, after/cad, src/cloud.ply, src/video.mp4; name, url and video file name from after/project.zip),
# poses sample/camview/<id>/poses.json -> $RPCAM_OUT/<slug>/project.zip (default ../camview_out).
set -u
cd "$(dirname "$0")/.." || exit 2
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT INT TERM
export PYTHONDONTWRITEBYTECODE=1
fail(){ echo "FAIL: $*"; exit 1; }
OUT=${RPCAM_OUT:-../camview_out}
Q=${RPCAM_Q:-/root/workspace/rp_quality/post/out/app}
UV_CACHE_DIR=${UV_CACHE_DIR:-$HOME/.cache/uv} uv venv -q --python 3.12 "$TMP/v" || fail "uv venv"
uv pip install -q --python "$TMP/v/bin/python" -r requirements.txt numpy || fail "uv pip"
for pair in 2pPWHjMF8kU:creek-beach-q JbrOYz25KJI:binghatti-q GV4ikRNXDRo:bluewaters-q CFlpfqnn2sE:dubai-l-sofa-q; do
  i=${pair%%:*}; s=${pair#*:}
  "$TMP/v/bin/python" tools/camview_check.py q-build --q "$Q" --id "$i" --poses "sample/camview/$i/poses.json" --out "$OUT/$s/project.zip" || fail "$i"
  md5sum "$OUT/$s/project.zip"
done
echo "CAMVIEW Q OK"
