import base64
import copy
import hashlib
import io
import json
import os
import re
import shutil
import struct
import threading
import zipfile
from . import scenes
from .model import MAX_BLOB, MAX_FILES, MAX_INLINE, MAX_TOTAL, validate_project

MAX_ENTRIES = MAX_FILES+1000  # files of both kinds, scene bundles, project.json, README
MODEL_MIMES = ('model/gltf-binary','model/gltf+json')

def is_model(f):
    """A GLB/glTF asset: served by address (url), not inlined as base64 in the project JSON."""
    return f.get('mime') in MODEL_MIMES or str(f.get('name','')).lower().endswith(('.glb','.gltf'))

def _base_entries(z):
    """{kind: {id: archivePath}} of an open portable project."""
    p=json.loads(z.read('project.json'));out={}
    for kind in ['sources','assets']:
        out[kind]={f['id']:f['archivePath'] for f in p.get(kind,[]) if isinstance(f,dict) and isinstance(f.get('id'),str) and isinstance(f.get('archivePath'),str) and f['archivePath'].startswith(kind+'/')}
    return out

class Refs:
    """Files of a project sent without data (models listed by url): their content is found on the server —
    in base (path of the project's current zip) by id, else by resolve(file) -> (zip path, asset id) | None (the file's url).
    Every archive is opened ONCE and everything (its project.json, entries, bytes) is read through that open file: a save that replaces
    it meanwhile (os.replace) does not mix the old directory with the new file. One found nowhere is an error naming it.
    Use as a context manager: the zips stay open for copying."""
    def __init__(self,project,base=None,resolve=None):
        self.zips={};self.found={'sources':{},'assets':{}};self.sizes={'sources':{},'assets':{}}
        try:
            if not isinstance(project,dict): return
            refs=[(k,f) for k in ['sources','assets'] for f in (project.get(k) if isinstance(project.get(k),list) else []) if isinstance(f,dict) and 'data' not in f]
            entries=self.entries(base) if refs and base is not None else {}
            for kind,f in refs:
                hit=(base,entries[kind][f['id']]) if f.get('id') in entries.get(kind,{}) else None
                if hit is None and resolve and isinstance(f.get('id'),str):
                    r=resolve(f)  # (path, asset id): the entry is looked up in THIS open file's project.json
                    if r and r[1] in self.entries(r[0]).get('assets',{}): hit=(r[0],self.entries(r[0])['assets'][r[1]])
                if hit is None: raise ValueError(f'Ресурс «{str(f.get("name") or f.get("id"))[:200]}» без содержимого data и не найден на сервере')
                self.found[kind][f['id']]=hit;self.sizes[kind][f['id']]=self.open(hit[0]).getinfo(hit[1]).file_size
        except BaseException: self.close();raise
    def open(self,path):
        key=str(path)
        if key not in self.zips: self.zips[key]=zipfile.ZipFile(path)
        return self.zips[key]
    def entries(self,path):
        key=('entries',str(path))
        if key not in self.zips: self.zips[key]=_base_entries(self.open(path))
        return self.zips[key]
    def copy(self,kind,fid,z,path):
        """The content into the zip being written, as the old archive keeps it: never through the request or memory whole."""
        src_path,entry=self.found[kind][fid];src=self.open(src_path)
        copy_entry(src,src.getinfo(entry),z,path)
    def close(self):
        for z in self.zips.values():
            if isinstance(z,zipfile.ZipFile): z.close()
        self.zips={}
    def __enter__(self): return self
    def __exit__(self,*_): self.close()

def copy_entry(src,info,z,name):
    """A zip entry of the open archive src (zipfile.ZipFile) into the zip z (being written) under a new name, its compressed bytes as they
    are: no inflate, no deflate (a floor: 1158 models, ~11 s -> ~1.5 s). The bytes are read through src's own open file, the one its
    directory (info) came from — never by the path again: a save replacing the file meanwhile cannot slip other bytes under info's CRC.
    The local header must be info's (signature and name), else an error. Encrypted or unusual entries are copied the usual way."""
    if info.flag_bits&0x1 or info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) or not hasattr(z,'start_dir') or not hasattr(src,'_lock'):
        with src.open(info) as r, z.open(name,'w') as w: shutil.copyfileobj(r,w,1024*1024)
        return
    out=zipfile.ZipInfo(name,info.date_time);out.compress_type=info.compress_type;out.CRC=info.CRC
    out.compress_size=info.compress_size;out.file_size=info.file_size;out.external_attr=info.external_attr
    out.flag_bits=info.flag_bits&0x6  # the deflate level bits; no data descriptor: the sizes are in the header
    with src._lock:
        fp=src.fp;fp.seek(info.header_offset);head=fp.read(30)
        if len(head)<30 or head[:4]!=b'PK\x03\x04': raise ValueError('Повреждённая запись архива')
        n,m=struct.unpack('<HH',head[26:30]);own=fp.read(n)
        if own not in (info.orig_filename.encode('utf-8'),info.orig_filename.encode('cp437','replace')): raise ValueError('Запись архива не совпадает с его оглавлением')
        fp.seek(info.header_offset+30+n+m)
        z._writecheck(out);z._didModify=True
        out.header_offset=z.fp.tell();z.fp.write(out.FileHeader(False))
        left=info.compress_size
        while left>0:
            chunk=fp.read(min(left,1024*1024))
            if not chunk: raise ValueError('Обрезанная запись архива')
            z.fp.write(chunk);left-=len(chunk)
    z.filelist.append(out);z.NameToInfo[out.filename]=out;z.start_dir=z.fp.tell()

