"""Local-only, single-user service for PCS 7 Upgrade Toolkit."""
import argparse
from base64 import b64encode, b64decode
from binascii import Error as Base64Error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import threading
import time
import traceback
from modules import settings

ROOT = Path(__file__).resolve().parent
WEB = ROOT/'web'
MAX_BODY = 36*1024*1024
FILES = {'/':('index.html','text/html'),'/app.css':('app.css','text/css'),
         '/app.js':('app.js','text/javascript')}
for script in ('preferences','tasks','calibration','guide','execution','maintenance'):
    FILES['/'+script+'.js']=(script+'.js','text/javascript')
FILES['/execution.css']=('execution.css','text/css')
FILES['/extra.css']=('extra.css','text/css')
LOCK = threading.Lock()


def encode(data):
    return b64encode(data).decode('ascii')


def image_data(im):
    out=BytesIO()
    im.save(out,format='PNG')
    return 'data:image/png;base64,'+encode(out.getvalue())


def demo_excel(index):
    from openpyxl import Workbook
    from modules.excel import to_bytes
    wb=Workbook()
    ws=wb.active
    ws.title='Sheet1'
    if index=='tag':
        for j,(value,old) in enumerate([('RUN',"'@'"),('FAULT','LEGACY'),('@HOLD',"'@'"),('OPEN',"'@'"),('RESET','#'),('READY','@')]):
            for k,kind in enumerate(('INP','TAG')):
                row=j*2+1+k
                ws.cell(row,2,'DEMO_'+str(101+j))
                ws.cell(row,6,kind+'1_1')
                ws.cell(row,12,old if k else value)
    else:
        for i,pin in enumerate(['IN0','IN1','IN15','OUT0','IN4','IN7'],1):
            source=index=='old'
            for col,value in [(1,'Area_A' if source or i<5 else 'Area_B'),
                              (2,'DEMO_20'+str(i)),(4,'DUMMY'),(6,pin),
                              (12,1 if source else 0),(14,'signal_'+str(i) if source else 'x'),(15,0 if source else 1)]:
                ws.cell(i,col,value)
    return to_bytes(wb)


