"""Plan the two CFC work areas in window pixels. All rectangles are half-open."""
import cv2
import numpy as np

from .operations import Review,require
from . import target

def old_grab(opts):
    return opts.get('oldGrabX',25),opts.get('oldGrabY',5)


def copy_grab(opts):
    return opts.get('copyGrabX',12),opts.get('copyGrabY',8)


def select_point(point,opts):
    return [point[0]+opts.get('selectDx',1),point[1]+opts.get('selectDy',10)]


def return_point(box,opts):
    return [box[0]+opts.get('returnDx',5),box[1]+opts.get('returnDy',0)]


PAD_X,PAD_Y=36,22


def contains(area,rect):
    l,t,r,b=area
    return l<=rect[0] and t<=rect[1] and r>=rect[2] and b>=rect[3]


def separate(a,b):
    return a[2]<=b[0] or b[2]<=a[0] or a[3]<=b[1] or b[3]<=a[1]


def clear(rgb,area):
    l,t,r,b=area
    return 0<=l<r<=rgb.shape[1] and 0<=t<b<=rgb.shape[0] and bool(np.all(rgb[t:b,l:r]>244))


def region(x,y,w,h,grab):
    return dict(rect=[x,y,x+w,y+h],area=[x-PAD_X,y-PAD_Y,x+w+PAD_X,y+h+PAD_Y],
                point=[x+grab[0],y+grab[1]])


def occupied(rgb,right,template):
    l,t,r,b=right
    require(0<=l<r<=rgb.shape[1] and 0<=t<b<=rgb.shape[0] and target.inside(template,right),
            '模板或工作区超出右侧图纸。')
    mask=cv2.bitwise_not(cv2.inRange(rgb[t:b,l:r],(245,245,245),(255,255,255)))
    x,y,w,h=template
    mask[max(0,y-t-8):y-t+h+8,max(0,x-l-12):x-l+w+12]=255
    return cv2.integral(mask,sdepth=cv2.CV_64F)


