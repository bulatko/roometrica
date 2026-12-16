"""The showcase of the projects screen (Bulat 19.11): a few demo projects in a set order, each a card with a cover and facts.
Metadata: ROOMPLAN_DATA_DIR/demo_project/showcase.json
  {"title": "...", "note": "...", "excludeRooms"?: "<regex of room names left out besides the patches>",
   "items": [{"slug", "title", "subtitle", "note"?, "excludeRooms"?, "coverTime"?, "coverRecord"?}, ...]}
Facts of a card as the editor counts them (web/app.js renderStats): rooms without patches (is_patch), the area without the
floor patches that belong to no room (in_area).
covers: demo_project/<slug>.cover.jpg (tools/make_covers.py). The order, names and subtitles come only from this file.
A showcase demo is listed always, also when a local copy of it exists (projects.listing hides such a demo from its own list).
No file, an unreadable one or no items: the showcase is empty and the projects screen shows the plain list as before."""
import json
import re
import threading
import zipfile
from . import demo
from .model import polygon_area

COVER='{}.cover.jpg'
_cache={};_lock=threading.Lock()  # facts by (slug, mtime, size): the office's project.json is ~9 MB, read once per archive


def is_patch(r):
    """web/scene.js isPatch: a floor patch or a part of a room, not a room of its own."""
    return r.get('patch') is True or bool(re.fullmatch(r'f\d+',str(r.get('id') or '')))


def in_area(r):
    """web/app.js inArea: rooms and the parts of a room (a patch with its room in `zone`) count, floor patches without a room do not."""
    return not is_patch(r) or bool(r.get('zone'))


def path():
    return demo.root()/'showcase.json'


def load():
    """-> the metadata dict; {} when absent or unreadable."""
    try: data=json.loads(path().read_text(encoding='utf-8'))
    except (OSError,ValueError): return {}
    return data if isinstance(data,dict) else {}


def _facts(slug,exclude):
    archive=demo.project_path(slug);st=archive.stat();key=(slug,st.st_mtime_ns,st.st_size,exclude)
    with _lock:
        if key in _cache: return _cache[key]
    with zipfile.ZipFile(archive) as z: p=json.loads(z.read('project.json'))
    skip=re.compile(exclude) if exclude else None
    rooms=[r for r in p.get('rooms',[]) if isinstance(r,dict) and not (skip and skip.search(str(r.get('name') or '')))]
    levels=p.get('levels') if isinstance(p.get('levels'),list) else []
    video=p.get('demoVideo') if isinstance(p.get('demoVideo'),dict) else {}
    records=p.get('recordings') if isinstance(p.get('recordings'),list) else []
    facts={'projectName':str(p.get('name') or slug),'area':round(sum(polygon_area(r['polygon']) for r in rooms if in_area(r)),1),
           'rooms':sum(not is_patch(r) for r in rooms),
           'objects':len(p.get('objects',[])),'walls':len(p.get('walls',[])),'floors':max(1,len(levels)),
           'videoSec':float(video.get('durationSec') or 0) or None,'records':len(records) if len(records)>1 else 0}
    with _lock: _cache.clear() if len(_cache)>64 else None;_cache[key]=facts
    return facts


def listing():
    """-> {title, note, items:[{id, slug, name, subtitle, note, area, rooms, objects, walls, floors, videoSec, records, cover}]}.
    An item whose archive is missing is left out; one that cannot be read is listed as broken."""
    meta=load();items=[]
    for it in meta.get('items') or []:
        if not isinstance(it,dict): continue
        slug=it.get('slug')
        try:
            archive=demo.project_path(slug)
        except ValueError: continue
        if not archive.is_file(): continue
        cover=demo.root()/COVER.format(slug)
        entry={'id':demo_id(slug),'slug':slug,'subtitle':str(it.get('subtitle') or ''),'note':str(it.get('note') or ''),
               'cover':int(cover.stat().st_mtime) if cover.is_file() else None}
        try:
            f=_facts(slug,it.get('excludeRooms',meta.get('excludeRooms')) or None)
            entry.update(f,name=str(it.get('title') or f['projectName']))
        except (OSError,KeyError,ValueError,TypeError,re.error,zipfile.BadZipFile) as e:
            entry.update(name=str(it.get('title') or slug),broken=True,error=str(e)[:200])
        items.append(entry)
    return {'title':str(meta.get('title') or ''),'note':str(meta.get('note') or ''),'items':items}


def demo_id(slug):
    return 'demo-'+slug


def cover(slug):
    """-> (bytes, mime) of a showcase item's cover; FileNotFoundError when there is none, ValueError on a bad slug."""
    f=demo.project_path(slug).with_name(COVER.format(slug))
    if slug not in [i.get('slug') for i in load().get('items') or [] if isinstance(i,dict)] or not f.is_file(): raise FileNotFoundError(slug)
    return f.read_bytes(),'image/jpeg'
