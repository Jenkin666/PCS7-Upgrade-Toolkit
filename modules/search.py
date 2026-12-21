"""Reference Data → Block Types only. No clipboard, global row index or focus bypass."""
import ctypes
import re
import time

from . import windows as w
from .operations import Review,require
from .reference import parse_title,caption_context,selection,check_selected

def reference_windows():
    return [h for h in w.sources(False) if parse_title(w.title(h))]

def identity(h):
    return dict(listH=h,listPid=w.pid(h),listTitle=w.title(h))

def match_reference(spec):
    matches=[]
    for h in reference_windows():
        ctx=parse_title(w.title(h))
        if all(ctx[k].casefold()==spec[k].casefold() for k in ('project','cpu')):
            matches.append(h)
    return w.one(matches,'没有唯一匹配的 Display Chart Reference Data → Block Types。请核对 Project 与 CPU / Station。')

def read_controls(h,trace=None):
    try:
        rows=w.bridge(h,'selected')['selected']
    except Review as exc:
        if trace is not None:
            trace['controlError']=str(exc)
        # Some custom controls have no selection provider. Only the complete
        # image check below may authorize a double click in this case.
        return None,None
    if trace is not None:
        trace['selectedControls']=len(rows)
    if not rows:
        return None,None
    row=w.one(rows,'请在 Block Types 中只选中一条记录。')
    if trace is not None:
        trace['controlHeaders']=row['headers']
        trace['offscreen']=bool(row.get('offscreen'))
    if row.get('offscreen'):
        return None,None
    return selection(row['headers'],row['fields']),row.get('box')

def inspect(template,method='imageFirst'):
    w.dpi()
    refs=reference_windows()
    editors=w.windows()
    charts=[s for h in editors for s in w.charts(h).values()]
    templates=[n for n in charts if n.split(' -- ')[0].strip()==template]
    others=[n for n in charts if n not in templates]
    scope=parse_title(w.title(refs[0])) if len(refs)==1 else None
    tpl=caption_context(templates[0]) if len(templates)==1 else None
    result=dict(references=[w.title(h) for h in refs],editors=[w.title(h) for h in editors],
                templates=templates,charts=others,context=scope or tpl,warning='',selection=None)
    if len(refs)>1 or len(templates)>1 or (scope and tpl and any(scope[k]!=tpl[k] for k in ('project','cpu'))):
        result.update(context=None,warning='窗口重复或模板与清单工程不一致，请检查后重新读取。')
    elif len(refs)==1 and method=='imageOnly':
        result['warning']='仅图像识别已启用，已按标题读取工程。请用 CSV 选择任务。'
    elif len(refs)==1:
        try:
            fields,_=read_controls(refs[0])
            if fields:
                result['selection']=fields
            else:
                result['warning']='控件未提供完整选中行。可导入 CSV 并测试高亮行识别。'
        except Review as e:
            result['warning']=str(e)
    return result

def row_sample(rgb,y,height):
    import hashlib
    # Include the entire text height, excluding only the focus outline.
    return hashlib.sha256(rgb[y+1:y+height-1,5:-5].tobytes()).digest()

