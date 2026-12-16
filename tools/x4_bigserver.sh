#!/bin/sh
# Runner: tools/oracle_bigserver.sh from the committed HEAD on x4 (ssh mlspace) in $HOME/rp_server_big/runs/<sha>/.
#   sh tools/x4_bigserver.sh            (from the root of the copy; uncommitted changes are refused)
#   sh tools/x4_bigserver.sh bigfloor   tools/oracle_bigfloor.sh (Chrome of the x4 stand /tmp/rpcam) in $HOME/rp_server_big/floor_runs/<sha>/
#   sh tools/x4_bigserver.sh import     tools/oracle_bigimport.sh (the import loss in Chrome, + mutation web/ of 4342566) in $HOME/rp_server_big/import_runs/<sha>/
#   sh tools/x4_bigserver.sh release    tests/test_big_release.py (rehearsal: old 0c74d63 -> this -> old) in $HOME/rp_server_big/release_runs/<sha>/
# Inputs are copied once to $HOME/rp_server_big/input/ (read-only sources):
#   floor: $HOME/rp_faculty_data/runs/<newest with rc 0, else newest with the zip>/out/big/fac-floor-2/
#   old:   creek-beach-q project.zip of the x4 stand (/tmp/rpcam_wall/out) and the sample video (/tmp/rpcam/sample).
# Leaves runs/<sha>/{log,rc,result.json,...}; prints the log; exits with the run's code.
set -u
SSH="ssh -o BatchMode=yes -o ServerAliveInterval=30 mlspace"
die(){ echo "x4_bigserver: $*" >&2; exit 2; }
git rev-parse --verify HEAD >/dev/null 2>&1 || die "not a git tree"
[ -z "$(git status --porcelain)" ] || die "the tree is not clean: commit first"
SHA=$(git rev-parse HEAD); BASIS=0c74d636c58562b8cad41026002e6aa2ae2f368f
MODE=${1:-server}; case $MODE in server) RUNS=runs;; bigfloor) RUNS=floor_runs;; release) RUNS=release_runs;; import) RUNS=import_runs;; *) die "unknown mode $MODE";; esac
LT=$(mktemp -d) || exit 2; trap 'rm -rf "$LT"' EXIT INT TERM
$SSH 'B=$HOME/rp_server_big; mkdir -p $B/runs $B/input; [ -d $B/repo.git ] || git init -q --bare $B/repo.git' || die "x4 unreachable"
if [ "$($SSH "git -C \$HOME/rp_server_big/repo.git cat-file -e $SHA^{commit} 2>/dev/null && echo yes")" != yes ]; then
  if [ "$($SSH "git -C \$HOME/rp_server_big/repo.git cat-file -e $BASIS^{commit} 2>/dev/null && echo yes")" = yes ]; then
    git bundle create "$LT/b.bundle" HEAD "^$BASIS" 2>/dev/null || die bundle
  else git bundle create "$LT/b.bundle" HEAD 2>/dev/null || die bundle; fi
  $SSH 'cat > $HOME/rp_server_big/b.bundle' < "$LT/b.bundle" || die "upload"
  $SSH "cd \$HOME/rp_server_big && git -C repo.git fetch -q \$HOME/rp_server_big/b.bundle HEAD:refs/heads/r$SHA && rm -f b.bundle && git -C repo.git cat-file -e $SHA^{commit}" || die "fetch bundle"
fi
cat > "$LT/run.sh" <<'EOF'
#!/bin/sh
# x4: prepare inputs and the env, run the oracle for one commit. $1 = sha
set -u
SHA=$1; MODE=$2; B=$HOME/rp_server_big; RUN=$B/$3/$SHA
export TMPDIR=/tmp/rp_server_big_tmp UV_CACHE_DIR=/tmp/rp_server_big_uvcache UV_PYTHON_INSTALL_DIR=/tmp/rpcam/uvpy PATH=/tmp/rpcam/bin:$PATH
mkdir -p $TMPDIR
F=$HOME/rp_faculty_data/runs
# Pinned: the faculty run whose fac-floor-2 is the accepted one (1158 models, rc 0); the converter keeps changing the floor (7213f3b1:
# 710 models). Its copy in $B/input/ outlives the run. Empty PIN = the newest run with rc 0.
PIN=f9d7a4a1210124c47015fa61be48cc27c7b9497c
SRC=
[ -n "$PIN" ] && { [ -f $B/input/$PIN/fac-floor-2.ok ] || [ -f $F/$PIN/out/big/fac-floor-2/fac-floor-2.zip ]; } && SRC=$PIN
[ -n "$SRC" ] || for d in $(ls -t $F); do [ "$(cat $F/$d/rc 2>/dev/null)" = 0 ] && [ -f $F/$d/out/big/fac-floor-2/fac-floor-2.zip ] && { SRC=$d; break; }; done
[ -n "$SRC" ] || for d in $(ls -t $F); do [ -f $F/$d/out/big/fac-floor-2/fac-floor-2.zip ] && { SRC=$d; break; }; done
[ -n "$SRC" ] || { echo "no fac-floor-2 build"; exit 3; }
IN=$B/input/$SRC/fac-floor-2
if [ ! -f $IN.ok ]; then rm -rf $IN; mkdir -p $IN && cp $F/$SRC/out/big/fac-floor-2/fac-floor-2.zip $F/$SRC/out/big/fac-floor-2/fac-floor-2--*.webm $IN/ && touch $IN.ok || exit 3; fi
OLD=$B/input/old
if [ ! -f $OLD.ok ]; then mkdir -p $OLD && cp /tmp/rpcam_wall/out/creek-beach-q/project.zip $OLD/creek-beach-q.zip && cp /tmp/rpcam/sample/video_ls1280_fps30.mp4 $OLD/video.mp4 && touch $OLD.ok || exit 3; fi
[ -x $B/venv/bin/python ] && $B/venv/bin/python -c 'import pytest,numpy,trimesh,PIL' 2>/dev/null || { rm -rf $B/venv; uv venv -q --python 3.12 $B/venv && uv pip install -q --python $B/venv/bin/python -r $RUN/app/requirements.txt numpy trimesh pytest; } || exit 3
[ -e $RUN/app/sample ] || ln -s /tmp/rpcam/sample $RUN/app/sample
echo "input: $SRC (rc $(cat $F/$SRC/rc 2>/dev/null))"
# the accepted builds of stage 4 (shared models; KEEP, the converter does not change any more): read only, copied once
ACCRUN=b5facacc188ad6c6a9b8be470ad1986f3b384eda; ACC=$B/input/$ACCRUN
for s in fac-floor-2 fac-building; do
  [ -f $ACC/$s.ok ] || { rm -rf $ACC/$s; mkdir -p $ACC/$s && cp $F/$ACCRUN/out/big/$s/$s.zip $F/$ACCRUN/out/big/$s/$s--*.webm $ACC/$s/ && touch $ACC/$s.ok; } || exit 3
