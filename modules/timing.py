"""Two-line CFC timing label, read only from the verified workspace block."""
from functools import lru_cache
import re

import cv2
import numpy as np

from .operations import Review
from .row_vision import render

CHARS='0123456789OB/'
FIELDS=('ob','position')


def runtime_patch(rgb,box):
    """Find one complete cyan label just below the name on the right."""
    x,y,w,h=box
    if w<45 or h<36 or min(x,y)<0 or x+w>rgb.shape[1] or y+h>rgb.shape[0]:
        return None
    l=x+int(w*.42)
    tile=rgb[y:y+min(h,round(.36*w)),l:x+w]
    mask=cv2.inRange(tile,(115,160,160),(188,235,235))
    mask[tile[:,:,1].astype(np.int16)-tile[:,:,0]<22]=0
    found=[]
    for u,v,c,d,n in cv2.connectedComponentsWithStats(mask)[2][1:].tolist():
        if (.435*w<=c<=.54*w and .125*w<=d<=.20*w and .10*w<=v<=.18*w
                and abs(l+u+c-(x+w))<=max(3,w*.025) and n>=.69*c*d):
            found.append((l+u,y+v,c,d))
    return found[0] if len(found)==1 else None


@lru_cache(12)
def _font(size):
    # The H guards preserve leading/trailing bearings for fixed-pitch cells.
    face='Courier New'
    height,width=render('H',face,size,False).shape
    step=render('HH',face,size,False).shape[1]-width
    strip=render('H'+CHARS+'H',face,size,False)
    if step<=0 or strip.shape[1]!=width+(len(CHARS)+1)*step or strip.shape[0]<height:
        return None
    tiles=strip[:height,step:step*(1+len(CHARS))].astype(np.float32)
    font=tiles.reshape(height,len(CHARS),step).transpose(1,0,2).reshape(len(CHARS),-1)
    norms=np.linalg.norm(font,axis=1,keepdims=True)
    if np.any(norms==0):
        return None
    return height,step,font/norms


def _line(band,pattern):
    # Faint grey text and black text both occur even inside the selected block.
    background=float(np.median(band))
    ink=np.maximum(0,background-band.astype(np.float32))
    peak=float(ink.max())
    if peak<32:
        return None
    x,y,w,h=cv2.boundingRect((ink>peak*.18).astype(np.uint8))
    if h<6 or not w:
        return None
    matches=set()
    for size in range(max(9,h+2),min(18,h+6)+1):
        ref=_font(size)
        if ref is None:
            continue
        height,step,font=ref
        if h not in (height,height+1):
            continue
        count=round(w/step)
        if not 3<=count<=12 or count*step<w:
            continue
        # Use the digit baseline. A slash can have one extra bottom pixel.
        row=np.pad(ink[y:y+height],((0,0),(0,1)))
        for start in range(max(0,x+w-count*step),x+1):
            end=start+count*step
            if end>row.shape[1]:
                continue
            cells=row[:,start:end].reshape(height,count,step).transpose(1,0,2).reshape(count,-1)
            norms=np.linalg.norm(cells,axis=1,keepdims=True)
            if np.any(norms==0):
                continue
            scores=(cells/norms) @ font.T
            top=np.sort(scores,axis=1)[:,-2:]
            if np.any(top[:,1]<.95) or np.any(top[:,1]-top[:,0]<.045):
                continue
            value=''.join(CHARS[i] for i in scores.argmax(axis=1))
            if re.fullmatch(pattern,value):
                matches.add(value)
    return next(iter(matches)) if len(matches)==1 else None


def read(rgb,box):
    rect=runtime_patch(rgb,box)
    result=dict(ob=None,position=None,region=rect)
    if rect is None:
        result['reason']='未找到唯一完整的青色时序框'
        return result
    x,y,w,h=rect
    if h<16:
        result['reason']='青色时序框过小'
        return result
    band=rgb[y:y+h,x:x+w,1]
    try:
        result['ob']=_line(band[:h//2],r'OB[0-9]{1,5}')
        result['position']=_line(band[h//2:],r'[0-9]{1,5}/[0-9]{1,5}')
    except (Review,cv2.error) as exc:
        result['reason']='时序文字识别失败 · '+str(exc)[:100]
    if not all(result[k] for k in FIELDS):
        result.setdefault('reason','青色框内文字不完整或字形不确定')
    return result


def describe(data):
    return (data.get('ob') or 'OB 未读出')+' · '+(data.get('position') or '组号/位置未读出')


def compare(old,new,previous=None):
    # Missing text is never evidence of a mismatch. A previously confirmed
    # difference needs a positive recheck before resuming the same item.
    pending=set((previous or {}).get('conflicts',[]))
    for k in FIELDS:
        if old.get(k) and new.get(k):
            if old[k]==new[k]:
                pending.discard(k)
            else:
                pending.add(k)
    complete=all(old.get(k) and new.get(k) for k in FIELDS)
    state='mismatch' if pending else ('match' if complete else 'warning')
    return dict(state=state,conflicts=sorted(pending),old=old,new=new)
