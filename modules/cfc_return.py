"""Locate a returned CFC frame at the destination chart's zoom, before clicking."""
import cv2
import numpy as np

from .operations import require
from .target import inside


def origin_free(rgb,left,old):
    # Thin wires may still cross an empty location. A filled block, header
    # or solid drawing area must not be covered by a return or retry.
    if not inside(old,left):
        return False
    x,y,w,h=old
    tile=rgb[y:y+h,x:x+w]
    if tile.shape[:2]!=(h,w) or w<5 or h<5:
        return False
    mask=cv2.bitwise_not(cv2.inRange(tile,(246,246,246),(255,255,255)))
    solid=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    return not np.any(solid)


def tooltip(rgb,old):
    """A hover hint intersecting the returned block obscures its frame."""
    x,y,w,h=old
    l,t=max(0,x-24),max(0,y-24)
    a=rgb[t:y+h+65,l:x+w+165]
    yellow=cv2.inRange(a,(238,232,140),(255,255,236))
    for u,v,c,d,n in cv2.connectedComponentsWithStats(yellow)[2][1:].tolist():
        if c>=30 and d>=12 and n>c*d*.40 and l+u<x+w+16 and t+v<y+h+16 and l+u+c>x-16 and t+v+d>y-16:
            return [l+u,t+v,c,d]
    return None


def park_point(rgb,left,old):
    """A blank area of this chart only. Moving here never clicks the canvas."""
    l,t,r,b=left
    x,y,w,h=old
    # Stay near the block, away from the MDI title row, sheet tabs and wires.
    l,t=max(l+20,x-280),max(t+24,y-220)
    r,b=min(r-20,x+w+280),min(b-40,y+h+220)
    require(r-l>=28 and b-t>=28,'原位附近没有可用的鼠标停放区。')
    mask=cv2.inRange(rgb[t:b,l:r],(246,246,246),(255,255,255))
    mask[max(0,y-t-35):y+h+35-t,max(0,x-l-45):x+w+45-l]=0
    safe=cv2.erode(mask,np.ones((25,25),np.uint8),borderType=cv2.BORDER_CONSTANT,borderValue=0)
    ys,xs=np.nonzero(safe)
    require(len(xs)>0,'未找到可移开鼠标的空白处，请移开提示框后继续。')
    i=np.argmin((xs+l-x-w-75)**2+(ys+t-y-8)**2)
    return [int(xs[i])+l,int(ys[i])+t]


def locate(rgb, left, data, trace):
    old=data['original']['box']
    x,y,w,h=old
    staged=data['staged']
    copy=data['copy']['box']
    scale=w/staged[2]
    width,height=round(copy[2]*scale),round(copy[3]*scale)
    # CFC snaps across differently zoomed charts. This is a bounded search
    # near the old header, not permission to accept an adjacent block.
    radius=min(30,max(16,round(w*.25)))
    l=max(left[0],x-radius-4)
    t=max(left[1],y-radius-4)
    r=min(left[2],x+width+radius+8)
    b=min(left[3],y+height+radius+8)
    trace.update(stage='归位核对',original=old,search=[l,t,r,b],expectedSize=[width,height])
    require(r>l and b>t,'原位置不在目标回路画布内。')
    require(tooltip(rgb,old) is None,'CFC 的黄色提示框遮挡了新块，请移开鼠标后重新核对。')
    area=rgb[t:b,l:r]
    # The block may be gray (no selection) or blue. Remove thin wires
    # before checking the four original edges and the header rule.
    mask=cv2.bitwise_not(cv2.inRange(area,(246,246,246),(255,255,255)))
    clean=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    candidates=[]
    for u,v,c,d,n in cv2.connectedComponentsWithStats(clean)[2][1:].tolist():
        if abs(c-width)>max(4,.08*width) or abs(d-height)>max(5,.10*height) or n<c*d*.85:
            continue
        box=[l+u+1,t+v+1,c-2,d-2]
        if not inside(box,left) or max(abs(x-box[0]),abs(y-box[1]))>radius:
            continue
        dark=area[v:v+d,u:u+c].max(2)<75
        if min(dark[0].mean(),dark[-1].mean(),dark[:,0].mean(),dark[:,-1].mean())<.88:
            continue
        if not np.any(dark[round(c*.22):round(c*.38)].mean(axis=1)>.92):
            continue
        candidates.append(box)
    trace['returnCandidates']=candidates
    require(len(candidates)==1,'原位附近未能确认唯一的新块外框。请检查遮挡、缩放或重叠，恢复位置后继续。不会重复拖回。')
    box=candidates[0]
    dx,dy=box[0]-x,box[1]-y
    trace['offset']=[dx,dy]
    # Limit automatic reacquisition to a small snap, with the old header
    # center still inside the new block. The caller also verifies selection and the vacated copy.
    require(abs(dx)<=min(16,w//4) and abs(dy)<=min(16,h//4),
            f'归位偏移过大（{dx}, {dy}），请将新块移回原位置后继续。')
    return box
