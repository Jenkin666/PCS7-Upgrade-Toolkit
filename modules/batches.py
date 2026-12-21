"""Single desktop owner, asynchronous controls and durable per-item checkpoints."""
import json
import os
import re
import secrets
import threading
import time
import traceback
from pathlib import Path
from .operations import replace, Review, require
from .settings import VERSION
from .reference import is_template,include_metadata,canonical_chart

class Stop(Exception): pass
class Pause(Exception): pass

def stamp():
    return time.strftime('%Y-%m-%d %H:%M:%S')

def put(path,value):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf8') as f:
        json.dump(value,f,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)

def get(path):
    return json.loads(path.read_text(encoding='utf8'))

def normalize(request,opts):
    def field(s):
        if not isinstance(s,str) or not s.strip() or len(s)>512 or any(ord(c)<32 for c in s):
            raise ValueError('请完整填写工程、CPU、回路和对象名称。')
        return s.strip()
    tool=request['tool']
    project=field(request.get('project'))
    cpu=field(request.get('cpu'))
    mode=request.get('mode')
    if mode not in (('first','single','auto','stage') if tool=='block' else ('detect','repair')):
        raise ValueError('请选择执行模式。')
    rows=request.get('items')
    if not isinstance(rows,list) or not 1<=len(rows)<=10000 or mode=='single' and len(rows)!=1:
        raise ValueError('请选择有效范围。单块执行须恰好选择一个对象。')
    items=[]
    seen=set()
    for row in rows:
        chart=field(row.get('chart'))
        if not chart.split('\\')[-1]:
            raise ValueError('请填写完整回路名。')
        item=dict(chart=chart)
        if row.get('cpu') and row['cpu'].strip()!=cpu:
            raise ValueError('同一批不能跨 CPU。')
        if tool=='block':
            io=field(row.get('io')).upper().removeprefix('CH_')
            if io not in ('DI','DO') or opts['io'] not in (io,'AUTO'):
                raise ValueError('清单中有非 DI / DO 或与已保存类型不匹配的项。')
            if is_template(chart,opts['template']):
                raise ValueError('模板回路不能作为替换对象。')
            item.update(block=field(row.get('block')),io=io)
            if len(item['block'])>16 or any(ch in item['block'] for ch in '/\\."%'):
                raise ValueError('Block 名称超过 16 字符或含有不支持的字符。')
            if request.get('source')=='list':
                include_metadata(row,item)
            elif 'comment' in row:
                include_metadata({'comment':row['comment']},item)
            key=(canonical_chart(chart).casefold(),item['block'].casefold())
        else:
            part=field(row.get('part')).upper()
            if not re.fullmatch('[A-Z]|ALL|CURRENT',part):
                raise ValueError('分区可选当前、全部或 A–Z。')
            item.update(part=part)
            key=chart.casefold()
        if key in seen:
            raise ValueError('清单中存在重复对象，请重新选择。')
        seen.add(key)
        items.append(item)
    if tool=='block' and not opts['targetCheck']:
        raise ValueError('实际运行必须启用「核对新块」。')
    sequential=tool=='block' and request.get('source')=='list' and request.get('sequential') is True
    pass_rows=[]
    if sequential:
        others=request.get('passRows',[])
        if not isinstance(others,list) or len(others)+len(items)>10000:
            raise ValueError('请重新导入不超过 10,000 条的清单。')
        for r in others:
            io=field(r.get('io')).upper()
            if io not in ('DI','DO') or r.get('cpu') and r['cpu'].strip()!=cpu:
                raise ValueError('顺序定位的参考行类型或 CPU 不符。')
            extra=dict(chart=field(r.get('chart')),block=field(r.get('block')),io=io)
            include_metadata(r,extra)
            pass_rows.append(extra)
    return dict(sequential=sequential,passRows=pass_rows,version=VERSION,created=stamp(),project=project,cpu=cpu,tool=tool,mode=mode,
                items=items,opts=opts,source=request.get('source','current') if request.get('source')=='list' else 'current')

def item_label(item):
    return item['chart']+' · '+(item['block']+' / '+item['io'] if 'block' in item else item.get('part',item.get('io','')))