def selected_line(h,item,observation=None,*,mode='controlFirst',overlay=None,require_column=False):
    # Legacy direct callers use the control-first contract. Desktop tasks pass
    # the operator's frozen selection, defaulting to imageFirst.
    import numpy as np
    from . import row_vision
    require(mode in ('imageFirst','controlFirst','imageOnly'),'无效的高亮行核验方式。')
    before=w.rect(h)
    trace={} if observation is None else observation.setdefault('trace',{})
    trace.update(stage='selected row',rowMethod=mode,controlAttempted=False)

    def visible():
        require(w.U.GetForegroundWindow()==h and w.rect(h)==before,'列表已移动或失焦，请重新核对。')

    def controls():
        visible()
        start=time.monotonic()
        trace['controlAttempted']=True
        try:
            fields,box=read_controls(h,trace)
        finally:
            trace['controlMs']=round((time.monotonic()-start)*1000,1)
        visible()
        if fields is not None:
            trace['controlFields']=fields
            check_selected(item,fields)
            if box and len(box)==4:
                return box
        return None

    def capture():
        visible()
        image=w.grab(before,overlay,trace,hwnd=h).convert('RGB')
        visible()
        if observation is not None:
            observation.update(image=image,window=w.window_info(h,before))
        trace['stage']='highlight'
        rgb=np.asarray(image)
        row=row_vision.highlight(rgb,trace)
        _,y,_,height=row
        snap=(before,y,height,row_sample(rgb,y,height))
        if overlay is not None:
            # Keep both header and selection unobscured after the HUD returns.
            top=before[1]+y
            overlay.protected=[[before[0],before[1],before[2],min(before[3],before[1]+240)],
                               [before[0],top,before[2],top+height]]
        return rgb,row,snap

    def control_point(box,row,snap):
        x,y,_,height=row
        point=[max(before[0]+x,box[0])+14,before[1]+y+height//2]
        require(w.inside(box,point) and w.inside(before,point),'选中控件与高亮行位置不一致。')
        visible()
        trace['verifiedBy']='controls'
        return point,'控件与高亮行',snap

    box=controls() if mode=='controlFirst' else None
    rgb,row,snapshot=capture()
    if box is not None:
        result=control_point(box,row,snapshot)
        if not require_column:
            return result
    trace['stage']='visual verification'
    try:
        x,y=row_vision.verify(rgb,item,trace,row)
    except Review as exc:
        # A field mismatch must not be reinterpreted as a successful lookup by
        # another method. Only missing layout/font evidence may use a fallback.
        if require_column or mode!='imageFirst' or 'cellScores' in trace:
            raise
        trace['imageError']=str(exc)
        box=controls()
        if box is None:
            raise
        _,new_row,new_snapshot=capture()
        require(snapshot==new_snapshot and row==new_row,'控件读取期间选中行发生变化，请重新核对。')
        return control_point(box,new_row,new_snapshot)
    visible()
    trace['verifiedBy']='image'
    return [before[0]+x,before[1]+y],'高亮行图像',snapshot

class Search:
    def find_block(self,h,item):
        self.guard(h)
        self.job.step('Ctrl + F · '+item['block'])
        self.keys(17,0x46,h=h)
        end=time.monotonic()+self.opts['findTimeout']
        while True:
            self.job.check()
            dialog=w.U.GetForegroundWindow()
            if dialog and dialog!=h:
                break
            require(time.monotonic()<end,'未出现 Find 对话框。')
            self.wait(.06)
        require(w.pid(dialog)==w.pid(h) and w.U.GetAncestor(dialog,3)==w.U.GetAncestor(h,3)
                and w.cls(dialog)=='#32770' and re.match(r'^(Find|Search|查找|搜索)(?:\b|[ :：])',w.title(dialog),re.I),
                '出现了非预期的查找窗口，未输入内容。')
        edit=w.one((k for k in w.listing(dialog) if w.cls(k).lower()=='edit' and w.U.IsWindowEnabled(k)),
                   '找不到唯一的 Find 输入框。')
        self.guard(dialog)
        buf=ctypes.create_unicode_buffer(item['block'])
        require(w.send(edit,12,0,ctypes.addressof(buf)) and w.value(edit)==item['block'],'查找框写入未核实。')
        self.guard(dialog)
        self.keys(13,h=dialog)
        end=time.monotonic()+self.opts['findTimeout']
        while w.U.IsWindowVisible(dialog) or w.U.GetForegroundWindow()!=h:
            self.job.check()
            fg=w.U.GetForegroundWindow()
            require(fg in (None,h,dialog) and time.monotonic()<end,
                    'Find 未正常返回清单，可能无结果或有其他弹窗。请人工核对。')
            self.wait(.06)
        self.guard(h)

    def confirm_highlight(self,h,point):
        import numpy as np
        box,y,height,digest=self.matched_row
        require(w.rect(h)==box and box[1]+y<=point[1]<box[1]+y+height,'清单位置已经变化，请重新核对。')
        top=box[1]+y
        overlay=getattr(self,'overlay',None)
        trace=getattr(self,'observation',{}).get('trace',{})
        if trace.get('overlayCapture')=='window':
            # The full frame needed an independent window capture. Taking a
            # desktop band alone can switch renderers at the HUD boundary.
            whole=w.grab(box,overlay,hwnd=h)
            band=whole.crop((0,y,whole.width,y+height))
        else:
            band=w.grab((box[0],top,box[2],top+height),overlay,hwnd=h)
        require(w.rect(h)==box,'复核时列表位置已改变，已取消操作。')
        require(row_sample(np.asarray(band.convert('RGB')),0,height)==digest,
                '待点击行或高亮行发生变化，已取消。')

    def reference_point(self,item,search=False):
        h=self.live['listH']
        self.focus(h)
        if search and not self.job.data.get('awaitingMatch'):
            self.find_block(h,item)
        self.job.step('核对 Block type、Chart、Block 与清单原文')
        self.observation={}
        try:
            point,via,self.matched_row=selected_line(h,item,self.observation,
                mode=self.opts.get('rowMethod','imageFirst'),overlay=self.overlay,
                require_column=getattr(self,'spec',{}).get('sequential',False))
        except Review as e:
            self.job.data['awaitingMatch']=True
            tip=' 请保留诊断包并检查列宽。' if self.spec.get('probe') else ' 请手动选中准确行后继续，程序将重新核对。'
            raise Review(str(e)+tip) from e
        self.job.data.pop('awaitingMatch',None)
        self.guard(h)
        self.job.log(via+'已匹配 · '+item['block'])
        self.row_verified=True
        return point
