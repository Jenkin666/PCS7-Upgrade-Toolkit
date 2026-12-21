"""Follow the visible Block Types order. A CSV row number is never a screen coordinate."""
from dataclasses import dataclass

import numpy as np

from . import row_vision as vision, windows as w
from .operations import Review, require
from .reference import expected, HEADERS, check_selected
from .search import row_sample, read_controls


def label(item):
    return item['chart']+' / '+item['block']+' · CH_'+item['io']


class Catalog:
    """Only indices below count are executable. Other rows are for safe traversal."""
    def __init__(self,spec):
        self.count=len(spec['items'])
        self.rows=spec['items']+spec.get('passRows',[])
        self.indices={}

    def by_shape(self,font,size,blue):
        key=(font,size,blue)
        if key not in self.indices:
            groups={}
            for i,r in enumerate(self.rows):
                h,width=vision.render(r['block'],font,size,blue).shape
                groups.setdefault(width,[]).append(i)
            self.indices[key]=groups
        return self.indices[key]

    def identify(self,cells,font,size,blue,trace):
        # Group by Block width for speed, then compare every character of the
        # full path, even if only one block with this name was selected.
        groups=self.by_shape(font,size,blue)
        width=cells[3].shape[1]
        candidates=[i for n in range(width-2,width+3) for i in groups.get(n,())]
        for field in (3,0,2,1,4):
            scores={}
            keep=[]
            for i in candidates:
                item=self.rows[i]
                text=expected(item)[field].strip()
                if (field==1 and not text) or (field==4 and 'comment' not in item):
                    keep.append(i)
                    continue
                if text not in scores:
                    scores[text]=(vision.compare(cells[field],vision.render(text,font,size,blue))
                                  if text else float(not cells[field].size))
                if scores[text]>=.98:
                    keep.append(i)
            trace[HEADERS[field]]=dict(matches=len(keep),best=max(scores.values(),default=0.))
            require(keep,'无法在本次清单中核实 '+HEADERS[field]+'。请检查列宽、清单版本及选中范围。')
            candidates=keep
        require(len(candidates)==1,'同一行对应多条记录，无法唯一确认完整 Chart 和 Block。')
        return candidates[0]


