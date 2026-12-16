"""Installed demo projects (tools/install_demo.sh): several apartments, one opened on start, each with its source video.
Layout: ROOMPLAN_DATA_DIR/demo_project/<slug>.zip and default (text: slug), ROOMPLAN_DATA_DIR/demo_videos/<slug>--<file>."""
import json
import re
import zipfile
from urllib.parse import quote
from .scenes import data_dir
from .storage import read_archive

SLUG=re.compile(r'[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)*')  # no double dash: <slug>--<file> stays unambiguous
FILE_NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,220}')

def root():
    return data_dir()/'demo_project'

def project_path(slug):
    if not isinstance(slug,str) or len(slug)>60 or not SLUG.fullmatch(slug): raise ValueError('Неверный идентификатор проекта')
    return root()/f'{slug}.zip'

def video_path(name):
    if not isinstance(name,str) or not FILE_NAME.fullmatch(name) or '..' in name: raise ValueError('Неверное имя видео')
    return data_dir()/'demo_videos'/name

def slugs():
    return sorted(p.stem for p in root().glob('*.zip') if len(p.stem)<=60 and SLUG.fullmatch(p.stem)) if root().is_dir() else []

def default_slug():
    all_slugs=slugs()
    if not all_slugs: return None
    path=root()/'default'
    saved=path.read_text(encoding='utf-8').strip() if path.is_file() else ''
    return saved if saved in all_slugs else all_slugs[0]

def listing():
    """-> {projects:[{slug,name,default}]}, default project first; an unreadable archive is left out."""
    current=default_slug();out=[]
    for slug in slugs():
        try:
            with zipfile.ZipFile(project_path(slug)) as z: name=json.loads(z.read('project.json')).get('name')
        except (OSError,KeyError,ValueError,zipfile.BadZipFile): continue
        out.append({'slug':slug,'name':str(name or slug),'default':slug==current})
    out.sort(key=lambda p:not p['default'])
    return {'projects':out}

def installed(slug=None):
    """-> {project, warnings, slug}; project is null when nothing is installed under that slug. The video name is per slug."""
    slug=slug or default_slug()  # which project
    if slug is None: return {'project':None,'warnings':[],'slug':None}
    path=project_path(slug)
    if not path.is_file(): return {'project':None,'warnings':[],'slug':slug}
    project,warnings=from_archive(path,slug,asset_url(f'demo-{slug}'))
    return {'project':project,'warnings':warnings,'slug':slug}

def asset_url(pid,source=False):
    """-> url(asset): the address a model asset of project pid (its source with source=True) is served from (server.py)."""
    base=f'/api/projects/{quote(pid,safe="")}'+('/source' if source else '')+'/asset/'
    return lambda f:base+quote(f['id'],safe='')

def from_archive(path,slug,url=None):
    """A demo archive (a path) as the app opens it: the video is named per slug, models by url(asset). Also used for a local copy's unchanged source."""
    project,warnings=read_archive(path,url)
    video=project.get('demoVideo')
    if isinstance(video,dict) and video.get('file'): video['file']=f'{slug}--{video["file"]}'
    project['demoSlug']=slug
    return project,warnings