def options(integral,right,size,zone,preferred,label):
    # A summed-area table tests an entire block plus snap and pin margins.
    # No averaging across a gray frame, wire, or another block.
    w,h=size
    W,H=w+2*PAD_X,h+2*PAD_Y
    l,t,r,b=right
    require(r-l>=W and b-t>=H,label+'所需空间大于右侧窗口，请调整缩放。')
    a=integral
    free=(a[H:,W:]+a[:-H,:-W]==a[H:,:-W]+a[:-H,W:])
    if zone:
        require(contains(right,zone),label+'标定范围不在右侧图纸内。')
        u,v,p,q=zone
        x0,y0=u-l-PAD_X,v-t-PAD_Y
        free[:max(0,y0)]=False
        free[:,:max(0,x0)]=False
        free[max(0,q-t-PAD_Y-h+1):]=False
        free[:,max(0,p-l-PAD_X-w+1):]=False
        preferred=((u+p-w)//2,(v+q-h)//2)
    ys,xs=np.nonzero(free)
    require(len(xs)>0,label+'找不到完整白色区域。请检查图框、遮挡和标定范围。')
    xs+=l+PAD_X
    ys+=t+PAD_Y
    cost=(xs-preferred[0])**2+(ys-preferred[1])**2
    return xs,ys,cost


def pairs(a,b,size_a,size_b):
    # Usually the two nearest fits already work. If they collide, minimize
    # total squared displacement over all horizontal/vertical separations.
    i,j=int(a[2].argmin()),int(b[2].argmin())
    def at(tab,k):
        return int(tab[0][k]),int(tab[1][k])
    if separate(region(*at(a,i),*size_a,(0,0))['area'],region(*at(b,j),*size_b,(0,0))['area']):
        return at(a,i),at(b,j)
    best=None
    for axis,pad in enumerate((PAD_X,PAD_Y)):
        for rev in (False,True):
            first,second=(b,a) if rev else (a,b)
            gap=(size_b if rev else size_a)[axis]+2*pad
            # Cheapest second rectangle at or after each possible coordinate.
            n=int(second[axis].max())+1
            costs=np.full(n,np.iinfo(np.int64).max,dtype=np.int64)
            np.minimum.at(costs,second[axis],second[2])
            tail=np.minimum.accumulate(costs[::-1])[::-1]
            candidates=np.flatnonzero(first[axis]+gap<n)
            if not len(candidates):
                continue
            scores=first[2][candidates]+tail[first[axis][candidates]+gap]
            k=int(scores.argmin())
            if best is not None and scores[k]>=best[0]:
                continue
            i=int(candidates[k])
            valid=np.flatnonzero(second[axis]>=first[axis][i]+gap)
            j=int(valid[second[2][valid].argmin()])
            start,end=at(first,i),at(second,j)
            best=(int(scores[k]),(end,start) if rev else (start,end))
    require(best is not None,'找不到两处互不重叠的完整空白区，请调整模板或标定范围。')
    return best[1]


def plan(rgb,right,template,io,opts,zones,original=None,staged=None):
    l,t,r,b=right
    _,_,w,h=template
    scale=(w-2)/original[2] if original else 1.
    require(.25<=scale<=5,'左右画布缩放差异过大，请核对旧块和模板。')
    old_h=round(original[3]*scale)+2 if original else round(w*(1.255 if io=='DI' else .84))
    require(w*.5<=old_h<=w*3,'旧块尺寸与模板不匹配，无法推算落点。')
    old_size=(w,old_h)
    new_size=(w,h)
    def prefer(key,grab):
        return (round(l+(r-l)*opts[key+'X']/100)-grab[0],
                round(t+(b-t)*opts[key+'Y']/100)-grab[1])
    new_grab=copy_grab(opts)
    grab=old_grab(opts)
    if original:
        require(grab[0]<original[2] and grab[1]<original[3],'旧块抓取偏移超出旧块。')
    require(new_grab[0]<w and new_grab[1]<h,'副本抓取偏移超出模板。')
    expected=prefer('old',grab)
    integral=occupied(rgb,right,template)
    new=options(integral,right,new_size,zones.get('copy'),prefer('new',new_grab),'新副本')
    if staged is not None:
        x,y,sw,sh=staged
        old=region(x-1,y-1,sw+2,sh+2,(1,1))
        require(contains(right,old['area']) and separate(old['area'],target.bounds(template)),
                '暂存块离画布边缘或模板太近。')
        if zones.get('source'):
            require(target.inside(staged,zones['source']),'实际暂存块不在标定范围内。')
        ox,oy,ex,ey=old['area']
        xs,ys,cost=new
        ok=(xs+w+PAD_X<=ox)|(xs-PAD_X>=ex)|(ys+h+PAD_Y<=oy)|(ys-PAD_Y>=ey)
        valid=np.flatnonzero(ok)
        require(len(valid)>0,'暂存后找不到独立的副本空白区，保留旧块。')
        j=int(valid[cost[valid].argmin()])
        position=(int(xs[j]),int(ys[j]))
    else:
        candidates=options(integral,right,old_size,zones.get('source'),expected,'旧块暂存')
        start,position=pairs(candidates,new,old_size,new_size)
        old=region(*start,*old_size,[round(v*scale) for v in grab])
        sx,sy=select_point(old['point'],opts)
        require(start[0]<=sx<start[0]+w and start[1]<=sy<start[1]+old_h,
                '暂存后单击偏移超出预计块框。请检查旧块抓取和暂存后单击设置。')
        old['select']=[sx,sy]
    copy=region(*position,*new_size,new_grab)
    return dict(old=old,new=copy,scale=round(scale,3),staged=staged is not None,
                estimated=original is None and staged is None,right=list(right))


def locate_staged(rgb,right,template,planned,zones,blues):
    """Find the actual frame from the whole right chart, never crop at the mouse point."""
    rect=planned['old']['rect']
    x,y,r,b=rect
    w,h=r-x,b-y
    def near(box):
        u,v,c,d=box
        return (target.inside(box,right) and separate(target.bounds(box),target.bounds(template))
                and abs(u-x)<=max(24,w*.4) and abs(v-y)<=max(24,h*.3)
                and abs(c-w)<=max(6,w*.08) and abs(d-h)<=max(8,h*.12))
    selected=[list(box) for box in blues if target.inside(box,right) and
              separate(target.bounds(box),target.bounds(template))]
    if selected:
        require(len(selected)==1 and near(selected[0]),'暂存区选中块位置、尺寸或数量不符，请核对实际落点。')
        box=selected[0]
    else:
        frames=[[u+1,v+1,c-2,d-2] for (u,v,c,d),_ in target.frames(rgb,right)]
        hits=[box for box in frames if near(box)]
        require(len(hits)==1,'未找到唯一的暂存旧块外框，请检查遮挡和缩放。不会再次拖动。')
        box=hits[0]
    if zones.get('source'):
        require(target.inside(box,zones['source']),'实际暂存块不在标定范围内，请恢复位置再继续。')
    return box,bool(selected)


def preview(rgb,opts,zones,result):
    """Full-window screenshots lack live HWND bounds. Infer the right chart from its frame."""
    template=result['target']
    if template.get('kind') not in ('DI','DO') or not template.get('rect'):
        return dict(error='请显示完整的 DI 或 DO 模板。')
    H,W=rgb.shape[:2]
    tx,ty,tw,th=template['rect']
    if tx<W*.5 or H<3*th:
        return dict(error='请使用左右并排的完整 CFC 截图。')
    # Locate the long vertical CFC client frame immediately right of the split.
    dark=(rgb.max(axis=2)<90).astype('uint8')
    stats=cv2.connectedComponentsWithStats(cv2.morphologyEx(dark,cv2.MORPH_OPEN,
                                            np.ones((max(10,H//3),1),np.uint8)))[2][1:]
    edges=[(int(x),int(y),int(height)) for x,y,width,height,_ in stats
           if W*.45<x<W*.58 and width<=5 and y<=ty and y+height>=ty+th-3]
    if edges:
        x,y,height=min(edges,key=lambda e:abs(e[0]-W*.51))
        ends=[int(u) for u,v,c,d,_ in stats if u>tx+tw and c<=4 and d>=height and v<=y]
        right=[x-2,max(0,y-2),max(ends)-8 if ends else W-12,min(H,y+height+23)]
    else:
        right=[W//2,round(H*.115),W-12,H-40]
    blues=[list(b) for b in result['sources']]
    if len(blues)>1:
        return dict(error='请只选中一个旧块再预览。')
    staged=blues[0] if blues and target.inside(blues[0],right) else None
    original=blues[0] if blues and not staged else None
    if original and original[0]+original[2]>right[0]:
        return dict(error='蓝色块跨越图纸边界，请检查窗口排列。')
    try:
        return plan(rgb,right,template['rect'],template['kind'],opts,zones,original,staged)
    except Review as e:
        return dict(error=str(e))