def run(data, store=None):
    kind=data.get('module')
    opts=data.get('options',{})
    files=data.get('files',[])
    demo=data.get('demo') is True
    if not isinstance(files,list) or len(files)>20 or not isinstance(opts,dict):
        raise ValueError('每批最多 20 个文件。')
    if kind=='settings' and store:
        if data.get('validate') is True:
            return {'config': settings.validate(data.get('config'))}
        if data.get('save') is True:
            try:
                return store.save(data)
            except OSError as ex:
                raise ValueError('无法保存设置。请确认工具箱所在目录可写。') from ex
        return store.snapshot()
    owner='block' if kind in ('desktop','calibrate','taskfile') else kind
    if owner not in settings.TOOLS:
        raise ValueError('不支持的任务。')
    config=store.load()[0] if store else settings.defaults()
    if not config['enabled'][owner]:
        raise ValueError('此工具已关闭。请先在全局设置中启用。')
    if kind=='desktop':
        from modules.windows import discover
        return discover()
    if not demo and not files:
        raise ValueError('请选择输入文件。')
    items=[]
    for entry in files:
        if not isinstance(entry,dict) or not isinstance(entry.get('content'),str):
            raise ValueError('文件内容缺失。')
        items.append((str(entry.get('name',''))[:255],b64decode(entry['content'],validate=True)))
    if kind=='taskfile':
        from modules import taskfile
        if len(items)!=1:
            raise ValueError('请选择一份任务清单。')
        return taskfile.read(*items[0])
    opts=settings.options(owner,dict(config['tools'][owner],**opts))
    if kind=='calibrate':
        from modules import cfc
        if demo:
            sample='example-'+('do' if data.get('sample')=='do' else 'di')+('-blue' if data.get('selected') else '')+'.png'
            items=[(sample,(cfc.ASSETS/sample).read_bytes())]
        if len(items)!=1:
            raise ValueError('请选择一张标定截图。')
        rgb=cfc.read_photo(items[0][1])
        result=cfc.calibrate(rgb,opts)
        if data.get('wantImage'):
            result['image']=image_data(cfc.Image.fromarray(rgb))
        try:
            report,_=cfc.check_block(rgb,options=opts)
            result['check']=report
        except ValueError as ex:
            result['error']=str(ex)
        return result
    if kind in ('block','layout'):
        from modules import cfc
        if demo:
            names=['example-layout']
            if kind=='block':
                names=['example-'+io for io in ['di','do'] if opts['io'] in ('AUTO',io.upper())]
            items=[(s+'.png',(cfc.ASSETS/(s+'.png')).read_bytes()) for s in names]
        if kind=='layout' and len(items)!=1:
            raise ValueError('每次请选择一张六格概览截图。')
        results=[]
        for name,raw in items:
            try:
                rgb=cfc.read_photo(raw)
                if kind=='block':
                    report,img=cfc.check_block(rgb,options=opts)
                    if report['target'].get('rect'):
                        report['targetImage']=image_data(cfc.target_crop(rgb,report))
                else:
                    report,img=cfc.layout(rgb,opts)
                results.append(dict(report,name=name,image=image_data(img)))
            except ValueError as e:
                results.append(dict(name=name,error=str(e)))
        return dict(items=results,demo=demo)
    if kind not in ('tag','sync'):
        raise ValueError('不支持的任务。')
    from modules import excel
    if demo:
        items=[(s+'.xlsx',demo_excel(s)) for s in (['tag'] if kind=='tag' else ['old','new'])]
    if len(items)!=(1 if kind=='tag' else 2) or any(not n.lower().endswith('.xlsx') for n,_ in items):
        raise ValueError('请按顺序选择对应的 .xlsx 工作簿。')
    write=data.get('write') is True
    result,output=(excel.tag(items[0][1],opts,write) if kind=='tag' else
                   excel.sync(items[0][1],items[1][1],opts,write))
    if output:
        result['workbook']=encode(output)
    result['demo']=demo
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        return

    def reply(self,status,body,mime='application/json'):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False,default=str).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host')!=self.server.host or self.path not in FILES:
            return self.reply(404,{'error':'未找到资源。'})
        name,mime=FILES[self.path]
        self.reply(200,(WEB/name).read_bytes(),mime)

    def do_POST(self):
        if (self.headers.get('Host')!=self.server.host or self.headers.get('Origin')!='http://'+self.server.host
            or not secrets.compare_digest(self.headers.get('X-Session',''),self.server.token)
            or self.headers.get_content_type()!='application/json'):
            return self.reply(403,{'error':'会话无效，请从启动程序重新打开。'})
        self.server.last=time.monotonic()
        if self.path=='/api/ping':
            return self.reply(200,{'ok':True})
        if self.path=='/api/exit':
            if self.server.jobs.active:
                return self.reply(409,{'error':'请先停止桌面任务并等待按键释放。'})
            self.reply(200,{'ok':True})
            self.server.done=True
            return
        if self.path!='/api/run':
            return self.reply(404,{'error':'未知操作。'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=MAX_BODY:
                return self.reply(413,{'error':'请将本批文件总大小控制在 25 MB 以内。'})
            self.connection.settimeout(45)
            obj=json.loads(self.rfile.read(size))
            if not isinstance(obj,dict):
                raise ValueError('请求参数无效。')
            if obj.get('module')=='diagnostics':
                from modules import diagnostics
                folder=self.server.store.path.parent
                if obj.get('id') is not None:
                    return self.reply(200,{'archive':encode(diagnostics.read(folder,obj['id']))})
                return self.reply(200,{'incidents':diagnostics.history(folder)})
            if obj.get('module')=='execution':
                return self.reply(200,self.server.jobs.dispatch(obj))
            if obj.get('module')=='capture':
                if self.server.jobs.active or not self.server.store.load()[0]['enabled']['block']:
                    raise ValueError('请先结束桌面任务，并启用 01。')
                from modules.windows import capture,Review
                try:
                    return self.reply(200,{'image':image_data(capture())})
                except Review as ex:
                    raise ValueError(str(ex)) from ex
            if obj.get('module')=='charts':
                if not self.server.store.load()[0]['enabled']['layout']:
                    raise ValueError('布局修复已关闭。')
                from modules.windows import discover
                return self.reply(200,discover(True))
            if self.server.jobs.active and not (obj.get('module')=='settings' and not obj.get('save')):
                return self.reply(409,{'error':'桌面运行期间请先暂停核对或结束批次。'})
            if not LOCK.acquire(blocking=False):
                return self.reply(409,{'error':'另一任务正在执行，请稍后再试。'})
            try:
                if obj.get('module')=='upgrade':
                    from modules import upgrade
                    payload=b64decode(obj.get('archive',''),validate=True)
                    with self.server.jobs.lock:
                        if self.server.jobs.active:
                            raise ValueError('请先结束桌面任务，暂停期间不能更新。')
                        if obj.get('action')=='inspect':
                            result=upgrade.preview(ROOT,payload)
                        elif obj.get('action')=='install' and obj.get('confirm') is True:
                            self.server.jobs.ticket=None
                            result=upgrade.install(ROOT,payload,obj.get('digest'))
                        else:
                            raise ValueError('请先检查补丁版本并确认。')
                else:
                    result=run(obj,self.server.store)
            finally:
                LOCK.release()
                self.server.last=time.monotonic()
            self.reply(200,result)
        except (Base64Error,ValueError,TypeError) as e:
            self.reply(422,{'error':str(e)})
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as e:
            traceback.print_exc()
            self.reply(500,{'error':'任务失败，'+type(e).__name__+' · '+str(e)[:200]})


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--headless',action='store_true')
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--settings-dir',type=Path,default=ROOT/'userdata')
    parser.add_argument('--port',type=int,default=0)
    args=parser.parse_args()
    if args.self_test:
        from modules import desktop,batches,diagnostics,upgrade,row_vision
        for executable in ('Bridge.exe','Overlay.exe'):
            if not (ROOT/'assets'/executable).is_file():
                raise FileNotFoundError(executable)
        for name,_ in FILES.values():
            if not (WEB/name).is_file():
                raise FileNotFoundError(name)
        for mod in ['block','layout','tag','sync']:
            result=run(dict(module=mod,demo=True,write=True))
            if mod=='block' and [(r.get('kind'),r.get('target',{}).get('state')) for r in result['items']] != [('DI','matched'),('DO','matched')]:
                raise RuntimeError('模板自检失败')
            if (mod in ('block','layout') and any('error' in i for i in result['items'])) or (mod in ('tag','sync') and not result.get('workbook')):
                raise RuntimeError(mod)
        return
    with ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as httpd:
        httpd.host='127.0.0.1:'+str(httpd.server_address[1])
        httpd.store=settings.Store(args.settings_dir)
        from modules.batches import Manager
        httpd.jobs=Manager(httpd.store)
        httpd.token=secrets.token_urlsafe(32)
        httpd.timeout=.5
        httpd.done=False
        httpd.last=time.monotonic()
        url='http://'+httpd.host+'/#'+httpd.token
        if args.headless:
            print(url,flush=True)
        else:
            os.startfile(url)
        while not httpd.done and (httpd.jobs.active or LOCK.locked() or time.monotonic()-httpd.last<120):
            httpd.handle_request()
        with LOCK:
            pass


if __name__=='__main__':
    main()