@dataclass
class Frame:
    box: tuple
    rgb: np.ndarray
    y: int
    height: int
    x: int
    current: int
    following: int | None
    bottom: bool

    def snapshot(self,y):
        return self.box,y,self.height,row_sample(self.rgb,y,self.height)

    def point(self,y):
        return [self.box[0]+self.x,self.box[1]+y+self.height//2]


def decode(catalog,box,rgb,trace,previous=None):
    row,xs,heads,cells=vision.read_bands(rgb,trace)
    _,font,size=vision.best_font(heads,trace)
    _,y,_,height=row
    trace['selectedMatch']={}
    current=catalog.identify(cells,font,size,True,trace['selectedMatch'])
    trace['selected']=catalog.rows[current]
    x,_=vision.verify(rgb,catalog.rows[current],trace,row)

    def neighbor(top,name):
        trace[name]={}
        cells=[vision.tight(255-rgb[top+1:top+height-1,l:r-2,1])
               for l,r in zip(trace['textStarts'],xs[1:])]
        return catalog.identify(cells,font,size,False,trace[name])

    if previous is not None:
        require(current!=previous,'已到列表末尾或高亮行未移动，未回绕。')
        require(y-height>=sum(trace['header']) and neighbor(y-height,'previousMatch')==previous,
                '翻页后上一行不符，请核对排序与当前高亮行。')
    following=None
    bottom=False
    try:
        require(y+2*height<=len(rgb),'下行没有完整显示。')
        following=neighbor(y+height,'nextMatch')
        trace['neighbor']=catalog.rows[following]
    except Review as err:
        # No click into a partial row or the status bar. At the viewport
        # boundary a single Down must leave the old row immediately above.
        bottom=len(rgb)-y-height<=4*height
        trace.update(nextError=str(err),nearBottom=bottom)
    return Frame(box,rgb,y,height,x,current,following,bottom)


class Sequence:
    def read_sequence(self,h,previous=None):
        self.guard(h)
        box=w.rect(h)
        trace=dict(stage='Block Types 顺序定位',rowMethod=self.opts.get('rowMethod','imageFirst'))
        self.observation={'trace':trace}
        image=w.grab(box,self.overlay,trace,hwnd=h).convert('RGB')
        self.observation.update(image=image,window=w.window_info(h,box))
        self.guard(h)
        require(w.rect(h)==box,'清单窗口发生移动，请重新核对。')
        frame=decode(self.catalog,box,np.asarray(image),trace,previous)
        if trace['rowMethod']=='controlFirst':
            fields,_=read_controls(h,trace)
            if fields is not None:
                check_selected(self.catalog.rows[frame.current],fields)
            self.guard(h)
        top=box[1]+frame.y
        self.overlay.protected=[[box[0],box[1],box[2],min(box[3],box[1]+240)],
                                [box[0],top,box[2],top+2*frame.height]]
        return frame

    def record_row(self,idx,action):
        row=self.catalog.rows[idx]
        self.job.log(action+' · '+label(row),action=action,chart=row['chart'],block=row['block'],
                     blockType='CH_'+row['io'],csvRow=row.get('row'),
                     taskIndex=idx if idx<self.catalog.count else None)

    def advance(self,h,frame):
        idx=frame.following
        if idx is not None:
            require(idx!=frame.current,'连续两行身份相同，请检查重复记录。')
            self.record_row(idx,'预读下一行')
        else:
            require(frame.bottom,'下一行无法对应清单中的 CH_DI / CH_DO，请检查列宽和待处理范围。')
        # Keep the prior verified row even if a pause arrives between key-down
        # and the next photograph. Only the final verified row gets a double-click.
        self.cursor=(frame.current,idx)
        self.matched_row=frame.snapshot(frame.y)
        self.confirm_highlight(h,frame.point(frame.y))
        self.guard(h)
        require(not any(w.U.GetAsyncKeyState(k)<0 for k in (1,2,4,0x28)),'请松开鼠标和方向键后继续。')
        self.job.log('按 ↓ 切换至下一行',action='键盘下移',fromIndex=frame.current,expectedIndex=idx)
        self.keys(0x28,h=h)
        now=self.read_sequence(h)
        if now.current==frame.current:
            # Some lists repaint late. Observe again without sending another key.
            self.wait(.18)
            now=self.read_sequence(h)
        require(now.current!=frame.current,'按 ↓ 后高亮未移动。请核对列表焦点和末行，未重复按键。')
        if idx is None:
            # At the bottom the new row could not be seen before the key.
            now=self.read_sequence(h,previous=frame.current)
        else:
            require(now.current==idx,'按 ↓ 后的高亮行与预读行不同，未打开回路。请检查排序。')
        self.record_row(now.current,'下移核实')
        return now

    def next_index(self,pending):
        if not hasattr(self,'catalog'):
            self.catalog=Catalog(self.spec)
        h=self.live['listH']
        self.focus(h)
        frame=self.read_sequence(h)
        last=getattr(self,'cursor',None)
        if last is None:
            self.record_row(frame.current,'起点核实')
            done=frame.current<self.catalog.count and self.job.rows[frame.current].get('done')
            require(frame.current in pending or done,'起点不在待处理范围内。请在 Block Types 单击要开始的那一行。')
        elif frame.current==last[0]:
            require(frame.following==last[1],'下一行已变化，请检查排序后手选下一条待处理行。')
            frame=self.advance(h,frame)
        else:
            if last[1] is None:
                frame=self.read_sequence(h,previous=last[0])
            else:
                require(frame.current==last[1],'高亮行已经改变，请选回上次核实的行或其预读下一行。')
            self.record_row(frame.current,'已在下一行，无需再按 ↓')
        passed=set()
        while frame.current not in pending:
            require(frame.current not in passed,'发现重复行，停止向下移动。')
            passed.add(frame.current)
            self.record_row(frame.current,'跳过已完成或未选行')
            frame=self.advance(h,frame)
        self.cursor=(frame.current,frame.following)
        self.job.bind(frame.current)
        self.job.seeking=False
        self.record_row(frame.current,'顺序定位')
        return frame.current

    def walk(self):
        pending=set(range(len(self.spec['items'])))
        while pending and self.job.completed<5:
            i=self.next_index(pending)
            pending.remove(i)
            self.job.completed+=1
            self.job.seeking=bool(pending and self.job.completed<5)
        return f'顺序试走通过 · {self.job.completed} 项，未双击。正式执行前请重新选中起点。'
