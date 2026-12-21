"""Portable, single-incident evidence. Only explicitly exported by the operator."""
from datetime import datetime
from pathlib import Path
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, BadZipFile
import json
import re
import secrets
from .settings import VERSION

ID = r'\d{8}-\d{6}-[a-f0-9]{8}'
INCIDENT = re.compile(rf'(runs|diagnostics)/({ID})/incident-({ID})\.zip')
LIMIT = 64*1024*1024

def _json(data):
    return json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')

def _png(z,name,image):
    with BytesIO() as out:
        image.save(out,format='PNG',compress_level=3)
        z.writestr(name,out.getvalue())

def _images(z,image,trace):
    from PIL import ImageDraw
    _png(z,'window.png',image)
    annotated=image.copy()
    draw=ImageDraw.Draw(annotated)
    w,h=image.size
    xs=trace.get('columns',[])
    header=trace.get('header')
    row=trace.get('row')
    if header:
        y,depth=header
        _png(z,'header.png',image.crop((0,y,w,y+depth)))
        draw.rectangle((0,y,w-1,y+depth-1),outline='#ff7816',width=2)
    else:
        _png(z,'window-top.png',image.crop((0,0,w,min(240,h))))
    if row:
        x,y,width,depth=row
        _png(z,'highlight.png',image.crop((0,y,w,y+depth)))
        draw.rectangle((x,y,x+width-1,y+depth-1),outline='#00de9b',width=2)
        for a in xs:
            draw.line((a,header[0] if header else 0,a,y+depth-1),fill='#e7359c',width=1)
        if 'textLeft' in trace:
            edge=trace['textLeft']
            draw.line((edge,header[0],edge,y+depth-1),fill='#00b4ff',width=2)
    for x,y,width,depth in trace.get('rowCandidates',[]) if not row else []:
        draw.rectangle((x,y,x+width-1,y+depth-1),outline='#ff8740',width=2)
    _png(z,'annotated.png',annotated)

def save(job,reason,observation):
    """Commit atomically, never include a whole batch, desktop, or path supplied by a browser."""
    now=datetime.now()
    token=now.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4)
    file=job.folder/('incident-'+token+'.zip')
    tmp=file.with_suffix('.tmp')
    summary=dict(created=now.isoformat(timespec='seconds'),version=VERSION,batch=job.folder.name,
                 tool=job.spec['tool'],mode=job.spec['mode'],probe=job.spec.get('probe'),
                 step=job.message,index=job.index+1,reason=reason,hasImage=observation.get('image') is not None)
    task=dict(project=job.spec.get('project'),cpu=job.spec.get('cpu'),item=None if getattr(job,'seeking',False) else job.spec['items'][job.index],
              state=job.data,options={k:v for k,v in job.spec['opts'].items() if k!='learned'})
    try:
        with ZipFile(tmp,'x',ZIP_DEFLATED,compresslevel=4) as z:
            z.writestr('summary.json',_json(summary))
            z.writestr('window.json',_json(observation.get('window',{})))
            z.writestr('checks.json',_json(observation.get('trace',{})))
            z.writestr('task.json',_json(task))
            z.writestr('events.json',_json(job.events[-12:]))
            if summary['hasImage']:
                _images(z,observation['image'],observation.get('trace',{}))
        tmp.rename(file)
    finally:
        tmp.unlink(missing_ok=True)
    return '/'.join(file.parts[-3:])

def _path(root,identifier):
    if not isinstance(identifier,str) or not INCIDENT.fullmatch(identifier):
        raise ValueError('无效的诊断包编号。')
    path=root/identifier
    if (not path.is_file() or path.resolve()!=root.resolve()/identifier or path.stat().st_size>LIMIT):
        raise ValueError('诊断包已移走、链接异常或超过 64 MB。')
    return path

def history(root):
    files=[]
    for group in ('diagnostics','runs'):
        for p in (root/group).glob('*/incident-*.zip'):
            name=p.relative_to(root).as_posix()
            match=INCIDENT.fullmatch(name)
            if match:
                files.append((match[3],name))
    items=[]
    for _,name in sorted(files,reverse=True)[:50]:
        try:
            path=_path(root,name)
            with ZipFile(path) as z:
                if z.getinfo('summary.json').file_size>65536:
                    raise ValueError('摘要过大。')
                data=json.loads(z.read('summary.json'))
            items.append(dict(id=name,size=path.stat().st_size,summary=data))
        except (ValueError,KeyError,OSError,BadZipFile) as error:
            items.append(dict(id=name,error='无法读取诊断摘要 · '+str(error)[:150]))
    return items

def read(root,identifier):
    return _path(root,identifier).read_bytes()