class Batch:
    def __init__(self,folder,spec):
        self.folder,self.spec=folder,spec
        self.seeking=spec.get('sequential',False)
        self.index=0
        self.data={}
        self.rows=[{} for _ in spec['items']]
        for file in folder.glob('item-*.json'):
            self.rows[int(file.stem[5:])]=get(file)
        self.state='ready'
        self.handover='startDelay'
        self.foreground=self.targetWindow=''
        self.message=''
        self.incident=None
        self.incident_error=''
        self.events=[]
        self.walk_rows=[]
        self.overlay=None
        self.started=time.monotonic()
        self.paused_at=None
        self.hold=threading.Event()
        self.cancel=threading.Event()
        self.heartbeat=time.monotonic()
        self.lock=threading.RLock()
        self.completed=sum(1 for r in self.rows if r.get('done'))

    def bind(self,index):
        self.index=index
        self.data=self.rows[index]

    def status(self):
        with self.lock:
            return dict(id=self.folder.name,tool=self.spec['tool'],state=self.state,mode=self.spec['mode'],
                        targetWindow=self.targetWindow,foreground=self.foreground,probe=self.spec.get('probe'),
                        project=self.spec['project'],cpu=self.spec['cpu'],index=self.index,
                        total=(min(5,len(self.rows)) if self.spec.get('probe')=='walk' else 1 if self.spec.get('probe') else len(self.rows)),
                        done=self.completed,item='等待核对 Block Types 高亮行' if self.seeking else item_label(self.spec['items'][self.index]),
                        walk=list(self.walk_rows),
                        incident=self.incident,incidentError=self.incident_error,
                        message=self.message,events=self.events[-6:],elapsed=int((self.paused_at or time.monotonic())-self.started))

    def log(self,message,**extra):
        with self.lock:
            self.message=message
            event=dict(time=stamp(),index=self.index,message=message,**extra)
            with (self.folder/'events.jsonl').open('a',encoding='utf8') as f:
                f.write(json.dumps(event,ensure_ascii=False)+'\n')
            if self.spec.get('probe')=='walk' and extra.get('action')=='顺序定位':
                self.walk_rows.append(dict(extra))
            self.events.append(event)
            self.events=self.events[-12:]
        if self.overlay:
            self.overlay.show(self.status())

    def save(self,message,**changes):
        self.data.update(last=message,pending='',attempt=0,**changes)
        put(self.folder/f'item-{self.index}.json',self.data)
        self.log(message)

    def before(self,action,attempt=0,key=''):
        self.check()
        self.data.update(pending=action,uncertain=key,attempt=attempt,last=action)
        put(self.folder/f'item-{self.index}.json',self.data)
        self.log(action,attempt=attempt,phase='before')
        self.check()

    def once(self,key,action,fn):
        if self.data.get(key):
            return
        if self.data.get('uncertain'):
            raise Review('上次动作未核实，请先检查现场，禁止自动重复 '+self.data.get('pending',''))
        self.before(action,key=key)
        result=fn()
        require(result,'动作结果无法确认 · '+action)
        self.save('已核实 · '+action,uncertain='',**{key:result})

    def step(self,message):
        self.check()
        self.log(message)

    def check(self):
        if self.cancel.is_set():
            raise Stop()
        if self.hold.is_set() or time.monotonic()-self.heartbeat>45:
            raise Pause()

    def control(self,cmd):
        if cmd=='stop':
            self.cancel.set()
        elif cmd=='pause':
            self.hold.set()
        elif cmd=='continue' and self.state=='paused':
            self.resume('resumeDelay')
        else:
            raise ValueError('当前状态不能执行该操作。')

    def resume(self,delay):
        with self.lock:
            if self.state=='paused' and self.hold.is_set():
                self.handover=delay
                self.heartbeat=time.monotonic()
                self.hold.clear()

    def pause(self,message):
        self.hold.set()
        self.paused_at=time.monotonic()
        self.state='paused'
        self.handover=None
        self.log(message)
        while self.hold.is_set():
            if self.cancel.wait(.08):
                raise Stop()
        self.started+=time.monotonic()-self.paused_at
        self.paused_at=None
        self.state='running'
        self.log('恢复前重新核对工程和对象。')

    def record_failure(self,device,error):
        from . import diagnostics
        self.incident=None
        self.incident_error=''
        view={}
        if device is not None:
            try:
                view=device.incident_view()
            except Exception as image_error:
                view={'window':{'captureError':str(image_error)[:250]}}
        try:
            self.incident=diagnostics.save(self,str(error),view)
        except Exception as save_error:
            self.incident_error='诊断包保存失败 · '+str(save_error)[:250]

    def execute(self,device,start):
        self.state='running'
        try:
            if self.spec.get('probe'):
                self.bind(0)
                while True:
                    try:
                        message=device.test_only(self.spec['probe'],self.spec['items'][0])
                        if self.spec['probe']!='walk':self.completed=1
                        self.state='complete'
                        self.log(message)
                        return
                    except Pause:
                        device.release()
                        if self.spec['probe']=='stage':
                            self.state='stopped'
                            self.log('试拖已停止。请查看旧块实际位置，勿重复拖动。')
                            return
                        if self.spec['probe']=='walk':
                            self.state='stopped'
                            self.log('试走暂停结束，请重新选择起点再试。')
                            return
                        self.pause('测试已暂停')
                    except Review as error:
                        device.release()
                        self.record_failure(device,error)
                        self.state='failed'
                        self.log('测试未通过 · '+str(error))
                        return
            if self.spec['mode']=='first' and self.completed and not (self.folder/'accepted').is_file():
                self.pause('首块已完成，请核对后继续剩余任务。')
                (self.folder/'accepted').write_text(stamp())
            ordered=self.spec.get('sequential')
            pending={i for i,r in enumerate(self.rows) if not r.get('done') and (ordered or i>=start)}
            while pending:
                # An interrupted item owns its checkpoint, even if the screen order changes.
                i=next((k for k in pending if self.rows[k]),None) if ordered else min(pending)
                self.seeking=i is None
                if self.seeking:self.data={}
                while True:
                    try:
                        self.check()
                        if i is None:
                            i=device.next_index(pending)
                            require(i in pending,'该行已处理或不在所选范围。')
                        self.seeking=False
                        self.bind(i)
                        item=self.spec['items'][i]
                        if self.spec['tool']=='block':
                            replace(device,item,self,self.spec['opts'])
                        else:
                            device.layout(item)
                        break
                    except (Pause,Review) as error:
                        device.release()
                        if isinstance(error,Review):
                            self.record_failure(device,error)
                        else:
                            device.evidence('review')
                        if ordered and i is None:
                            # Retain the verified pair across a pause while advancing.
                            tip=(' 请保持原排序，核对当前行或预读的下一行后继续。'
                                 if getattr(device,'cursor',None) else ' 请核对起始行后继续。')
                            self.pause((str(error) or '已暂停。')+tip)
                        else:
                            self.pause(str(error) or '已暂停，检查当前窗口后继续。')
                self.save('对象复核完成',done=True)
                pending.remove(i)
                self.completed+=1
                if self.spec['mode']=='first' and self.completed==1 and len(self.rows)>1:
                    device.release()
                    self.pause('首块已复核并关闭回路。按「首块确认后批量」设置暂停，点继续处理下一块。'
                               if self.data.get('closing') else '首块替换完成，核对后继续剩余任务。停止不会撤销首块。')
                    (self.folder/'accepted').write_text(stamp())
            self.state='complete' if self.completed==len(self.rows) else 'partial'
            self.log('全部所选对象已处理。' if self.state=='complete' else '本次范围已结束，仍有未完成项。')
        except Stop:
            self.state='stopped'
            self.log('已停止。已执行的修改不会撤销，继续前请复核中断项。')
        finally:
            self.paused_at=self.paused_at or time.monotonic()
            device.release()

