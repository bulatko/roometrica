"""RoomPlan development server. Loopback by default; no installation/build step."""
import argparse
import json
import mimetypes
import os
import re
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
from roomplan.model import CATALOG, demo_project, validate_project
from roomplan.reconstruction import reconstruct
from roomplan.storage import load_project, save_project, validate_refs
from roomplan.export import export_svg
from roomplan.providers import health, reconstruct_object, ProviderUnavailable
from roomplan.video import encode_walkthrough
from roomplan.video_service import job_frames, job_preview, list_jobs, poll_video, submit_video
from roomplan import demo, projects, scenes, showcase
from roomplan.functions import detect

ROOT=Path(__file__).resolve().parent
MAX_REQUEST=360*1024*1024
VIDEO_JOB_PREFIX='/api/reconstruct/video/'

def load_env(path):
    """KEY=VALUE lines from a local .env; variables already set in the environment win."""
    if not path.is_file(): return
    for line in path.read_text(encoding='utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line: continue
        key,value=line.split('=',1);key=key.strip();value=value.strip()
        if len(value)>=2 and value[0]==value[-1] and value[0] in '"\'': value=value[1:-1]
        if key and key not in os.environ: os.environ[key]=value

class Handler(BaseHTTPRequestHandler):
    server_version='Roometrica/1.0'
    def reply(self,status,data,mime='application/json; charset=utf-8',filename=None):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8')
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-cache')
        if filename: self.send_header('Content-Disposition',f'attachment; filename="{filename}"')
        self.end_headers();self.wfile.write(data)
    def send_video(self,file):
        """A file with Range support: Safari refuses a <video> whose server cannot answer 206."""
        if not file.is_file(): return self.reply(404,{'error':'Видео не установлено'})
        size=file.stat().st_size;start,end=0,size-1;status=200
        m=re.fullmatch(r'bytes=(\d*)-(\d*)',self.headers.get('Range','').strip())
        if m and (m[1] or m[2]):
            start,end=(int(m[1]),min(int(m[2]),size-1) if m[2] else size-1) if m[1] else (max(size-int(m[2]),0),size-1)
            if start>end or start>=size:
                self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.end_headers();return
            status=206
        self.send_response(status);self.send_header('Content-Type',mimetypes.guess_type(file.name)[0] or 'application/octet-stream');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1));self.send_header('X-Content-Type-Options','nosniff')
        if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        try:
            with open(file,'rb') as f:
                f.seek(start);left=end-start+1
                while left>0:
                    chunk=f.read(min(left,1024*1024))
                    if not chunk: break
                    self.wfile.write(chunk);left-=len(chunk)
        except (BrokenPipeError,ConnectionResetError): pass  # the player drops ranges it no longer needs
    def send_asset(self,data,mime,etag):
        """A model read from the project's zip: ETag by content, 304 to a matching If-None-Match; revalidated on every use (a save may replace it)."""
        fresh=etag in [t.strip() for t in self.headers.get('If-None-Match','').split(',')]
        self.send_response(304 if fresh else 200);self.send_header('ETag',etag);self.send_header('Cache-Control','no-cache');self.send_header('X-Content-Type-Options','nosniff')
        if fresh: self.end_headers();return
        self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        if path=='/api/demo': return self.reply(200,demo_project())
        if path=='/api/catalog': return self.reply(200,CATALOG)
        if path=='/api/health': return self.reply(200,health())
        if path=='/api/jobs': return self.reply(200,list_jobs())
        if path.startswith('/api/jobs/'):
            jid,_,what=path.removeprefix('/api/jobs/').partition('/')
            try:
                if what=='preview': return self.reply(200,job_preview(jid))
                if what=='frames.jpg': return self.reply(200,job_frames(jid),'image/jpeg')
                return self.reply(404,{'error':'Неизвестный API маршрут'})
            except ProviderUnavailable as e: return self.reply(503,{'error':str(e)})
            except (ValueError,KeyError,TypeError,OverflowError) as e: return self.reply(400,{'error':str(e)})
        if path.startswith(VIDEO_JOB_PREFIX):
            try:
                result=poll_video(path.removeprefix(VIDEO_JOB_PREFIX))
                if 'project' in result:
                    result['project'],v=validate_project(result['project']);result['warnings']+=v
                return self.reply(200,result)
            except ProviderUnavailable as e: return self.reply(503,{'error':str(e)})
            except (ValueError,KeyError,TypeError,OverflowError) as e: return self.reply(400,{'error':str(e)})
            except Exception as e:
                self.log_error('%s',e);return self.reply(500,{'error':'Ошибка обработки. Подробности в локальном журнале сервера.'})
        if path.startswith('/api/scenes/'):
            parts=path.removeprefix('/api/scenes/').split('/')
            try:
                scenes.scene_dir(parts[0])  # 400 on a malformed id before anything else
                if len(parts)==1 and (info:=scenes.summary(parts[0])): return self.reply(200,info)
                if len(parts)==2 and parts[1]=='bundle' and scenes.summary(parts[0]):
                    return self.reply(200,scenes.bundle_path(parts[0]).read_bytes(),'application/gzip',f'scene_{parts[0]}.tar.gz')
                return self.reply(404,{'error':'Сцена не найдена'})
            except ValueError as e: return self.reply(400,{'error':str(e)})
        if path=='/api/projects': return self.reply(200,projects.listing())
        if path.startswith('/api/projects/'):
            pid,_,what=path.removeprefix('/api/projects/').partition('/')
            try:
                if what=='': return self.reply(200,projects.open_project(pid))
                if what=='source': return self.reply(200,projects.source(pid))
                if what.startswith(('asset/','source/asset/')):  # a model by address (the project JSON lists it with url, without data)
                    return self.send_asset(*projects.asset(pid,what.partition('asset/')[2],source=what.startswith('source/')))
                if what=='thumb': return self.reply(200,*projects.thumbnail(pid))
                return self.reply(404,{'error':'Неизвестный API маршрут'})
            except projects.NotFound as e: return self.reply(404,{'error':str(e)})
            except ValueError as e: return self.reply(400,{'error':str(e)})
        if path=='/api/demo-projects': return self.reply(200,demo.listing())
        if path=='/api/showcase': return self.reply(200,showcase.listing())
        if path.startswith('/api/showcase/') and path.endswith('/cover'):  # /api/showcase/<slug>/cover: the card's picture (tools/make_covers.py)
            try: return self.reply(200,*showcase.cover(path.removeprefix('/api/showcase/').removesuffix('/cover')))
            except (ValueError,FileNotFoundError): return self.reply(404,{'error':'Обложка не найдена'})
        if path=='/api/demo-project':
            slug=(parse_qs(urlsplit(self.path).query).get('slug') or [None])[0]
            try: result=demo.installed(slug)
            except ValueError as e: return self.reply(400,{'error':str(e)})
            return self.reply(404,{'error':'Демо-проект не найден'}) if slug and result['project'] is None else self.reply(200,result)
        if path.startswith('/api/demo-video/'):
            try: return self.send_video(demo.video_path(path.removeprefix('/api/demo-video/')))
            except ValueError as e: return self.reply(400,{'error':str(e)})
        if path.startswith('/api/'): return self.reply(404,{'error':'Неизвестный API маршрут'})
        if path=='/': candidate=ROOT/'web'/'index.html'
        elif path in ['/progress','/progress/']: candidate=ROOT/'web'/'progress.html'
        elif path=='/progress.json': candidate=ROOT/'progress.json'
        elif path.startswith(('/examples/','/docs/','/artifacts/reviews/','/artifacts/reference/','/artifacts/fixtures/')): candidate=ROOT/path.lstrip('/')
        else: candidate=ROOT/'web'/path.removeprefix('/web/').lstrip('/')
        candidate=candidate.resolve()
        allowed=[ROOT/'web',ROOT/'examples',ROOT/'docs',ROOT/'artifacts'/'reviews',ROOT/'artifacts'/'reference',ROOT/'artifacts'/'fixtures']
        if candidate!=ROOT/'progress.json' and not any(candidate.is_relative_to(p) for p in allowed): return self.reply(403,{'error':'Доступ запрещён'})
        if not candidate.is_file(): return self.reply(404,{'error':'Файл не найден'})
        if candidate.suffix.lower() in ['.tar','.gz','.tgz']: return self.reply(403,{'error':'Архив не опубликован'})
        mime=mimetypes.guess_type(candidate.name)[0] or 'application/octet-stream'
        if candidate.suffix=='.js': mime='text/javascript'
        self.reply(200,candidate.read_bytes(),mime)
    def do_POST(self):
        # No cross-origin mutation: native localhost app; reject foreign browser origins.
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc!=self.headers.get('Host'): return self.reply(403,{'error':'Cross-origin requests are disabled'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_REQUEST: return self.reply(413,{'error':'Пустой запрос или превышен лимит 360 МБ'})
            payload=json.loads(self.rfile.read(length))
            if not isinstance(payload,dict): raise ValueError('Ожидается JSON-объект')
            path=urlsplit(self.path).path
            if path=='/api/reconstruct':
                p,w=reconstruct(payload);p,v=validate_project(p);return self.reply(200,{'project':p,'warnings':w+v})
            if path=='/api/reconstruct/object': return self.reply(200,reconstruct_object(payload))
            if path=='/api/reconstruct/video': return self.reply(200,submit_video(payload))
            if path.startswith('/api/scenes/') and path.endswith('/detect'): return self.reply(200,detect(path.removeprefix('/api/scenes/').removesuffix('/detect')))
            if path=='/api/projects/create': return self.reply(200,projects.create(payload.get('project') or demo_project()))
            if path.startswith('/api/projects/'):
                pid,_,what=path.removeprefix('/api/projects/').partition('/')
                if what=='save': return self.reply(200,projects.save(pid,payload.get('project'),payload.get('thumbnail')))
                if what=='delete': return self.reply(200,projects.delete(pid))
                return self.reply(404,{'error':'Неизвестный API маршрут'})
            if path=='/api/validate':
                p,w=validate_refs(payload.get('project'),resolve=projects.resolve_url);return self.reply(200,{'project':projects.own_urls(p),'warnings':w})  # models by url stay by url
            if path=='/api/export/project':  # models sent by url (no data) become real files of the ZIP, taken from the project their url names
                return self.reply(200,save_project(payload.get('project'),resolve=projects.resolve_url),'application/zip','roometrica-project.zip')
            if path=='/api/import/project':
                return self.reply(200,projects.import_zip(payload.get('data','')))  # a big archive is stored: {stored, id, project by url}
            if path=='/api/export/plan': return self.reply(200,export_svg(payload.get('project'),lambda p:validate_refs(p,resolve=projects.resolve_url)),'image/svg+xml; charset=utf-8','roometrica-furnished-plan.svg')
            if path=='/api/export/video': return self.reply(200,encode_walkthrough(payload),'video/webm','roometrica-walkthrough.webm')
            return self.reply(404,{'error':'Неизвестный API маршрут'})
        except ProviderUnavailable as e: return self.reply(503,{'error':str(e)})
        except projects.NotFound as e: return self.reply(404,{'error':str(e)})
        except (ValueError,KeyError,TypeError,OverflowError) as e: return self.reply(400,{'error':str(e)})
        except Exception as e:
            self.log_error('%s',e);return self.reply(500,{'error':'Ошибка обработки. Подробности в локальном журнале сервера.'})

def main():
    load_env(ROOT/'.env')
    parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8765);args=parser.parse_args()
    server=ThreadingHTTPServer((args.host,args.port),Handler)
    print(f'Roometrica: http://{args.host}:{args.port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