done
if [ "$MODE" = release ]; then
  RI=$B/release_in; mkdir -p $RI/pilots && cp $OLD/creek-beach-q.zip $RI/ && cp /home/jovyan/users/bulat/rp_phaseB/demo_20261110/videos/2pPWHjMF8kU.mp4 $RI/creek.mp4 \
    && cp $IN/fac-floor-2.zip $RI/ && for z in $B/input/pilots/*.zip; do s=$(basename $z .zip); cp $z $RI/pilots/ && cp $B/input/pilots/$s.webm $RI/pilots/; done || exit 3
  rm -rf $RUN/old && mkdir -p $RUN/old && git -C $RUN/app archive 0c74d636c58562b8cad41026002e6aa2ae2f368f | tar -x -C $RUN/old || exit 3
  cd $RUN/app && RPSB_SHA=$SHA RELEASE_OLD_SHA=0c74d636c58562b8cad41026002e6aa2ae2f368f PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1 no_proxy=127.0.0.1 \
    $B/venv/bin/python -u tests/test_big_release.py $RUN/old $RI $RUN/result.json
  rc=$?; rm -rf $RUN/old; exit $rc
fi
if [ "$MODE" = import ]; then
  mkdir -p $B/res_in && ln -sfn $IN $B/res_in/fac-floor-2 && ln -sf $OLD/creek-beach-q.zip $B/res_in/creek-beach-q.zip || exit 3
  cd $RUN/app && UI_PYTHON=/tmp/rpcam/bin/python3 CHROME=/tmp/rpcam/chrome/opt/google/chrome/chrome RES_IN=$B/res_in \
    HOME_RO=/home/jovyan/users/bulat/rp_phaseB/demo_20261110 RPCAM_SHA=$SHA sh tools/oracle_bigimport.sh $RUN/out
  exit $?
fi
if [ "$MODE" = bigfloor ]; then
  mkdir -p $B/res_in && ln -sfn $IN $B/res_in/fac-floor-2 && ln -sf $OLD/creek-beach-q.zip $B/res_in/creek-beach-q.zip || exit 3
  cd $RUN/app && UI_PYTHON=/tmp/rpcam/bin/python3 CHROME=/tmp/rpcam/chrome/opt/google/chrome/chrome RES_IN=$B/res_in \
    HOME_RO=/home/jovyan/users/bulat/rp_phaseB/demo_20261110 RPCAM_OUT=$RUN/out RPCAM_SHA=$SHA sh tools/oracle_bigfloor.sh
  exit $?
fi
cd $RUN/app && PY=$B/venv/bin/python RPSB_SHA=$SHA RPSB_INPUT="$F/$SRC rc=$(cat $F/$SRC/rc 2>/dev/null)" sh tools/oracle_bigserver.sh $RUN $IN $OLD/creek-beach-q.zip $OLD/video.mp4 $B/input/a13e6910c4953faa8c06609147fbe679e0e48951/fac-floor-2 shared_floor2=$ACC/fac-floor-2 shared_building=$ACC/fac-building
[ -f $RUN/result.json ] || exit 1
EOF
$SSH "R=\$HOME/rp_server_big/$RUNS/$SHA; rm -rf \$R && mkdir -p \$R && git clone -q \$HOME/rp_server_big/repo.git \$R/app 2>/dev/null; git -C \$R/app checkout -q $SHA && cat > \$R/run.sh" < "$LT/run.sh" || die "prepare run"
$SSH "cd \$HOME/rp_server_big/$RUNS/$SHA && (setsid nohup sh -c 'sh run.sh $SHA $MODE $RUNS > log 2>&1; echo \$? > rc' > /dev/null 2>&1 < /dev/null &)" || die "launch"
echo "x4_bigserver: $SHA launched in \$HOME/rp_server_big/$RUNS/$SHA" >&2
miss=0
while :; do
  sleep 20
  r=$($SSH "cat \$HOME/rp_server_big/$RUNS/$SHA/rc 2>/dev/null || echo running") || { miss=$((miss+1)); [ $miss -gt 30 ] && die "x4 unreachable"; continue; }
  miss=0; [ "$r" = running ] || break
done
$SSH "cat \$HOME/rp_server_big/$RUNS/$SHA/log"
echo "x4_bigserver: commit $SHA rc $r" >&2
exit "$r"
