#!/bin/sh
# Oracle run of the building-scale server on x4 (started by tools/x4_bigserver.sh from a checkout of HEAD).
#   sh tools/oracle_bigserver.sh <out dir> <floor dir> <old project.zip> <old video>
# Writes <out dir>/result.json with raw numbers; tools/check_server_big.sh judges them. PY = python with pytest, numpy, trimesh.
# Base server tests: every tests/test_*.py except the new test_big_*; one test of web/ is deselected (BASE_DESELECT below).
set -u
cd "$(dirname "$0")/.." || exit 2
OUT=$1; FLOOR=$2; OLD=$3; OLDV=$4
PY=${PY:-python3}
export PYTHONDONTWRITEBYTECODE=1 NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
# Red on 0c74d63 already (web/ dropped #video-panel-toggle in 5ad841a, the test was not updated): not a server test.
BASE_DESELECT=tests/test_demo_project.py::PanelTests::test_page_has_the_video_panel
mkdir -p "$OUT"; T=$(mktemp -d "${TMPDIR:-/tmp}/rp_server_big_o.XXXXXX") || exit 2
trap 'rm -rf "$T"' EXIT INT TERM
BASE=$(ls tests/test_*.py | grep -v '^tests/test_big_')
echo "== (2) base server tests: $(echo $BASE | wc -w) files"
ROOMPLAN_DATA_DIR=$T/d0 PYTHONPATH=tests "$PY" -m pytest -q -p no:cacheprovider --color=no -W ignore --deselect "$BASE_DESELECT" --junitxml="$OUT/base.xml" $BASE > "$OUT/base.log" 2>&1; echo "base rc $?"; tail -1 "$OUT/base.log"
echo "== new tests"
ROOMPLAN_DATA_DIR=$T/d1 PYTHONPATH=tests "$PY" -m pytest -q -p no:cacheprovider --color=no -W ignore --junitxml="$OUT/big.xml" tests/test_big_server.py > "$OUT/big.log" 2>&1; echo "big rc $?"; tail -1 "$OUT/big.log"
echo "== (3)-(7) the floor"
"$PY" -u tests/test_big_floor.py "$FLOOR" "$OLD" "$OLDV" "$OUT/floor.json" > "$OUT/floor.log" 2>&1; echo "floor rc $?"; tail -2 "$OUT/floor.log"
# the same on the big build of the floor (models of 272 MB, faculty run a13e6910): the save without recompression, the stored import
# and on the accepted builds of the faculty (shared models: several objects, one assetId): args 5.. = <name>=<dir> (a bare dir = big)
for A in "${5:-}" "${6:-}" "${7:-}" "${8:-}"; do
  [ -n "$A" ] || continue
  case $A in *=*) N=${A%%=*}; D=${A#*=};; *) N=big; D=$A;; esac
  [ "$N" = shared_floor2 ] && SHARED2=$D
  [ -d "$D" ] || { echo "floor $N: нет $D"; continue; }
  "$PY" -u tests/test_big_floor.py "$D" "$OLD" "$OLDV" "$OUT/floor_$N.json" > "$OUT/floor_$N.log" 2>&1; echo "floor $N rc $?"; tail -1 "$OUT/floor_$N.log"
done
# Mutations: each must turn its section red (judged by check_server_big.sh)
mutate(){  # name file from to
  C=$T/m_$1; mkdir -p "$C"; cp -r roomplan server.py tools tests web "$C"/ || return 1
  "$PY" - "$C/$2" "$3" "$4" <<'EOF' || return 1
import sys;p,a,b=sys.argv[1:];s=open(p).read()
if s.count(a)!=1: sys.exit('mutation: %d matches in %s'%(s.count(a),p))
open(p,'w').write(s.replace(a,b))
EOF
  echo "== mutation $1"
  "$PY" -u "$C/tests/test_big_floor.py" "${5:-$FLOOR}" "$OLD" "$OLDV" "$OUT/mut_$1.json" > "$OUT/mut_$1.log" 2>&1; echo "mutation $1 rc $?"
}
mutate inline roomplan/storage.py "if url and kind=='assets' and is_model(f) and isinstance(f.get('id'),str):" "if False:" || echo "mutation inline not applied"
mutate save roomplan/projects.py "build_project(project,archive_path(pid),resolve_url)" "build_project(project)" || echo "mutation save not applied"
mutate export server.py "save_project(payload.get('project'),resolve=projects.resolve_url)" "save_project(payload.get('project'))" || echo "mutation export not applied"
# a save that loses the SHARED resources (kept only those of one object) on the accepted build with shared models -> (6) red
[ -n "${SHARED2:-}" ] && { mutate shared roomplan/storage.py "p,_=validate_project(project,refs.sizes);out=io.BytesIO()" "p,_=validate_project(project,refs.sizes);out=io.BytesIO();p['assets']=[a for a in p['assets'] if sum(1 for o in p['objects'] if o.get('assetId')==a.get('id'))<=1]" "$SHARED2" || echo "mutation shared not applied"; }
# the zip bomb (review of c7d1d28): one common limit of 2 GB for unpacking too -> tests/test_big_server.py::BombTests red
C=$T/m_bomb; mkdir -p "$C"; cp -r roomplan server.py tools tests "$C"/ && "$PY" - "$C/roomplan/model.py" <<'EOF2' && (cd "$C" && ROOMPLAN_DATA_DIR=$T/d2 PYTHONPATH=tests "$PY" -m pytest -q -p no:cacheprovider --color=no -W ignore --junitxml="$OUT/mut_bomb.xml" tests/test_big_server.py -k BombTests > "$OUT/mut_bomb.log" 2>&1); echo "mutation bomb: $(tail -1 "$OUT/mut_bomb.log")"
import sys;p=sys.argv[1];s=open(p).read();a='MAX_INLINE = 250 * 1024 * 1024'
if s.count(a)!=1: sys.exit('mutation bomb: no match')
open(p,'w').write(s.replace(a,'MAX_INLINE = MAX_TOTAL'))
EOF2
# «<имя> выше потолка» at the opening: the rule before (roomplan/model.py of 2695612) and now, on the floor and on creek-beach-q
mkdir -p "$T/prev" && cp -r roomplan "$T/prev/" && git show 2695612:roomplan/model.py > "$T/prev/roomplan/model.py" || echo "warnings: no previous model.py"
for side in prev:$T/prev now:$PWD; do
  (cd "${side#*:}" && ROOMPLAN_DATA_DIR=$T/dw "$PY" -c 'import json,sys
from roomplan.storage import read_archive
out={}
for k,p in [("floor",sys.argv[1]),("creek",sys.argv[2])]:
    w=read_archive(p,lambda f:"")[1];out[k]={"count":sum(1 for x in w if "выше потолка" in x),"ceiling":[x for x in w if "выше потолка" in x],"all":len(w)}
print(json.dumps(out,ensure_ascii=False))' "$(ls "$FLOOR"/*.zip | head -1)" "$OLD") > "$OUT/warnings_${side%%:*}.json" 2>"$OUT/warnings_${side%%:*}.log"
done
echo "warnings: before $(cut -c1-80 "$OUT/warnings_prev.json") after $(cut -c1-80 "$OUT/warnings_now.json")"
"$PY" - "$OUT" "${RPSB_SHA:-}" "${RPSB_INPUT:-}" <<'EOF'
import json,sys,xml.etree.ElementTree as ET
from pathlib import Path
out=Path(sys.argv[1]);R={'sha':sys.argv[2],'input':sys.argv[3]}
def junit(p):
    if not p.is_file(): return None
    r=ET.parse(p).getroot();s=r if r.tag=='testsuite' else r.find('testsuite')
    cases=s.findall('testcase');bad=[c.get('classname')+'::'+c.get('name') for c in cases if c.find('failure') is not None or c.find('error') is not None]
    skipped=[c.get('classname')+'::'+c.get('name') for c in cases if c.find('skipped') is not None]
    return {'tests':len(cases),'passed':len(cases)-len(bad)-len(skipped),'failed':len(bad),'failedNames':bad,'skipped':len(skipped),'skippedNames':skipped}
R['base']=junit(out/'base.xml');R['big']=junit(out/'big.xml');R['bombMutation']=junit(out/'mut_bomb.xml')
R['floor']=json.loads((out/'floor.json').read_text()) if (out/'floor.json').is_file() else None
R['floorBig']=json.loads((out/'floor_big.json').read_text()) if (out/'floor_big.json').is_file() else None
R['floors']={p.stem[6:]:json.loads(p.read_text()) for p in sorted(out.glob('floor_*.json'))}
R['warnings']={k:(json.loads((out/f'warnings_{k}.json').read_text()) if (out/f'warnings_{k}.json').is_file() and (out/f'warnings_{k}.json').stat().st_size else None) for k in ['prev','now']}
R['mutations']={m:(json.loads((out/f'mut_{m}.json').read_text()) if (out/f'mut_{m}.json').is_file() else None) for m in ['inline','save','export','shared']}
(out/'result.json').write_text(json.dumps(R,ensure_ascii=False,indent=1));print('result.json written')
EOF