def validate_refs(project,base=None,resolve=None):
    """validate_project for a project from the client whose models may come by url (no data) -> (project, warnings)."""
    with Refs(project,base,resolve) as refs: return validate_project(project,refs.sizes)

def build_project(project, base=None, resolve=None):
    """-> (zip bytes, validated project). Files without data are taken from the server (Refs), unchanged."""
    with Refs(project,base,resolve) as refs:
        p,_=validate_project(project,refs.sizes);out=io.BytesIO()
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for kind in ['sources','assets']:
                for index,f in enumerate(p[kind]):
                    safe=re.sub(r'[^\w.\-]','_',f['name'])[:150] or 'file'
                    path=f'{kind}/{index:03d}-{safe}'
                    if 'data' in f: z.writestr(path,base64.b64decode(f.pop('data')))
                    else: refs.copy(kind,f['id'],z,path)
                    f.pop('url',None)  # an address is never stored: the server gives its own on every open
                    f['archivePath']=path
            for s in p.get('scenes',[]):  # bundles live on the server; the portable project carries them along
                bundle=scenes.bundle_path(s['id'])
                if bundle.is_file():
                    path=f'scenes/{s["id"]}.tar.gz';z.write(bundle,path,compress_type=zipfile.ZIP_STORED);s['archivePath']=path
            z.writestr('project.json',json.dumps(p,ensure_ascii=False,allow_nan=False,indent=2))
            z.writestr('README.txt','RoomPlan portable project v1. project.json contains metric geometry and paths to every original source and generated asset. Files are never executable. Open the ZIP in RoomPlan to continue editing.\n')
        return out.getvalue(),p

def save_project(project, base=None, resolve=None):
    return build_project(project,base,resolve)[0]

def _read(z, url=None):
    """An open zip -> (project, warnings). url(asset) -> address: model assets are listed without data (only the zip directory is read)."""
    infos=z.infolist()
    if len(infos)>MAX_ENTRIES or sum(i.file_size for i in infos)>MAX_TOTAL: raise ValueError('Архив превышает лимиты')
    if len({i.filename for i in infos})!=len(infos): raise ValueError('Повторяющиеся пути в архиве')
    if any(i.filename.startswith(('/','\\')) or '..' in i.filename.replace('\\','/').split('/') for i in infos): raise ValueError('Небезопасный путь в архиве')
    if z.getinfo('project.json').file_size>30*1024*1024: raise ValueError('project.json слишком большой')
    p=json.loads(z.read('project.json'));sizes={'sources':{},'assets':{}};inline=[]
    for kind in ['sources','assets']:
        for f in p.get(kind,[]):
            if not isinstance(f,dict): continue
            f.pop('url',None)  # an address in an archive is not trusted: only the server's own route (url) is given
            path=f.pop('archivePath',None)
            if not path and 'data' not in f: raise ValueError(f'Ресурс «{str(f.get("name") or f.get("id"))[:200]}» без содержимого: нет ни data, ни файла в архиве')
            if path:
                if not path.startswith(kind+'/'): raise ValueError('Неверная ссылка на ресурс')
                if url and kind=='assets' and is_model(f) and isinstance(f.get('id'),str):
                    sizes[kind][f['id']]=z.getinfo(path).file_size;f.pop('data',None);f['url']=url(f)
                else: inline.append((f,path))
    scenes.validate_scene_refs(p.get('scenes',[]))
    # what is unpacked into memory (base64 in the answer, scene bundles) is bounded by its own limit, BEFORE reading:
    # a small zip of zeros must not unpack into gigabytes (MAX_TOTAL is only for models read one by one by url)
    unpacked=sum(z.getinfo(path).file_size for _,path in inline)+sum(z.getinfo(s['archivePath']).file_size for s in p.get('scenes',[]) if isinstance(s,dict) and isinstance(s.get('archivePath'),str) and s['archivePath'] in z.NameToInfo)
    if unpacked>MAX_INLINE: raise ValueError(f'Архив разворачивается в {unpacked//(1024*1024)} МБ: больше {MAX_INLINE//(1024*1024)} МБ вложенного содержимого')
    for f,path in inline: f['data']=base64.b64encode(z.read(path)).decode()
    for s in p.get('scenes',[]):
        path=s.pop('archivePath',None)
        if path:
            if path!=f'scenes/{s["id"]}.tar.gz': raise ValueError('Неверная ссылка на пакет сцены')
            s.update(scenes.store_bundle(s['id'],z.read(path),source=s.get('source')))
    return validate_project(p,sizes)

