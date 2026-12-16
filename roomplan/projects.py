"""Local projects kept on the server: ROOMPLAN_DATA_DIR/projects/<id>/ with
project.zip (current edits, the portable format of storage.save_project), source.zip (never rewritten: what came from video),
meta.json (name, dates, demo slug, card summary) and an optional thumb.jpg|png.
Installed demo archives (demo.py) are listed too, as id demo-<slug>; their first save creates a local copy whose source is the archive, byte for byte."""
import base64
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from . import demo
from .model import polygon_area
from .scenes import data_dir
from urllib.parse import unquote
from .model import MAX_INLINE, MAX_TOTAL
from .storage import asset_entry, build_project, load_project, read_archive, read_asset, unpacked_sizes

LOCAL_ID=re.compile(r'[0-9a-f]{12}')
ASSET_URL=re.compile(r'/api/projects/([^/?#]+)/(source/)?asset/([^?#]+)')  # demo.asset_url
DEMO_PREFIX='demo-'
MAX_THUMB=512*1024
class NotFound(Exception): pass
LOCK=threading.Lock()  # one writer at a time: the server is threaded

def root():
    return data_dir()/'projects'

def kind(pid):
    """-> ('local', dir) | ('demo', slug); ValueError on a malformed id."""
    if isinstance(pid,str) and LOCAL_ID.fullmatch(pid): return 'local',root()/pid
    if isinstance(pid,str) and pid.startswith(DEMO_PREFIX):
        slug=pid[len(DEMO_PREFIX):];demo.project_path(slug);return 'demo',slug
    raise ValueError('Неверный идентификатор проекта')

def write_atomic(path,data):
    tmp=path.with_name(f'.{path.name}.{secrets.token_hex(4)}.part')
    with open(tmp,'wb') as f: f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def summary(p):
    walls=[[round(c,2) for c in [*w['a'],*w['b']]] for w in p.get('walls',[])[:600]]
    return {'area':round(sum(polygon_area(r['polygon']) for r in p.get('rooms',[])),2),'rooms':len(p.get('rooms',[])),'walls':walls}

def read_meta(d):
    meta=json.loads((d/'meta.json').read_text(encoding='utf-8'))
    if not isinstance(meta,dict) or not (d/'project.zip').is_file() or not (d/'source.zip').is_file(): raise ValueError('Неполный проект')
    return meta

def thumb_file(d):
    return next((d/n for n in ['thumb.jpg','thumb.png'] if (d/n).is_file()),None)

def local_dirs():
    return sorted(d for d in root().iterdir() if d.is_dir() and LOCAL_ID.fullmatch(d.name)) if root().is_dir() else []

def listing():
    """-> {projects:[...]}: local copies (newest first), then demo archives without a local copy (default first).
    A project that cannot be read is listed as broken rather than failing the whole list."""
    local=[];copied=set()
    for d in local_dirs():
        try:
            meta=read_meta(d);copied.add(meta.get('demoSlug'))
            local.append({'id':d.name,'kind':'local','name':str(meta.get('name') or d.name),'created':meta.get('created'),'updated':meta.get('updated'),
                          'demoSlug':meta.get('demoSlug'),'thumb':bool(thumb_file(d)),**(meta.get('summary') if isinstance(meta.get('summary'),dict) else {})})
        except (OSError,ValueError,TypeError) as e: local.append({'id':d.name,'kind':'local','name':d.name,'broken':True,'error':str(e)[:200]})
    local.sort(key=lambda p:-(p.get('updated') or 0))
    demos=[]
    for item in demo.listing()['projects']:
        if item['slug'] in copied: continue
        path=demo.project_path(item['slug'])
        try:
            with zipfile.ZipFile(path) as z: p=json.loads(z.read('project.json'))
            demos.append({'id':DEMO_PREFIX+item['slug'],'kind':'demo','name':item['name'],'demoSlug':item['slug'],'default':item['default'],'updated':path.stat().st_mtime,**summary(p)})
        except (OSError,KeyError,ValueError,TypeError,zipfile.BadZipFile) as e: demos.append({'id':DEMO_PREFIX+item['slug'],'kind':'demo','name':item['name'],'broken':True,'error':str(e)[:200]})
    return {'projects':local+demos}

