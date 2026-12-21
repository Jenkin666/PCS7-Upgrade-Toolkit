"""CFC offline inspection. No mouse, keyboard, process or engineering writes."""
import json
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, UnidentifiedImageError
from . import pins, grid, settings, target

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
PROFILES = settings.PROFILE
CONFIG = json.loads((ASSETS/'grid.json').read_text(encoding='utf-8'))


def read_photo(data):
    try:
        with Image.open(BytesIO(data), formats=['PNG','JPEG','BMP']) as im:
            if im.width * im.height > 10_000_000 or min(im.size) < 64:
                raise ValueError('请提供 1000 万像素以内的清晰 CFC 截图。')
            return np.array(im.convert('RGB'))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError('无法识别截图，请使用 PNG、BMP 或 JPEG 格式。') from e


@lru_cache(2)
def templates(io):
    result = {'in':{}, 'out':{}}
    for path in sorted((ASSETS/'pins'/('CH_'+io)).glob('*_*.png')):
        side, name = path.stem.split('_',1)
        if side.startswith('large-'):
            side=side[6:]
            name+='@large'
        gray = cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f'模板无法读取 {path.name}')
        result[side][name] = gray
    if not all(result.values()):
        raise ValueError('管脚模板缺失，请检查 assets/pins。')
    return result


def blue_regions(rgb, opts):
    hsv = cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, (opts['hueLow'],opts['saturation'],opts['valueLow']),
                       (opts['hueHigh'],255,opts['valueHigh']))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9,9),np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3,3),np.uint8))
    contours,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c)>opts['minArea']]
    return [b for b in boxes if b[2]>=45 and b[3]>=36]


def classify(io, found, opts):
    targets = opts['targets'][io]
    issues, rows = [], []
    names = [p.name for p in found]
    sim_on = next((p for p in found if p.name=='SIM_ON'), None)
    for p in found:
        if p.name=='MODE' and p.side=='in':
            continue
        wired = bool(p.connected)
        reason = ''
        action = 'idle'
        target = targets.get(p.name,'')
        if p.name.startswith('?') or (p.name in settings.PINS[io] and (p.side=='in') != (p.name in settings.INPUTS[io])):
            reason = '无法确认管脚名称'
        elif names.count(p.name)>1:
            reason = '管脚名称重复'
        elif wired:
            if target:
                action = 'move'
            else:
                reason = '接线目标未确认'
        elif p.name=='SIM_ON' or (p.name=='SIM_I' and sim_on and not sim_on.connected and sim_on.value=='1'):
            if not opts['sim']:
                if p.value!='0':
                    reason = '已关闭仿真常量迁移，请核对'
            elif p.value not in ('0','1'):
                reason = '常量无法确认'
            elif sim_on and sim_on.value=='1':
                if target:
                    action = 'constant'
                else:
                    reason = '仿真常量缺少目标'
        if reason:
            action = 'review'
            issues.append(p.name+' · '+reason)
        rows.append(dict(name=p.name,side=p.side,connected=wired,score=round(float(p.score),4),
                         value=p.value,action=action,target=target,reason=reason,cell=list(p.cell),
                         sourcePoint=list(p.grab),length=p.wire_len,bend=bool(p.bend),margin=round(float(p.margin),4)))
    return rows,issues


def zones_for(rgb, opts):
    size=f'{rgb.shape[1]}x{rgb.shape[0]}'
    return size,opts['regions'].get(size,{})


def calibrate(rgb,opts):
    size,zones=zones_for(rgb,opts)
    new=target.inspect(rgb,opts,zones.get('target'),training=True)
    candidates=[list(b) for b in blue_regions(rgb,opts)
                if not target.inside(b,target.bounds(new.get('rect')) or [-1]*4)]
    sources=[b for b in candidates if target.inside(b,zones.get('source'))]
    from . import placement
    result=dict(size=size,sources=sources[:20],count=len(sources),target=new)
    result['placement']=placement.preview(rgb,opts,zones,dict(result,sources=candidates))
    return result