def unpacked_sizes(z):
    """-> (bytes of model assets, bytes of everything else that an import inlines: other files and scene bundles), from the zip directory."""
    p=json.loads(z.read('project.json')) if z.getinfo('project.json').file_size<=30*1024*1024 else {}
    models=other=0
    for kind in ['sources','assets']:
        for f in p.get(kind,[]) if isinstance(p.get(kind),list) else []:
            path=f.get('archivePath') if isinstance(f,dict) else None
            if not isinstance(path,str) or path not in z.NameToInfo: continue
            size=z.NameToInfo[path].file_size
            if kind=='assets' and is_model(f) and isinstance(f.get('id'),str): models+=size
            else: other+=size
    other+=sum(z.NameToInfo[s['archivePath']].file_size for s in p.get('scenes',[]) if isinstance(s,dict) and isinstance(s.get('archivePath'),str) and s['archivePath'] in z.NameToInfo)
    return models,other

def load_project(data):
    """A portable project sent as base64 (import): every file inlined as data."""
    try:
        raw=base64.b64decode(data,validate=True)
        if len(raw)>MAX_TOTAL: raise ValueError('Архив слишком большой')
        with zipfile.ZipFile(io.BytesIO(raw)) as z: return _read(z)
    except ValueError: raise
    except Exception as e: raise ValueError('Не удалось открыть переносимый проект RoomPlan') from e

def read_archive(path, url=None):
    """A portable project kept on disk, as the app opens it: model assets carry url(asset) instead of data and are not read."""
    try:
        if os.path.getsize(path)>MAX_TOTAL: raise ValueError('Архив слишком большой')
        with zipfile.ZipFile(path) as z: return _read(z,url)
    except ValueError: raise
    except Exception as e: raise ValueError('Не удалось открыть переносимый проект RoomPlan') from e

_INDEX={};_INDEX_LOCK=threading.Lock()
def _asset_index(path):
    """{asset id: (archivePath, mime)} of an archive, cached by (path, mtime, size): project.json is parsed once, not per model."""
    st=os.stat(path);key=(str(path),st.st_mtime_ns,st.st_size)
    with _INDEX_LOCK:
        if key in _INDEX: return _INDEX[key]
    with zipfile.ZipFile(path) as z:
        p=json.loads(z.read('project.json'))
    index={f['id']:(f['archivePath'],f.get('mime')) for f in p.get('assets',[]) if isinstance(f,dict) and isinstance(f.get('id'),str) and isinstance(f.get('archivePath'),str) and f['archivePath'].startswith('assets/') and is_model(f)}
    with _INDEX_LOCK:
        for k in [k for k in _INDEX if k[0]==key[0]]: del _INDEX[k]  # an archive rewritten by a save
        while len(_INDEX)>=16: del _INDEX[next(iter(_INDEX))]
        _INDEX[key]=index
    return index

def asset_entry(path, asset_id):
    """The zip entry of a model asset; KeyError if the archive has no such model."""
    return _asset_index(path)[asset_id][0]

def read_asset(path, asset_id):
    """A model asset of an archive on disk -> (bytes, mime, etag); KeyError if it has no such model."""
    entry,mime=_asset_index(path)[asset_id]
    with zipfile.ZipFile(path) as z:
        info=z.getinfo(entry)
        if info.file_size>MAX_BLOB: raise ValueError('Файл превышает 100 МБ')
        data=z.read(info)
    return data,(mime if mime in MODEL_MIMES else 'model/gltf-binary' if entry.lower().endswith('.glb') else 'model/gltf+json'),'"'+hashlib.sha256(data).hexdigest()[:40]+'"'
