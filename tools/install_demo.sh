#!/bin/sh
# Install a built demo project and its source video into the app's data directory.
# Usage: tools/install_demo.sh <project.zip> <video.mp4> <slug> [--default]
#   <slug>     letters, digits, single - or _. Installing the same slug again replaces it.
#   A project with several videos (recordings[].video.file = <record>.webm) takes them all from beside the zip:
#   <slug>--<record>.webm (or <zip name>--<record>.webm); <video.mp4> is then the one of demoVideo.
#   --default  open this project on start. Without it the default does not change; the first project becomes the default.
set -eu
[ $# -ge 3 ] && [ $# -le 4 ] || { echo "Использование: $0 <project.zip> <video.mp4> <slug> [--default]" >&2; exit 2; }
ZIP=$1; VIDEO=$2; SLUG=$3; MAKE_DEFAULT=
if [ $# -eq 4 ]; then [ "$4" = "--default" ] || { echo "Неизвестный аргумент: $4" >&2; exit 2; }; MAKE_DEFAULT=1; fi
[ -f "$ZIP" ] || { echo "Нет файла проекта: $ZIP" >&2; exit 1; }
[ -f "$VIDEO" ] || { echo "Нет файла видео: $VIDEO" >&2; exit 1; }
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DATA=${ROOMPLAN_DATA_DIR:-}
[ -n "$DATA" ] || DATA=$(sed -n 's/^ROOMPLAN_DATA_DIR=//p' "$ROOT/.env" 2>/dev/null | tail -1)
[ -n "$DATA" ] || DATA=$ROOT/data
PY=$ROOT/.venv/bin/python
[ -x "$PY" ] || PY=python3
# The same loader the app uses: a project it would refuse is not installed.
# Models are checked from the zip directory, not read (a floor: ~1200 models, ~300 MB).
# Output: line 1 the demoVideo file, then one line per other recording file (<record>.webm).
LIST=$(ROOMPLAN_DATA_DIR="$DATA" PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$ROOT" "$PY" -c '
import sys
from roomplan.demo import project_path,video_path
from roomplan.storage import read_archive
slug=sys.argv[2]
project_path(slug)
p,_=read_archive(sys.argv[1],lambda f:"")
d=p.get("demoVideo") or {}
files=[d["file"]]
for r in p.get("recordings") or []:
    f=((r.get("video") if isinstance(r,dict) else None) or {}).get("file")
    if isinstance(f,str) and f not in files: files.append(f)
for f in files: video_path(slug+"--"+f)
print("\n".join(files))
' "$ZIP" "$SLUG")
FILE=$SLUG--$(printf '%s\n' "$LIST" | head -1)
DIR=$(dirname -- "$ZIP"); STEM=$(basename -- "$ZIP" .zip)
for REC in $(printf '%s\n' "$LIST" | tail -n +2); do  # every recording must be beside the zip
  [ -f "$DIR/$SLUG--$REC" ] || [ -f "$DIR/$STEM--$REC" ] || { echo "Нет видео записи: $DIR/$SLUG--$REC" >&2; exit 1; }
done
mkdir -p "$DATA/demo_project" "$DATA/demo_videos"
TARGET=$DATA/demo_videos/$FILE
cp "$VIDEO" "$TARGET.part" && mv "$TARGET.part" "$TARGET"
KEEP=" $FILE "
for REC in $(printf '%s\n' "$LIST" | tail -n +2); do
  SRC=$DIR/$SLUG--$REC; [ -f "$SRC" ] || SRC=$DIR/$STEM--$REC
  T=$DATA/demo_videos/$SLUG--$REC
  [ "$T" = "$TARGET" ] || { cp "$SRC" "$T.part" && mv "$T.part" "$T"; }
  KEEP="$KEEP$SLUG--$REC "
done
for OLD in "$DATA/demo_videos/$SLUG--"*; do  # videos of this slug the project no longer names
  [ -e "$OLD" ] || continue
  case "$KEEP" in *" $(basename -- "$OLD") "*) ;; *) rm -f -- "$OLD";; esac
done
cp "$ZIP" "$DATA/demo_project/$SLUG.zip.part" && mv "$DATA/demo_project/$SLUG.zip.part" "$DATA/demo_project/$SLUG.zip"
# The first project becomes the default, so a later install without --default cannot move it.
if [ -n "$MAKE_DEFAULT" ] || [ ! -f "$DATA/demo_project/default" ]; then
  printf '%s\n' "$SLUG" > "$DATA/demo_project/default.part" && mv "$DATA/demo_project/default.part" "$DATA/demo_project/default"
fi
echo "Установлено: $DATA/demo_project/$SLUG.zip"
echo "Видео: $TARGET"
N=$(printf '%s\n' "$LIST" | wc -l); [ "$N" -le 1 ] || echo "Записей: $N"
echo "Умолчание: $(cat "$DATA/demo_project/default")"
echo "Обновите страницу приложения."