def check_block(rgb,io='AUTO',options=None):
    opts=settings.options('block',options if options is not None else {'io':io})
    io=opts['io']
    size,zones=zones_for(rgb,opts)
    candidates = []
    boxes = [b for b in blue_regions(rgb,opts) if target.inside(b,zones.get('source'))]
    if len(boxes)>10:
        raise ValueError('蓝色区域过多，请裁剪至单个已选中的 CH_DI 或 CH_DO 块。')
    for rect in boxes:
        for kind,profile in PROFILES.items():
            found = pins.detect_pins(rgb,rect,templates(kind),opts)
            seen = {p.side+':'+p.name for p in found}
            if set(profile['required'])<=seen:
                candidates.append((kind,rect,found))
    if not candidates:
        raise ValueError('未确认 CH_DI 或 CH_DO，请使用原始缩放下的蓝色选中块截图，并保留管脚与连线。')
    if len(candidates)!=1:
        raise ValueError('存在多个候选块，请裁剪至单个目标后再预检。')
    kind,rect,found = candidates[0]
    if io not in ('AUTO',kind):
        raise ValueError(f'识别为 CH_{kind}，与指定类型不符。')
    rows,issues = classify(kind,found,opts)
    if opts['regions'] and not zones:
        issues.append('截图尺寸与已保存的标定不同。本次使用全图，请重新核对范围。')
    dest,dest_issues=target.verify(rgb,opts,zones.get('target'),kind,rows)
    x,y,w,h = rect
    if x<30 or rgb.shape[1]-x-w<30:
        issues.append('块两侧留白不足，无法可靠判断连线。')
    img = Image.fromarray(rgb)
    pen = ImageDraw.Draw(img)
    pen.rectangle((x-2,y-2,x+w+1,y+h+1),outline='#009996',width=2)
    for r in rows:
        if r['action']=='idle':
            continue
        a,b,c,d=r['cell']
        color={'review':'#EB8700'}.get(r['action'],'#009789')
        pen.rectangle((a,b,a+c-1,b+d-1),outline=color,width=1)
    crop=img.crop((max(x-175,0), max(0,y-22), min(img.width,x+w+125),min(img.height,y+h+27)))
    return dict(kind=kind,rect=rect,rows=rows,issues=issues,screen=size,zones=zones,
                target=dest,targetIssues=dest_issues,verified=sum('targetPoint' in r for r in rows),
                connected=sum(r['connected'] for r in rows),
                moved=sum(r['action']=='move' for r in rows)),crop


def target_crop(rgb,report):
    dest=report['target']
    x,y,w,h=dest['rect']
    img=Image.fromarray(rgb)
    pen=ImageDraw.Draw(img)
    color='#009789' if dest['state']=='matched' else '#CF7413'
    pen.rectangle((x-2,y-2,x+w+1,y+h+1),outline=color,width=2)
    for row in report['rows']:
        if 'targetPoint' in row:
            a,b=row['targetPoint']
            pen.ellipse((a-3,b-3,a+3,b+3),fill='#008374')
    return img.crop((max(0,x-49),max(0,y-10),min(img.width,x+w+49),min(img.height,y+h+10)))


def layout(rgb, options):
    if rgb.shape[1]<700 or rgb.shape[0]<480:
        raise ValueError('请使用完整六格概览截图。')
    o=settings.options('layout',options)
    config=dict(CONFIG,overview_line_tolerance=o['tolerance'],overview_line_coverage=o['coverage'],
                ignore_outside_tall_ratio=o['ignoreTall'],blue_fraction=o['blueFraction'],
                min_block=[o['minW'],o['minH']],max_block=[o['maxW'],o['maxH']])
    cells = grid.locate_grid(rgb,config)
    if not cells:
        raise ValueError('未确认六格概览，请切换到 Overview 并检查缩放。')
    blocks = grid.detect(rgb,dict(config,cells=cells))
    img = Image.fromarray(rgb)
    pen = ImageDraw.Draw(img)
    for box in cells.values():
        pen.rectangle(box,outline='#159688',width=2)
    alerts=[]
    for item in blocks:
        reasons = item['reasons']
        if not reasons:
            continue
        if options.get('filter')=='outside' and 'outside_sheet' not in reasons:
            continue
        if options.get('filter')=='blue' and 'blue_candidate' not in reasons:
            continue
        alerts.append(item)
        box=item['box']
        pen.rectangle(box,outline='#E44B29',width=3)
        pen.text((box[0],box[1]-17),'#'+str(len(alerts)),fill='#D44026')
    return dict(total=len(blocks),alerts=alerts,cells=cells),img


def inspect_desktop():
    from .windows import discover
    return discover()