def _local(pid):
    k,d=kind(pid)
    if k!='local' or not d.is_dir(): raise NotFound('Проект не найден')
    return d,read_meta(d)

def open_project(pid):
    """-> {id, kind, project, warnings, demoSlug}."""
    k,ref=kind(pid)
    if k=='demo':
        path=demo.project_path(ref)
        if not path.is_file(): raise NotFound('Проект не найден')
        p,w=demo.from_archive(path,ref,demo.asset_url(pid));return {'id':pid,'kind':'demo','project':p,'warnings':w,'demoSlug':ref}
    d,meta=_local(pid)
    p,w=read_archive(d/'project.zip',demo.asset_url(pid))
    return {'id':pid,'kind':'local','project':p,'warnings':w,'demoSlug':meta.get('demoSlug'),'updated':meta.get('updated')}

def source(pid):
    """The unchanged version as received from video, read only."""
    k,ref=kind(pid)
    if k=='demo': return open_project(pid)
    d,meta=_local(pid);path=d/'source.zip';url=demo.asset_url(pid,source=True)
    p,w=demo.from_archive(path,meta['demoSlug'],url) if meta.get('demoSlug') else read_archive(path,url)
    return {'id':pid,'kind':'source','project':p,'warnings':w,'demoSlug':meta.get('demoSlug')}

def archive_path(pid,source=False):
    """-> path of the zip a project is opened from: a demo archive, a local copy's project.zip, or (source=True) its source.zip."""
    k,ref=kind(pid)
    if k=='demo':
        path=demo.project_path(ref)
        if not path.is_file(): raise NotFound('Проект не найден')
        return path
    d,_=_local(pid);return d/('source.zip' if source else 'project.zip')

def asset(pid,asset_id,source=False):
    """A model asset, read straight from the project's zip -> (bytes, mime, etag)."""
    try: return read_asset(archive_path(pid,source),asset_id)
    except KeyError: raise NotFound('Ресурс не найден') from None

def resolve_url(f):
    """A model sent without data -> (zip path, asset id) of the project its url names (demo.asset_url), or None; the entry itself is
    looked up by storage.Refs in the file it keeps open. Any route taking a project from the client finds the models this way."""
    m=ASSET_URL.fullmatch(f.get('url')) if isinstance(f.get('url'),str) else None
    if not m: return None
    try: path=archive_path(unquote(m[1]),bool(m[2]));asset_entry(path,unquote(m[3]));return path,unquote(m[3])
    except (ValueError,NotFound,KeyError,OSError,zipfile.BadZipFile): return None

def own_urls(p):
    """A project going back to the client after validation: a file with data carries no url; one by url gets the server's own address
    (resolve_url accepted it, so it names this server's route)."""
    for kind in ['sources','assets']:
        for f in p.get(kind,[]):
            u=f.pop('url',None);m=ASSET_URL.fullmatch(u) if isinstance(u,str) and 'data' not in f else None
            if m: f['url']=demo.asset_url(unquote(m[1]),bool(m[2]))({'id':unquote(m[3])})
    return p

def thumbnail(pid):
    d,_=_local(pid);f=thumb_file(d)
    if not f: raise NotFound('Нет миниатюры')
    return f.read_bytes(),'image/jpeg' if f.suffix=='.jpg' else 'image/png'

def _thumb(data):
    """data:image/jpeg|png;base64,... -> (bytes, file name) or None."""
    if not data: return None
    if not isinstance(data,str) or len(data)>MAX_THUMB*1.4: raise ValueError('Миниатюра слишком большая')
    head,_,body=data.partition(',');raw=base64.b64decode(body,validate=True)
    if head=='data:image/jpeg;base64' and raw[:3]==b'\xff\xd8\xff': return raw,'thumb.jpg'
    if head=='data:image/png;base64' and raw[:8]==b'\x89PNG\r\n\x1a\n': return raw,'thumb.png'
    raise ValueError('Миниатюра: ожидается JPEG или PNG')

def _write(d,meta,archive,thumb):
    if thumb:
        for n in ['thumb.jpg','thumb.png']:
            if n!=thumb[1] and (d/n).exists(): (d/n).unlink()
        write_atomic(d/thumb[1],thumb[0])
    write_atomic(d/'project.zip',archive)
    write_atomic(d/'meta.json',json.dumps(meta,ensure_ascii=False,indent=1).encode())

