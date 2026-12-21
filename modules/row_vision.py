"""Read-only visual verification for a custom-drawn Block Types view.

Compare the complete expected text rendered with installed Windows fonts, never
locate by colour or the Block substring alone. Reject unsupported rendering.
"""
import ctypes as C
from ctypes import wintypes as W
from functools import lru_cache
import cv2
import numpy as np
from .operations import require
from .reference import HEADERS,expected

G=C.WinDLL('gdi32',use_last_error=True)
P=C.c_void_p
for name,args,rest in [
 ('CreateCompatibleDC',[P],P), ('CreateDIBSection',[P,P,W.UINT,P,P,W.DWORD],P),
 ('CreateFontW',[C.c_int]*5+[W.DWORD]*8+[C.c_wchar_p],P),
 ('SelectObject',[P,P],P), ('DeleteObject',[P],W.BOOL), ('DeleteDC',[P],W.BOOL),
 ('SetTextColor',[P,W.DWORD],W.DWORD),('SetBkColor',[P,W.DWORD],W.DWORD),
 ('TextOutW',[P,C.c_int,C.c_int,C.c_wchar_p,C.c_int],W.BOOL)]:
    f=getattr(G,name)
    f.argtypes=args
    f.restype=rest

def tight(a):
    x,y,w,h=cv2.boundingRect((a>100).astype(np.uint8))
    return np.ascontiguousarray(a[y:y+h,x:x+w])

@lru_cache(512)
def render(text,font,height,selected):
    require(0<len(text)<300 and all(ord(c)>=32 and ord(c)<=65535 for c in text),'可视核验不支持多行或过长的字段。')
    w,h=max(128,len(text)*height+32),height*2+12
    dc=G.CreateCompatibleDC(None)
    bits=P()
    header=(C.c_int*10)(40,w,-h,1+(32<<16))
    bmp=G.CreateDIBSection(dc,header,0,C.byref(bits),None,0)
    face=G.CreateFontW(0-height,0,0,0,400,0,0,0,1,0,0,5,0,font)
    try:
        require(dc and face and bmp and bits.value,'无法生成本机字体样本。')
        G.SelectObject(dc,bmp)
        G.SelectObject(dc,face)
        a=np.ctypeslib.as_array((C.c_ubyte*(4*w*h)).from_address(bits.value)).reshape(h,w,4)
        a[:]=[215,120,0,0] if selected else [240,240,240,0]
        G.SetBkColor(dc,0xd77800 if selected else 0xf0f0f0)
        G.SetTextColor(dc,0xffffff if selected else 0)
        require(G.TextOutW(dc,5,3,text,len(text)),'无法绘制字段。')
        G.GdiFlush()
        return tight(a[:,:,2] if selected else 255-a[:,:,1]).copy()
    finally:
        G.DeleteDC(dc)
        G.DeleteObject(face)
        G.DeleteObject(bmp)

def compare(a,b):
    if not a.size or not b.size or abs(a.shape[0]-b.shape[0])>2 or abs(a.shape[1]-b.shape[1])>2:
        return 0.
    bigger=cv2.copyMakeBorder(a,3,3,3,3,cv2.BORDER_CONSTANT,value=0)
    scores=cv2.matchTemplate(bigger,b,cv2.TM_CCORR_NORMED)
    _,best,_,(x,y)=cv2.minMaxLoc(scores)
    if best<.80:
        return best
    # A single changed character in a long path must not hide in a high mean score.
    aligned=bigger[y:y+b.shape[0],x:x+b.shape[1]]
    delta=cv2.absdiff(aligned,b)
    per_col=np.sum(delta>100,axis=0)
    worst=np.convolve(per_col,np.ones(8,dtype=int),'full').max()
    return min(best,1-worst/(max(10,b.shape[0])*16))

