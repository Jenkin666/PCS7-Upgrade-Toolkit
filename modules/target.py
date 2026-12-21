"""Read a gray or selected target in the CFC template chart.

Find frame edges and wire stubs before matching text. Templates contain only
12 x 60 grayscale pixels per type or pin label. They never contain the chart.
"""
from base64 import b64decode, b64encode
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image
from .settings import ASSETS


def inside(rect, zone):
    if not zone:
        return True
    x,y,w,h=rect
    l,t,r,b=zone
    return l<=x and t<=y and r>=x+w and b>=y+h


def bounds(rect):
    if rect:
        x,y,w,h=rect
        return [x,y,x+w,y+h]


def frames(rgb, zone=None):
    l,t,r,b=zone or (0,0,rgb.shape[1],rgb.shape[0])
    mask=cv2.bitwise_not(cv2.inRange(rgb[t:b,l:r],(246,246,246),(255,255,255)))
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    stats=cv2.connectedComponentsWithStats(mask)[2][1:].tolist()
    result=[]
    for x,y,w,h,pixels in stats:
        x+=l
        y+=t
        if not (122<=w<=280 and 64<=h<=750 and pixels>w*h*.85 and inside((x,y,w,h),zone)):
            continue
        block=rgb[y:y+h,x:x+w]
        # Only intact templates with a black header separator.
        dark=block.max(2)<75
        if min(dark[:,0].mean(),dark[:,-1].mean(),dark[0].mean(),dark[-1].mean())<.88:
            continue
        selected=(block[1:15,1:60,2]>120).mean()>.65 and (block[1:15,1:60,0]<60).mean()>.65
        divisions=np.flatnonzero(dark[32:56].mean(1)>.92)
        if not len(divisions):
            continue
        offset=32+int(divisions[0])
        if not selected and np.mean(np.all(abs(block[offset+1:-1,1:-1].astype('int16')-234)<12,axis=2))<.66:
            continue
        labels=[]
        for side,edge in [('in',x),('out',x+w-1)]:
            a,b=(edge-7,edge) if side=='in' else (edge+1,edge+8)
            if a<0 or b>rgb.shape[1]:
                continue
            stub=rgb[y+offset+1:y+h-1,a:b]
            rows=np.flatnonzero((stub.min(2)<210).mean(1)>.8)
            for group in np.split(rows,np.flatnonzero(np.diff(rows)>1)+1):
                if 0<len(group)<=3:
                    yy=y+offset+1+int(group[len(group)//2])
                    if yy-6>y+offset and yy+6<=y+h:
                        labels.append((side,edge,yy))
        if len(labels)>=2:
            result.append(((x,y,w,h),labels))
    return result


def observe(gray,frame):
    (x,y,w,h),rows=frame
    # Use the second header line (type), not the changing instance name.
    top=y+(21 if w>=155 else 15)
    head=gray[top:top+12,x+1:x+61]
    labels=[]
    for side,edge,yy in rows:
        left=edge+1 if side=='in' else edge-60
        sample=gray[yy-6:yy+6,left:left+60]
        if sample.shape==(12,60) and sample.std()>5:
            labels.append((side,edge,yy,sample))
    return head,labels


@lru_cache(maxsize=6)
def reference(kind='DI',large=False,selected=False):
    if large:
        file=kind.lower()+('-selected.png' if selected else '-gray.png')
        frame=frames(np.asarray(Image.open(ASSETS/file).convert('RGB')))[0]
    else:
        file='legacy-di.png'
        frame=((15,2,137,130),[(s,x,yy) for s,x in [('in',15),('out',151)] for yy in [53,67,82,96]])
    head,labels=observe(np.asarray(Image.open(ASSETS/file).convert('L')),frame)
    names={'in':['PV_In','SimOn','SimPV_In'],
           'out':['Bad','PV_Out']+(['PV_ChnST'] if kind=='DO' else [])+['SimAct','OosAct','MS_Req']}
    samples={}
    for side in names:
        tiles=[t for s,_,_,t in labels if s==side]
        for name,tile in zip(names[side],tiles):
            samples[side+':'+name]=tile
    return head,samples


def pack(tile):
    return b64encode(tile.tobytes()).decode('ascii')


def unpack(value):
    return np.frombuffer(b64decode(value),np.uint8).reshape(12,60)


def score(a,b):
    # A small alignment margin tolerates a one-pixel shift at the stub.
    if a.std()<4 or b.std()<4:
        return 0.0
    match=cv2.matchTemplate(cv2.copyMakeBorder(a,1,1,1,1,cv2.BORDER_REPLICATE),b,cv2.TM_CCOEFF_NORMED)
    return round(float(match.max()),4)


def identify(tile,templates,threshold,margin):
    choices=sorted(((score(tile,ref),name) for name,ref in templates.items()),reverse=True)
    best,name=choices[0] if choices else (0,'')
    delta=best-choices[1][0] if len(choices)>1 else best
    return (name if best>=threshold and delta>=margin else ''),best


def inspect(rgb,opts,zone=None,training=False):
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    boxes=frames(rgb,zone)
    if len(boxes)>24:
        return {'state':'multiple','message':'候选块过多，请标定新块搜索区。'}
    findings=[]
    for frame in boxes:
        head,labels=observe(gray,frame)
        x,y,w,h=frame[0]
        selected=bool((rgb[y+1:y+15,x+1:x+60,0]<60).mean()>.65)
        templates={k:reference(k,w>=155,selected) for k in (('DI','DO') if w>=155 else ('DI',))}
        kind,confidence=identify(head,{k:v[0] for k,v in templates.items()},opts['targetScore'],opts['margin'])
        known_di=kind=='DI'
        for key,learned in opts['learned'].items():
            quality=score(head,unpack(learned['header']))
            if quality<opts['targetScore'] or (kind and kind!=key):
                continue
            if not kind:
                kind,confidence=key,quality
            base=templates.get(key,(None,{}))[1].copy()
            for pin,value in learned['pins'].items():
                tile=unpack(value)
                base={n:t for n,t in base.items() if score(tile,t)<.99}
                base[pin]=tile
            templates[key]=(head,base)
        if training and selected and not kind:
            # A selected old CH_ block may be in the same calibration image.
            # Only exclude it if it has the two required old pin signatures.
            from . import cfc,pins
            old=(x+1,y+1,w-2,h-2)
            if any(set(profile['required'])<={p.side+':'+p.name for p in
                   pins.detect_pins(rgb,old,cfc.templates(io),opts)} for io,profile in cfc.PROFILES.items()):
                continue
        if not kind and not training:
            continue
        refs=templates.get(kind,reference())[1]
        observed=[]
        for side,x,y,tile in labels:
            choices={key.split(':',1)[1]:v for key,v in refs.items() if key.startswith(side+':')}
            name,quality=identify(tile,choices,opts['targetScore'],opts['margin'])
            if side=='in' and len([p for p in observed if p['side']=='in'])>=3 and name=='' and kind:
                continue
            if not training and not name:
                continue
            row=dict(side=side,point=[x,y],name=name,score=quality)
            if training:
                row['sample']=pack(tile)
            observed.append(row)
        finding=dict(kind=kind,score=confidence,rect=list(frame[0]),pins=observed,state='found',knownDI=known_di,selected=selected)
        if training:
            finding['header']=pack(head)
        findings.append(finding)
    if len(findings)>1:
        return {'state':'multiple','message':'新块不唯一，请在画面标定中只框住一个目标新块。'}
    if not findings:
        return {'state':'absent','message':'未确认目标新块，请核对截图范围、缩放或学习目标模板。'}
    return findings[0]


def verify(rgb,opts,zone,kind,rows):
    if not opts['targetCheck']:
        return {'state':'off','message':'本次仅检查旧块，未核对目标类型和落点。'},[]
    found=inspect(rgb,opts,zone)
    if found['state']!='found':
        return found,[found['message']]
    if found['kind']!=kind:
        found.update(state='mismatch',message=f"旧块为 CH_{kind}，新块识别为 {found['kind']}，两者类型不一致。")
        return found,[found['message']]
    issues=[]
    for row in rows:
        if row['action'] not in ('move','constant'):
            continue
        matches=[r for r in found['pins'] if r['side']==row['side'] and r['name'].lower()==row['target'].lower()]
        if len(matches)!=1:
            row['reason']='目标管脚缺失或不唯一'
            issues.append(row['target']+' · '+row['reason'])
        else:
            row['targetPoint']=matches[0]['point']
            row['targetScore']=matches[0]['score']
    found['state']='incomplete' if issues else 'matched'
    return found,issues
