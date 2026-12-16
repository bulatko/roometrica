#!/bin/sh
# tools/oracle_bigfloor.sh on the owner's Mac through the SILENT runner only (../mac_tools/mac_run.sh: stand ~/rp_oracle, headless Chrome,
# low priority; never the owner's server on 8765), then the log and the result to /root/workspace/rp_brand/bigfloor/:
#   mac.log, mac/result.json, mac/floor_*.png, mac/creek_*.png       Exit: mac_run.sh's code (3 = the Mac is asleep: wait, repeat).
set -u
cd "$(dirname "$0")/.." || exit 2
BRAND=${BIGFLOOR_DIR:-/root/workspace/rp_brand/bigfloor}; OUT=../wall_out/bigfloor
mkdir -p "$BRAND/mac" || exit 2
rm -rf "$OUT"
if [ $# -ge 2 ]; then  # one project: <dir under ~/rp_oracle/res_in> <slug> [name] -> $BRAND/v4/<name>/ and $BRAND/v4/<name>.log
  NAME=${3:-$2}; OUT=../wall_out/$NAME; rm -rf "$OUT"; mkdir -p "$BRAND/v4/$NAME"
  sh ../mac_tools/mac_run.sh tools/oracle_bigfloor.sh "$1" "$2" "$NAME" > "$BRAND/v4/$NAME.log.part" 2>&1; rc=$?
  mv "$BRAND/v4/$NAME.log.part" "$BRAND/v4/$NAME.log"
  if [ $rc -eq 0 ] && [ -f "$OUT/result.json" ]; then rm -f "$BRAND/v4/$NAME"/*; cp "$OUT"/* "$BRAND/v4/$NAME/"; fi
  tail -6 "$BRAND/v4/$NAME.log"; exit $rc
fi
sh ../mac_tools/mac_run.sh tools/oracle_bigfloor.sh > "$BRAND/mac.log.part" 2>&1; rc=$?
mv "$BRAND/mac.log.part" "$BRAND/mac.log"
if [ $rc -eq 0 ] && [ -f "$OUT/result.json" ]; then rm -f "$BRAND"/mac/*; cp "$OUT"/* "$BRAND/mac/"; fi
tail -4 "$BRAND/mac.log"; exit $rc