def _new(source_raw,archive,meta,thumb):
    """A complete directory appears at once: built aside, then renamed."""
    root().mkdir(parents=True,exist_ok=True)
    pid=secrets.token_hex(6);part=root()/f'.{pid}.part';part.mkdir()
    try:
        write_atomic(part/'source.zip',source_raw);meta={**meta,'id':pid};_write(part,meta,archive,thumb);os.replace(part,root()/pid)
    except BaseException: shutil.rmtree(part,ignore_errors=True);raise
    return pid

def _meta(p,**extra):
    now=round(time.time(),3);return {'name':p['name'],'created':now,'updated':now,'summary':summary(p),**extra}

def save(pid,project,thumb=None):
    """Write the edits (validated, atomic). A demo id becomes a local copy on first save; the source is never rewritten. -> {id, updated}."""
    shot=_thumb(thumb)
    k,ref=kind(pid)
    with LOCK:
        if k=='demo':
            for d in local_dirs():  # already copied (another tab): save into that copy
                try:
                    if read_meta(d).get('demoSlug')==ref: pid,k=d.name,'local';break
                except (OSError,ValueError,TypeError): continue
        # models sent without data (by url) are taken from the archive being replaced: the copy's project.zip or the demo archive
        archive,p=build_project(project,archive_path(pid),resolve_url)
        if k=='demo':
            path=demo.project_path(ref)
            pid=_new(path.read_bytes(),archive,_meta(p,demoSlug=ref),shot)
        else:
            d,meta=_local(pid);meta={**meta,'name':p['name'],'updated':round(time.time(),3),'summary':summary(p)};_write(d,meta,archive,shot)
    return {'id':pid,'updated':read_meta(root()/pid)['updated']}

def create(project):
    """A new local project; its source is the project as created."""
    archive,p=build_project(project,resolve=resolve_url)
    with LOCK: pid=_new(archive,archive,_meta(p),None)
    return {'id':pid}

def import_zip(data):
    """«Открыть проект ZIP». An archive WITH models (GLB/glTF assets) is stored as a new local project, byte for byte (its source too), and
    answered as a stored one: {stored: true, id, kind:'local', project (models by url), warnings} — the answer stays light whatever the size
    of the models (a floor: 1158 models, 28–272 MB). An archive without models opens as before: {project, warnings}, nothing stored,
    within the inline limit (250 MB). What would be inlined anyway (other files, scene bundles) over that limit is refused before anything
    is unpacked or written (the zip bomb)."""
    try:
        raw=base64.b64decode(data,validate=True)
        if len(raw)>MAX_TOTAL: raise ValueError('Архив слишком большой')
        with zipfile.ZipFile(io.BytesIO(raw)) as z: models,other=unpacked_sizes(z)
    except ValueError: raise
    except Exception as e: raise ValueError('Не удалось открыть переносимый проект RoomPlan') from e
    if not models:
        p,w=load_project(data);return {'project':p,'warnings':w}
    if other>MAX_INLINE: raise ValueError(f'Архив разворачивается в {other//(1024*1024)} МБ без моделей: больше {MAX_INLINE//(1024*1024)} МБ вложенного содержимого')
    root().mkdir(parents=True,exist_ok=True);tmp=root()/f'.import.{secrets.token_hex(4)}.zip'
    try:
        tmp.write_bytes(raw);p,_=read_archive(tmp,lambda f:'')  # the same loader that will open it: refused here, nothing stored
    finally: tmp.unlink(missing_ok=True)
    with LOCK: pid=_new(raw,raw,_meta(p),None)
    return {'stored':True,**open_project(pid)}

def delete(pid):
    """Only a local copy; an installed demo archive is the source and stays."""
    k,d=kind(pid)
    if k=='demo': raise ValueError('Исходник по видео не удаляется')
    if not d.is_dir(): raise NotFound('Проект не найден')
    with LOCK:
        trash=root()/f'.{d.name}.{secrets.token_hex(4)}.del';os.replace(d,trash);shutil.rmtree(trash,ignore_errors=True)
    return {'deleted':pid}
