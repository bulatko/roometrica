# Release: the building-scale server and client on the owner's Mac

The branch `building-20261117` (the server for a floor-sized project + the client of `replay-20261117`) replaces the code in the owner's
working copy `~/workspace/roomplan-anton`. Done by the orchestrator, on the owner's word, with **one restart** of his server (port 8765).
Rehearsed on x4 on a copy of a data directory built like the owner's: `sh tools/x4_bigserver.sh release`, judged by `tools/check_release.sh`.

## 0. Do NOT release this server without the client that understands `stored`

«Открыть проект ZIP» of an archive with models now STORES it on the server as a new local project B and answers
`{stored: true, id: B, kind: 'local', project, warnings}`. A client that does not know `stored` keeps the project it had open (A) as its
current one: the imported content is shown, and the next «Сохранить» writes it into A — **A is lost**. The release needs a commit of
`replay-20261117` (dj83sua) that, on `stored: true`, opens B as a saved project (`currentId = id`) — merged into this branch.
Gate: `tools/release_check.sh` exits 4 («клиент … НЕТ — выкатывать нельзя») while the served client has no handling of `stored` next to its
call of `/api/import/project`; `tools/check_release.sh` (4) is red until then.

## 1. What changes on the machine

| What | Change |
|---|---|
| Code | `git checkout <release commit>` in `~/workspace/roomplan-anton` (server.py, roomplan/, web/, tools/) |
| Server | one restart: the same command, the same port 8765, the same data directory |
| Data | **nothing is migrated**. The project archive format is the same (`project.json` + files in the zip, `archivePath`); new fields (`levels`, `recordings`, `keepHeight`, `patch`) only pass through |
| Python packages | none new (requirements.txt unchanged) |

What the new server writes that the old one did not:
- a saved project: the same format; unchanged models are copied as their compressed zip entries (any unzip reads them);
- «Открыть проект ZIP» of an archive with models: a new local project `projects/<id>/` (project.zip = source.zip = the archive as received).

## 2. Steps

1. (recommended) a copy of the data directory: `cp -a <data dir> <data dir>.bak-$(date +%Y%m%d)` — the projects stay usable by both servers anyway (section 4).
2. `cd ~/workspace/roomplan-anton && git fetch <bundle or remote> && git checkout <release commit>`; note the previous commit (`git rev-parse HEAD` before) for a rollback.
3. Restart the server the way it is started now (same port, same `ROOMPLAN_DATA_DIR` / `.env`).
4. Check (must print RELEASE CHECK OK, exit 0; exit 4 = the client without `stored`, see 0 — roll back): `sh tools/release_check.sh http://127.0.0.1:8765/ demo-creek-beach-q <a faculty project id>` → `RELEASE CHECK OK`
   (reads only: the list without broken projects; an old and a faculty project open; one model by its url — 200 `model/gltf-binary`,
   then 304 with ETag; the project's video answers a Range with 206). Then a reload of the page in the browser (the client is new).

## 3. Rollback

`git checkout <previous commit>` + the same restart. No data step.
- Projects that existed before the release: open and save as before (rehearsal S3).
- Projects saved by the new server (local copies, first saves of demos): **open and save on the old server** (rehearsal S3: every one 200,
  models byte for byte the same) — the format did not change.
- A project imported by the new server through «Открыть проект ZIP» that is bigger than the old server's limits (a floor: 1160 zip
  entries > 205, 1158 models > 100 assets): stays in the list, **does not open on the old server** (rehearsal S3: 400 «Архив превышает
  лимиты»), its files are untouched and it opens again after a return to the new server. Nothing to clean up; deleting it is the owner's
  choice.
- Not rehearsed: a demo archive installed by the new installer while the new server ran (several videos of one slug) — after a rollback
  the old server sees the archive as before; its extra videos stay in `demo_videos/` unused.

## 4. Proof (x4 rehearsal, `release_runs/<sha>/result.json`)

S1 old server 0c74d63 on a data directory with creek-beach-q and the faculty's pilots installed by the OLD installer, two local copies
saved the old way → S2 this server: every project opens (models by url, byte for byte the archive's), `release_check.sh` OK, the copies
saved again without sending models, a pilot's first save, the floor's ZIP imported (stored) → S3 the old server again: every project
opens and saves, except the imported floor (reported by name). `tools/check_release.sh` prints the table of each step.