def highlight(rgb,trace=None):
    mask=cv2.inRange(rgb,(0,38,105),(84,176,255))
    band=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((1,29),np.uint8))
    contours,_=cv2.findContours(band,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    rows=[cv2.boundingRect(c) for c in contours]
    hits=[(x,y,w,h) for x,y,w,h in rows if w>.60*rgb.shape[1] and 11<=h<=54 and y>40]
    if trace is not None:
        trace['rowCandidates']=[list(hit) for hit in hits[:12]]
        if len(hits)==1:
            trace['row']=list(hits[0])
    require(len(hits)==1,'没有唯一的蓝色高亮行，请在 Block type 列单击一行并检查窗口遮挡。')
    return hits[0]

def columns(rgb,row,trace=None):
    x,y,w,h=row
    region=rgb[:min(y,240),:,:3]
    gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY)
    vertical=cv2.morphologyEx((gray<125).astype('uint8'),cv2.MORPH_OPEN,np.ones((max(10,int(h*.72)),1),np.uint8))
    # Header separators share the same top and bottom. The left window edge
    # can extend down the entire screen and is excluded from the vote.
    groups={}
    for a,t,c,d,_ in cv2.connectedComponentsWithStats(vertical)[2][1:]:
        if x+30<a<x+w-5 and c<=4 and d>=h*.72 and d<h*2:
            groups.setdefault((int(t),int(d)),[]).append(int(a))
    valid=[(t,d,sorted(edges)) for (t,d),edges in groups.items() if len(edges)>=5 and min(np.diff(sorted(edges)))>=30 and t>28]
    if trace is not None:
        trace['headerCandidates']=valid[:10]
    require(len(valid)==1,'列表表头边界不清晰，请完整显示前五列并取消水平滚动。')
    t,d,edges=valid[0]
    bounds=[max(x,0)]+edges[:5]
    if trace is not None:
        trace.update(header=[t,d],columns=bounds)
    return t,d,bounds

def read_bands(rgb,trace=None,row=None):
    row=row if row is not None else highlight(rgb,trace)
    t,d,xs=columns(rgb,row,trace)
    x,y,w,h=row
    # Closing gaps across text may grow the blue band all the way to x=0.
    # Find the actual left edge in the unprocessed pixels, excluding the
    # dotted focus outline. Keep the original coordinate system for clicking.
    probe=rgb[y+1:y+h-1,x:xs[1]]
    blue=cv2.inRange(probe,(0,38,105),(84,176,255))
    solid=np.flatnonzero(np.count_nonzero(blue,axis=0)>.60*len(blue))
    require(len(solid)>0,'Block type 列没有连续蓝色背景，请检查高亮行。')
    edge=x+int(solid[0])
    lefts=[max(edge,x+2)]+[l+2 for l in xs[1:-1]]
    if trace is not None:
        trace['textLeft']=edge
        trace['textStarts']=lefts
    require(all(r-l>6 for l,r in zip(lefts,xs[1:])),'表头可见宽度不足，请展开前五列。')
    cells=[tight(rgb[y+1:y+h-1,l:r-2,0]) for l,r in zip(lefts,xs[1:])]
    heads=[tight(255-rgb[t+2:t+d-2,l:r-2,1]) for l,r in zip(lefts,xs[1:])]
    return row,xs,heads,cells

def best_font(heads,trace=None):
    choices=[]
    for name in ('Tahoma','Microsoft Sans Serif','Segoe UI','Arial'):
        for height in range(10,29):
            parts=[compare(a,render(s,name,height,False)) for a,s in zip(heads,HEADERS)]
            choices.append((min(parts),sum(parts),name,height,parts))
            if min(parts)>.999:
                break
        if choices[-1][0]>.999:
            break
    score,_,name,height,parts=max(choices)
    if trace is not None:
        trace['font']={'family':name,'height':height,'minimum':score,
                       'headerScores':dict(zip(HEADERS,parts)),
                       'bestIndividual':{s:max(c[-1][i] for c in choices) for i,s in enumerate(HEADERS)}}
    require(score>.85,'无法核实英文表头 '+HEADERS[parts.index(score)]+'，请检查前五列顺序、遮挡和缩放。')
    return score,name,height

def verify(rgb,item,trace=None,row=None):
    row,xs,heads,cells=read_bands(rgb,trace,row)
    if trace is not None:
        trace.update(headerShapes=[list(a.shape) for a in heads],
                     cellShapes=[list(a.shape) for a in cells],headerThreshold=.85,cellThreshold=.98)
    score,font,height=best_font(heads,trace)
    scores={}
    if trace is not None:
        trace['cellScores']=scores
    for i,(label,actual,text) in enumerate(zip(HEADERS,cells,expected(item))):
        if i==1 and not text or i==4 and 'comment' not in item:
            continue
        if not text.strip():
            scores[label]=0. if actual.size else 1.
        else:
            scores[label]=compare(actual,render(text.strip(),font,height,True))
    for label,quality in scores.items():
        require(quality>=.98,'无法确认高亮行 '+label+'，请检查重名、列宽、缩放或过期清单。')
    return [(xs[0]+xs[1])//2,row[1]+row[3]//2]