def summary(folder,detail=False):
    spec=get(folder/'batch.json')
    batch=Batch(folder,spec)
    first=next((i for i,r in enumerate(batch.rows) if not r.get('done')),None)
    if spec.get('sequential'):
        first=next((i for i,r in enumerate(batch.rows) if r and not r.get('done')),first)
    info=dict(sequential=spec.get('sequential',False),id=folder.name,created=spec['created'],project=spec['project'],cpu=spec['cpu'],mode=spec['mode'],
              tool=spec['tool'],total=len(batch.rows),done=batch.completed,start=first)
    if detail:
        info['items']=[dict(item=i,status='已完成' if r.get('done') else '待复核' if r else '未开始',
                            last=r.get('last',''),pending=r.get('pending',''),remote=r.get('remoteUnchecked',False),
                            partitions=r.get('partitions',{})) for i,r in zip(spec['items'],batch.rows)]
        info['events']=(folder/'events.jsonl').read_text('utf8') if (folder/'events.jsonl').exists() else ''
    return info

class Manager:
    def __init__(self,store):
        self.store=store
        self.root=store.path.parent/'runs'
        self.thread=None
        self.batch=None
        self.lock=threading.Lock()
        self.ticket=None

    @property
    def active(self):
        return self.thread and self.thread.is_alive()

    def path(self,name):
        if not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{8}',str(name)) or not (self.root/name/'batch.json').is_file():
            raise ValueError('找不到本机批次。')
        return self.root/name

    def dispatch(self,r):
        cmd=r.get('action')
        if cmd=='status':
            batch=self.batch
            if batch:
                batch.heartbeat=time.monotonic()
            return dict(active=bool(self.active),job=batch.status() if batch else None)
        if cmd in ('pause','continue','stop'):
            if not self.active or self.batch.folder.name!=r.get('id'):
                raise ValueError('该批次已结束。')
            self.batch.control(cmd)
            return {'ok':True}
        if cmd=='history':
            return dict(jobs=[summary(f.parent) for f in sorted(self.root.glob('*/batch.json'),reverse=True)[:100]])
        if cmd=='report':
            return summary(self.path(r.get('id')),True)
        from .desktop import preflight,probe_window
        with self.lock:
            if self.active:
                raise ValueError('已有桌面任务在运行。')
            config,revision=self.store.load()
            if cmd in ('inspect','test'):
                if not config['enabled']['block']:
                    raise ValueError('请先启用 01。')
                opts=config['tools']['block']
                if cmd=='inspect':
                    from .search import inspect
                    return inspect(opts['template'].strip(),opts['rowMethod'])
                self.ticket=None
                probe=r.get('probe')
                if probe not in ('listFocus','cfcFocus','find','row','open','template','walk'):
                    raise ValueError('未知测试操作。')
                if probe in ('find','row','open','walk'):
                    ordered=probe!='find'
                    spec=normalize(dict(r,tool='block',mode='auto' if ordered else 'single',
                                        sequential=ordered,source='list'),opts)
                else:
                    io=r.get('io','DI')
                    if io not in ('DI','DO'):
                        raise ValueError('请选择 DI 或 DO。')
                    spec=dict(tool='block',project='',cpu='',source='current',opts=opts,items=[
                        dict(chart=opts['template'] if probe=='template' else '窗口测试',io=io)])
                spec.update(probe=probe,mode='test')
                live=probe_window(probe,spec)
                folder=self.root.parent/'diagnostics'/(time.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4))
                folder.mkdir(parents=True)
                return self.launch(Batch(folder,spec),live,0)
            if cmd=='prepare':
                self.ticket=None
                folder=self.path(r['id']) if r.get('id') else None
                tool=get(folder/'batch.json')['tool'] if folder else r.get('tool')
                if tool not in ('block','layout') or not config['enabled'][tool]:
                    raise ValueError('请先在全局设置启用该工具。')
                if r.get('demo') or r.get('example'):
                    raise ValueError('示例任务不能操作桌面。')
                spec=get(folder/'batch.json') if folder else normalize(dict(r,sequential=True),config['tools'][tool])
                if spec['version']!=VERSION:
                    raise ValueError('请用原版本恢复该批次。')
                start=r.get('start',0) if folder else 0
                if type(start)!=int or not 0<=start<len(spec['items']):
                    raise ValueError('起点无效。')
                if spec.get('sequential'):
                    start=0
                todo=[i for i in range(start,len(spec['items'])) if not folder or
                      not ((folder/f'item-{i}.json').exists() and get(folder/f'item-{i}.json').get('done'))]
                if not todo:
                    raise ValueError('所选起点后没有未完成项。')
                if folder and spec.get('sequential'):
                    todo.sort(key=lambda i:not (folder/f'item-{i}.json').is_file())
                    if sum((folder/f'item-{i}.json').is_file() for i in todo)>1:
                        raise ValueError('多个未完成断点，请先人工复核。')
                reopening=bool(folder and (folder/f'item-{todo[0]}.json').is_file())
                live=preflight(spec,todo,reopening)
                if spec['mode']=='stage':
                    spec['probe']='stage'
                token=secrets.token_hex(16)
                if not folder and tool=='block' and spec['opts']['rememberProject']:
                    self.store.path.parent.mkdir(exist_ok=True,parents=True)
                    put(self.store.path.parent/'last-project.json',dict(project=spec['project'],cpu=spec['cpu']))
                self.ticket=(token,time.monotonic(),revision,folder,spec,todo[0],live)
                return dict(ticket=token,project=spec['project'],cpu=spec['cpu'],count=1 if spec['mode']=='stage' else len(todo),mode=spec['mode'],
                            first=('Block Types 当前高亮行起，按现场顺序向下，不回绕' if spec.get('sequential') and not reopening
                                   else item_label(spec['items'][todo[0]])),window=live['title'],resume=bool(folder))
            if cmd!='start' or not self.ticket or self.ticket[0]!=r.get('ticket') or r.get('confirmed') is not True:
                raise ValueError('请重新预检并确认离线工程副本。')
            _,issued,rev,folder,spec,start,live=self.ticket
            self.ticket=None
            if time.monotonic()-issued>120 or revision!=rev or not config['enabled'][spec['tool']]:
                raise ValueError('预检已过期或参数有变化，请重新检查。')
            if folder is None:
                base=self.root.parent/'diagnostics' if spec.get('probe')=='stage' else self.root
                folder=base/(time.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4))
                folder.mkdir(parents=True)
                put(folder/'batch.json',spec)
            return self.launch(Batch(folder,spec),live,start)

    def launch(self,batch,live,start):
        self.batch=batch
        batch.bind(start)
        self.thread=threading.Thread(target=self.worker,args=(batch,live,start),daemon=False)
        self.thread.start()
        return batch.status()

    @staticmethod
    def worker(job,live,start):
        from .desktop import Desktop
        device=None
        try:
            with Desktop(job,live) as device:
                job.execute(device,start)
        except Exception as ex:
            job.state='failed'
            job.overlay=None
            job.record_failure(device,ex)
            job.log('任务已中断 · '+str(ex)[:300])
            (job.folder/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
