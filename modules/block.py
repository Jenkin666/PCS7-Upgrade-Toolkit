"""DI / DO interactions. Every destructive step is tied to the current MDI chart and instance."""
import re
import ctypes
import numpy as np
from . import cfc,target,pins,cfc_return,placement,block_identity,timing
from .timing import runtime_patch
from .cfc_dialogs import Confirmations
from .operations import Review,require
from .windows import U,one,title,value,cls,rect,center,inside,listing,send,charts,pid

TYPES={'DI':'Pcs7DiIn','DO':'Pcs7DiOu'}

def same_slot(before,after,*,width_delta=0):
    """Offline comparison of legacy v1.0.10 bitmap records only."""
    a=np.array(before,dtype=np.uint8)
    b=np.array(after,dtype=np.uint8)
    if np.array_equal(a,b):
        return True
    # Different grid snapping can narrow the block and the right-aligned
    # OB label by a single blank column. Never remove or resample any ink.
    if (a.ndim!=2 or b.ndim!=2 or a.shape[0]!=b.shape[0] or
            abs(width_delta)!=1 or b.shape[1]-a.shape[1]!=width_delta):
        return False
    smaller,larger=(a,b) if width_delta==1 else (b,a)
    return np.array_equal(np.pad(smaller,((0,0),(1,0))),larger)

def zone(rectangle,pad,rgb):
    x,y,w,h=rectangle
    return [max(x-pad,0),max(y-pad,0),min(x+w+pad,rgb.shape[1]),min(y+h+pad,rgb.shape[0])]

def block_point(b,opts=None):
    dx,dy=placement.copy_grab(opts) if opts is not None else (min(12,b[2]//5),min(8,b[3]//6))
    require(dx<b[2] and dy<b[3],'块头抓取偏移超出实际块框。')
    return [b[0]+dx,b[1]+dy]

def unique_target(rgb,opts,area,io):
    candidate=target.inspect(rgb,opts,area)
    require(candidate.get('kind')==io and candidate.get('state')=='found',
            '工作区目标不唯一或不是 '+TYPES[io]+'，请核对缩放与框选。')
    names={(r['side'],r['name']) for r in candidate['pins']}
    require({('in','PV_In'),('out','PV_Out'),('out','SimAct')}<=names,'目标关键管脚不完整。')
    return candidate

def read_template(rgb,opts,area,io):
    # The second line and required pins identify the type. Compare the whole
    # first line separately so a similarly named copy cannot be the original.
    from .row_vision import tight,render,compare
    found=unique_target(rgb,opts,area,io)
    name=opts['name'+io].strip()
    x,y,w,h=found['rect']
    blue=found['selected']
    line=rgb[y+1:y+(19 if w>=155 else 14),x+1:x+w-1]
    ink=tight(line[:,:,0] if blue else 255-line[:,:,1])
    score=max(compare(ink,render(name,'Courier New',size,blue))
              for size in ((12,11,13) if w>=155 else (10,9,11)))
    require(score>=.985,'已识别 '+TYPES[io]+'，但模板名与 '+name+' 不符或被遮挡。请核对 Template Block 和缩放。')
    found.update(name=name,nameScore=score)
    return found

def connection(rgb,row,opts):
    x,y=row['point']
    side=row['side']
    line=pins._line_mask(rgb[max(0,y-12):y+13])
    yy=min(y,12)
    _,length,bend,_=pins._measure_wire(line,side,(x,yy-1,1,3),x,1,opts)
    require(length>3,'未识别到目标管脚短线。')
    return bool(length>=opts['wireMin'] or bend)

class Replacement(Confirmations):
    def popup(self,pattern):
        for _ in range(24):
            self.job.check()
            h=U.GetForegroundWindow()
            if h!=self.h:
                require(pid(h)==pid(self.h) and cls(h)=='#32770' and re.search(pattern,title(h),re.I),
                        '出现非预期窗口，已停止自动输入。')
                self.guard(h)
                self.overlay.avoid=[rect(h)]
                self.overlay.show(self.job.status())
                return h
            self.wait(.06)
        raise Review('未找到预期对话框，请核对当前块和缩放。')

    def button(self,h,labels):
        self.guard(h)
        b=one((k for k in listing(h) if cls(k)=='Button' and U.IsWindowEnabled(k) and
               value(k).replace('&','').strip().casefold() in labels),'没有唯一可用的确认或取消按钮。')
        self.click(center(rect(b)),h)

    def field(self,h,label):
        controls=listing(h)
        marker=one((k for k in controls if cls(k)=='Static' and
                    value(k).strip().rstrip(':：').replace('&','').casefold()==label.casefold()),
                   '没有唯一的属性标签 '+label)
        a,b,c,d=rect(marker)
        return one((k for k in controls if cls(k).lower()=='edit' and rect(k)[0]>=c-2 and
                  rect(k)[1]-4<=(b+d)//2<=rect(k)[3]+4 and U.IsWindowEnabled(k)),
                  '属性输入框不唯一 '+label)

    def set_value(self,h,control,text):
        self.guard(h)
        buf=ctypes.create_unicode_buffer(text)
        require(send(control,12,0,ctypes.addressof(buf)) and value(control)==text,'字段未完整写入，未自动确认。')

    def properties(self,box,chart,kind,expected,change):
        # Sole block-Properties opening: submit the name and optional comment.
        require(self.d.get('deleted') and chart==self.template and box==self.d['copy']['box']
                and expected==self.d['copy']['name'] and expected!=self.tplname,
                '未确认旧块已删除或副本身份不符，禁止写入。')
        self.click(self.point(block_point(box,self.opts)),double=True)
        h=self.popup(r'^Properties\s*-\s*Block\b')
        controls=listing(h)
        require(any(cls(k)=='Static' and value(k).strip().casefold()==kind.casefold() for k in controls),
                '属性窗口块类型不匹配。')
        fields={'name':self.field(h,'Name'),'comment':self.field(h,'Comment')}
        initial={key:value(control) for key,control in fields.items()}
        require(initial['name']==expected and title(h).endswith(chart+'\\'+expected),
                '属性窗口所属回路或副本临时名不匹配。')
        for key,text in change.items():
            control=fields[key]
            require(not (U.GetWindowLongW(control,-16)&0x800),key+' 只读，请手动恢复该副本。')
            require(0<len(text.encode('utf-16-le'))//2<=send(control,0x00D5),
                    key+' 长度超出属性框限制，请核对断点。')
        for key,text in change.items():
            self.set_value(h,fields[key],text)
        actual={key:value(control) for key,control in fields.items()}
        require(actual==dict(initial,**change),'Name 或 Comment 回读不一致，未提交。')
        self.button(h,{'ok','确定'})
        self.guard()
        self.job.save('已提交名称与有效注释，等待截图核对块头',fieldsVerified=True,uncertain='renamed')
        return actual

    def selected(self,area,rgb=None):
        if rgb is None:
            rgb=self.photo()
        return list(one((b for b in cfc.blue_regions(rgb,self.opts) if target.inside(b,area)),
                    '无法确认唯一选中块，请重新选择正确的块。'))

    def choose(self,box):
        self.click(self.point(block_point(box)))
        rgb=self.photo()
        actual=self.selected(zone(box,9,rgb),rgb)
        require(abs(actual[0]-box[0])<=4 and abs(actual[1]-box[1])<=4,'选中位置发生变化。')
        return actual

    def bind(self,item,data):
        self.item,self.d,self.io=item,data,item['io']
        self.checked_return=None
        self.checked_rename=False
        self.fresh_copy=False
        self.template=self.opts['template'].strip()
        self.tplname=self.opts['name'+self.io].strip()
        self.chartname=item['chart'].split('\\')[-1]
        self.tpl=self.live['tpl']
        self.open_item(item)
        from .reference import caption_context
        ctx=caption_context(title(self.tpl))
        require(title(self.tpl).split(' -- ')[0].strip()==self.template and ctx and
                all(ctx[k].casefold()==self.spec[k].casefold() for k in ('project','cpu')),
                '模板回路、Project 或 CPU 已变化。')
        self.activate(self.tpl)
        if not data.get('original'):
            # Tile only when the target is hidden or the two MDI children overlap.
            a,b=rect(self.chart),rect(self.tpl)
            if min(a[2],b[2])-max(a[0],b[0])>5 and min(a[3],b[3])-max(a[1],b[1])>5:
                self.activate(self.chart)
                send(U.GetParent(self.tpl),0x226,0)
                self.wait()
                self.activate(self.tpl)
        self.change_sheet(self.opts['part'+self.io],self.opts['sheet'+self.io])
        self.fixed=self.geometry()
        self.left=self.local(rect(self.chart,True))
        self.right=self.local(rect(self.tpl,True))
        require(self.left[2]<=self.right[0]+4,'请将目标图纸放左侧、模板放右侧，再继续。')
        self.overlay.avoid=[rect(self.tpl)]
        self.overlay.show(self.job.status())
        rgb=self.photo()
        size,self.zones=cfc.zones_for(rgb,self.opts)
        if data.get('original'):
            old=data['original']
            require(self.left==old['left'] and self.right==old['right'],'两侧画布已变化，请恢复原布局。')
            self.templateBox=old['templateBox']
            self.placement=old['placement']
            self.verify_template(rgb)
            if data.get('uncertain'):
                self.reconcile()
        else:
            require(not self.opts['regions'] or self.zones,'屏幕尺寸与标定不符，请先试识别并保存本机配置。')
            area=self.zones.get('target',self.right)
            template=read_template(rgb,self.opts,area,self.io)
            self.job.log('截图核实模板 · '+template['name']+' / '+TYPES[self.io],
                         typeScore=template['score'],nameScore=template['nameScore'])
            self.templateBox=template['rect']
            require(target.inside(self.templateBox,self.right),'模板不在右侧子窗口。')

    def reconcile(self):
        key=self.d['uncertain']
        old=self.d['original']
        if key=='staged':
            self.job.save('已从暂存区重新核对旧块',uncertain='',staged=self.locate_old())
        elif key=='copy':
            self.job.save('已重新确认现有副本',uncertain='',copy=self.find_copy())
        elif key=='deleted':
            self.confirm_removed()
            self.job.save('确认旧块已移除，禁止再次删除',uncertain='',deleted=True)
        elif key=='renamed':
            require(self.d.get('deleted'),'无法确认删除断点，禁止写入。')
            self.rename(recovering=True)
            self.job.save('已核实 Name 和 Comment',uncertain='',renamed=True)
        elif key=='returned':
            # A Continue is allowed to finish a failed return only when the
            # named new instance is still at its saved source and the old site
            # is empty. A completed move must never be dragged a second time.
            rgb=self.photo()
            if cfc_return.origin_free(rgb,self.left,old['box']):
                require(self.d.get('returnAttempts',1)<2,
                        '已尝试归位两次。请人工将新块移回原位后再继续，程序将只核对。')
                self.job.log('继续时核实右侧副本和左侧原位，仅重试归位。')
                box=self.return_block()
            else:
                box=self.check_returned()
            self.job.save('确认已归位',uncertain='',returned=box)
        elif key=='predecessor':
            # Setting the same verified predecessor is idempotent.
            self.predecessor()
            self.job.save('重新核对插入前驱',uncertain='',predecessor=True)
        else:
            raise Review('请核对未完成的动作 '+key)

    def verify_template(self,rgb):
        found=read_template(rgb,self.opts,zone(self.templateBox,6,rgb),self.io)
        require(found['rect']==self.templateBox,'模板原件的位置已改变，请核对模板和缩放。')
        return found

    def landing(self,which):
        return self.placement[which]['point']

    def workspace(self,which):
        return self.placement[which]['area']

    def blank(self,which,rgb):
        rect=self.workspace(which)
        name='旧块暂存' if which=='old' else '新副本'
        require(placement.contains(self.right,rect) and placement.clear(rgb,rect),
                name+'区域已变化，请检查遮挡和标定。当前落点 '+str(self.landing(which)))

    def read_original(self):
        self.activate(self.chart)
        rgb=self.photo()
        box=self.selected(self.left,rgb)
        if self.spec['source']=='list':
            require(self.row_verified,'尚未核对本次 Block Types 选中行，禁止移动。')
            require('comment' in self.item or self.spec.get('probe')=='stage',
                    '未读取 Block comment 列，请重新导入完整清单。')
        meta=dict(name=self.item['block'],comment=self.item.get('comment',''),
                  fromList=self.spec['source']=='list',binding=block_identity.binding(self.item))
        self.placement=placement.plan(rgb,self.right,self.templateBox,self.io,self.opts,self.zones,box)
        self.job.log('已检查暂存区和副本空白区 · 缩放 ×'+str(self.placement['scale']),placement=self.placement)
        self.evidence('before')
        return dict(**meta,box=box,templateBox=self.templateBox,placement=self.placement,
                    left=self.left,right=self.right)

    def locate_old(self,before=None):
        # Original script 6b. A fresh drag always gets the selection click
        # before the first frame is inspected. Recovery never replays the drag.
        trace=dict(stage='暂存后核对',placement=self.placement)
        self.observation={'trace':trace}
        if before is not None:
            pt=placement.select_point(self.landing('old'),self.opts)
            require(inside(self.placement['old']['rect'],pt) and inside(self.right,pt),
                    '旧块选中点超出预计块框，未点击。')
            trace['selectAfterDrag']=pt
            self.click(self.point(pt))
            self.job.log('拖动后已单击旧块 · 等待蓝色选中',selectAfterDrag=pt)
        rgb=self.photo()
        blues=cfc.blue_regions(rgb,self.opts)
        trace['blueRegions']=blues
        box,selected=placement.locate_staged(rgb,self.right,self.templateBox,self.placement,self.zones,blues)
        if not selected:
            # An unselected gray block can be identified by its complete frame.
            # Reacquire it once at its actual header, never double-click it.
            self.click(self.point(block_point(box)))
            rgb=self.photo()
            actual=self.selected(self.right,rgb)
            require(max(abs(a-b) for a,b in zip(actual,box))<=3,'暂存块选中后位置发生变化。')
            box=actual
        trace['actual']=box
        if before is not None:
            require(placement.clear(before,zone(box,5,before)),
                    '实际落位超出了拖动前的完整空白区，请检查旧块及图框。')
        self.verify_old(box,rgb)
        # Same frame as the identity check, after the selection click.
        old=timing.read(rgb,box)
        self.d['oldTiming']=old
        trace['oldTiming']=old
        message='旧块时序 · '+timing.describe(old)
        if old.get('reason'):
            message='警告 · '+message+' · '+old['reason']+'，继续执行'
        self.job.log(message,oldTiming=old)
        # Re-evaluate empty space with the actual snapped block and wires.
        self.placement=placement.plan(self.photo(),self.right,self.templateBox,self.io,self.opts,
                                      self.zones,self.d['original']['box'],box)
        self.d['original']['placement']=self.placement
        self.job.log('已核对暂存旧块 · '+self.item['block'],box=box,placement=self.placement)
        self.observation={}
        return box

    def verify_old(self,box,rgb=None):
        if rgb is None:
            rgb=self.photo()
            if tuple(box) not in cfc.blue_regions(rgb,self.opts):
                self.click(self.point(block_point(box)))
                rgb=self.photo()
        require(self.selected(self.right,rgb)==list(box),'必须只选中刚才定位的暂存旧块。')
        check=block_identity.verify_old(rgb,box,self.item,self.d['original'])
        if getattr(self,'observation',None):
            self.observation.setdefault('trace',{}).update(check)
        return check

    def stage(self):
        box=self.d['original']['box']
        self.activate(self.chart)
        rgb=self.photo()
        require(self.selected(self.left,rgb)==box,'原块选择已变化，未拖动。')
        self.verify_template(rgb)
        self.blank('old',rgb)
        self.blank('new',rgb)
        dx,dy=placement.old_grab(self.opts)
        require(inside(self.left,placement.return_point(box,self.opts)),
                '归位偏移超出左侧回路，请先修改常用位置与偏移。')
        self.drag(self.point([box[0]+dx,box[1]+dy]),self.point(self.landing('old')))
        return self.locate_old(before=rgb)

    def source(self):
        rgb=self.photo()
        box=self.d['staged']
        if tuple(box) not in cfc.blue_regions(rgb,self.opts):
            box=self.choose(box)
            rgb=self.photo()
        located=pins.detect_pins(rgb,box,cfc.templates(self.io),self.opts)
        names=[p.side+':'+p.name for p in located]
        require(set(cfc.PROFILES[self.io]['required'])<=set(names),'旧块必需管脚不完整。')
        rows,issues=cfc.classify(self.io,located,self.opts)
        require(not issues,'旧块待复核 · '+' / '.join(issues))
        require(all(r['length']>3 or (r['name']=='Q_LAST' and not r['connected']) for r in rows),
                '有管脚未读到完整引线，禁止继续。')
        return rows,rgb

    def read_connections(self):
        rows,rgb=self.source()
        dest,issues=target.verify(rgb,self.opts,zone(self.templateBox,6,rgb),self.io,rows)
        require(not issues and dest['state']=='matched','模板与管脚不匹配 · '+' / '.join(issues))
        return rows

    def predecessor(self):
        self.verify_old(self.d['staged'])
        self.keys(16,0x7A)
        self.predecessor_enter()
        require(self.selected(self.workspace('old'))==self.d['staged'],'前驱确认后选中的旧块已改变。')
        return True

    def find_copy(self):
        rgb=self.photo()
        original=self.verify_template(rgb)
        new=unique_target(rgb,self.opts,self.workspace('new'),self.io)
        require(original['rect']==self.templateBox and new['rect']!=self.templateBox,'原件与副本位置冲突。')
        name=block_identity.temporary_name(rgb,new,self.tplname)
        require(name not in (self.tplname,self.item['block']),'模板副本身份有歧义。')
        copy=dict(box=new['rect'],name=name)
        moves=[r for r in self.d.get('plan',[]) if r['action']=='move']
        if moves:
            # Bind to the actual copy (including grid snap), never to the template.
            copy['points']={r['name']:self.copy_pin(new,r['side'],r['target'])['point'] for r in moves}
        return copy

    def copy(self):
        rgb=self.photo()
        self.verify_template(rgb)
        self.blank('new',rgb)
        self.guard()
        self.drag(self.point(block_point(self.templateBox,self.opts)),self.point(self.landing('new')),ctrl=True)
        result=self.find_copy()
        self.fresh_copy=True
        return result

    def verify_pair(self):
        self.verify_template(self.photo())
        self.verify_old(self.d['staged'])

    def read_copy(self,names=None,rgb=None):
        copy=self.d['copy']
        if rgb is None:
            rgb=self.photo()
        found=unique_target(rgb,self.opts,zone(copy['box'],6,rgb),self.io)
        require(found['rect']==copy['box'] and found['rect']!=self.templateBox,'副本位置或身份不符。')
        return block_identity.copy_label(rgb,found,names or [copy['name']])

    def check_fields(self,original):
        copy=self.d['copy']
        require(copy['name']!=self.tplname and original['name']!=self.tplname
                and copy['name']!=original['name'],'副本身份异常，禁止删除。')
        require(original['name']==self.item['block'] and 0<len(original['name'])<=16,
                '实例名不可恢复，保留旧块。')
        require(original['comment']==self.item.get('comment','') and
                len(original['comment'].encode('utf-16-le'))//2<=32767,'注释不符或过长，保留旧块。')
        self.read_copy()

    @staticmethod
    def copy_pin(dest,side,name):
        return one((p for p in dest['pins'] if p['side']==side and p['name'].casefold()==name.casefold()),
                   '副本管脚不存在或不唯一 · '+name)

    def destination(self,rgb,op):
        dest=unique_target(rgb,self.opts,zone(self.d['copy']['box'],6,rgb),self.io)
        require(dest['rect']==self.d['copy']['box'],'副本坐标变化。')
        side=one((p['side'] for p in self.d['plan'] if p['name']==op.source),'源方向无效。')
        block_identity.copy_label(rgb,dest,[self.d['copy']['name']])
        return self.copy_pin(dest,side,op.path[0])

    def wire_state(self,op):
        # No selection clicks here, even if the old block has turned grey.
        # Each check uses one fresh screenshot and the verified plan for this item.
        self.ends=None
        rgb=self.photo()
        box=self.d['staged']
        x,y,w,h=box
        frame=one(target.frames(rgb,zone(box,6,rgb)),'暂存旧块外框不可见或不唯一。')
        require(frame[0]==(x-1,y-1,w+2,h+2),'暂存旧块位置变化，已停止转接。')
        blue=bool((rgb[y:y+14,x:x+59,0]<60).mean()>.65)
        block_identity.verify_old(rgb,box,self.item,self.d['original'],blue=blue)
        src=one((p for p in self.d['plan'] if p['name']==op.source and p['action']=='move'
                 and p['target']==op.path[0]),'未确认原管脚映射。')
        source_on=pins.planned_connection(rgb,box,src,cfc.templates(self.io),self.opts)
        dest=self.destination(rgb,op)
        goal=self.d['copy'].get('points',{}).get(op.source)
        require(goal is not None and goal==dest['point'],'副本管脚落点变化 · '+op.path[0])
        target_on=connection(rgb,dest,self.opts)
        if source_on and not target_on:
            self.ends=(op,src['sourcePoint'],goal)
        return source_on,target_on

    def transfer(self,op):
        require(self.ends and self.ends[0]==op,'待转接管脚未核实。')
        _,start,end=self.ends
        self.ends=None
        self.drag(self.point(start),self.point(end))

    def constant(self,op,write=False):
        final=self.d.get('returned')
        if final:
            require(not write,'归位后禁止写入仿真值。')
            dest=one((r for r in self.d['plan'] if r['name']==op.source),'原管脚位置缺失。')
            origin=self.templateBox
            x=final[0]
            y=round(final[1]+(dest['targetPoint'][1]-origin[1])*final[3]/origin[3])
            require(inside(self.left,(x+8,y)),'归位后管脚超出绘图范围。')
        else:
            # Verify the copy's frame and pin here, then its exact instance
            # again in the Value dialog before any write.
            dest=self.destination(self.photo(),op)
            x,y=dest['point']
        self.click(self.point([x+8,y]),double=True)
        parent=self.popup(r'^Select Structure Element$')
        nodes=bridge(parent,'tree')['nodes']
        require(len([n for n in nodes if '[STRUCT]' in n['name'].upper()])==1 and
                any(re.match(re.escape(op.path[0])+r'\s*\[STRUCT\]',n['name'],re.I) for n in nodes),'结构体父项不符。')
        node=one((n for n in nodes if re.match(r"Value\s*\[BOOL\]",n['name'],re.I)),'缺少唯一的 Value [BOOL]。')
        require(len(node['box'])==4,'Value 不可见。')
        self.click(center(node['box']),parent,double=True)
        h=self.popup(r'^Properties\s*-\s*Input/Output')
        texts={value(k).strip() for k in listing(h) if cls(k)=='Static'}
        expected=self.item['block'] if final else self.d['copy']['name']
        require(TYPES[self.io]+'.'+expected in texts and
                any(re.fullmatch(r'Value\s*-\s*IN\s*\(BOOL\)',s,re.I) for s in texts),'副本或输入类型不匹配。')
        control=self.field(h,'Value')
        raw=value(control)
        require(raw in ('0','1'),'Value 不是 BOOL 常量。')
        if write:
            self.set_value(h,control,op.value)
        self.button(h,{'ok','确定'} if write else {'cancel','取消'})
        self.guard(parent)
        self.button(parent,{'close','关闭'})
        self.guard()
        return raw

    def check_remaining(self,actions):
        rows,_=self.source()
        require({r['name'] for r in rows}=={r['name'] for r in self.d['plan']} and
                not any(r['connected'] for r in rows),'旧块管脚变化或仍存在待迁移连接。')
        require(self.d['original']['name']==self.item['block'],'原名不可恢复。')
        self.evidence('before-delete')

    def delete_old(self):
        box=self.d['staged']
        self.guard()
        require(send(U.GetParent(self.tpl),0x229)==self.tpl,'旧块所在的模板图纸未激活。')
        rgb=self.photo()
        check=self.verify_old(box,rgb)
        self.verify_template(rgb)
        self.read_copy(rgb=rgb)
        self.guard()
        require(send(U.GetParent(self.tpl),0x229)==self.tpl,'删除前活动图纸发生变化。')
        self.keys(0x2E)
        self.delete_yes(check)
        return self.confirm_removed()

    def confirm_removed(self):
        rgb=self.photo()
        x,y,w,h=self.d['staged']
        require((rgb[y:y+h,x:x+w].min(axis=2)>245).mean()>.94,'未确认旧块消失，不重复删除。')
        self.read_copy(rgb=rgb)
        return True

    def rename(self,recovering=False):
        require(self.d.get('deleted'),'未确认旧块删除，拒绝改名。')
        old,copy=self.d['original'],self.d['copy']
        require(copy['name']!=self.tplname and old['name']!=self.tplname,'新副本身份不明，禁止改名。')
        if recovering and self.read_copy([copy['name'],old['name']])==old['name']:
            require(self.d.get('fieldsVerified'),'名称已生效但缺少提交前的核对记录，请人工检查注释。')
        else:
            change={'name':old['name']}
            if old['desired'] is not None and old['desired']!=old.get('templateComment'):
                change['comment']=old['desired']
            actual=self.properties(copy['box'],self.template,TYPES[self.io],copy['name'],change)
            require(actual['name']==old['name'] and
                    (old['desired'] is None or actual['comment']==old['desired']),
                    'Name 或 Comment 提交前回读不符。')
            self.read_copy([old['name']])
            self.d['fieldsVerified']=True
        self.checked_rename=True
        return True

    def return_photo(self,trace,phase):
        old=self.d['original']['box']
        rgb=self.photo()
        tip=cfc_return.tooltip(rgb,old)
        # A direct window capture can omit a popup still visible to the operator.
        # Move the pointer clear after the drop even in that case.
        if phase=='drop' or tip:
            point=cfc_return.park_point(rgb,self.left,old)
            entry=dict(phase=phase,tooltip=tip,park=point)
            trace.setdefault('hoverChecks',[]).append(entry)
            self.move(self.point(point))
            for i in range(10):
                self.wait(.1)
                rgb=self.photo()
                entry['samples']=i+1
                if cfc_return.tooltip(rgb,old) is None:
                    break
            else:
                raise Review('原位上方的 CFC 提示框仍然可见，请移开鼠标后点继续。不会再次拖动。')
        return rgb

    def check_returned(self):
        self.activate(self.chart)
        trace=self.observation.setdefault('trace',{})
        trace['stage']='归位核对'
        rgb=self.return_photo(trace,'drop')
        box=cfc_return.locate(rgb,self.left,self.d,trace)
        old=self.d['original']
        if tuple(box) not in cfc.blue_regions(rgb,self.opts):
            self.click(self.point(block_point(box)))
            rgb=self.return_photo(trace,'selection')
        actual=self.selected(self.left,rgb)
        require(max(abs(a-b) for a,b in zip(actual,box))<=3,'归位块选中位置变化，请核对新块。')
        require(self.d.get('renamed') and self.d.get('fieldsVerified'),
                '缺少名称、注释提交记录，无法完成归位核对。')
        cx,cy,cw,ch=self.d['copy']['box']
        require((rgb[cy:cy+ch,cx:cx+cw].min(axis=2)>245).mean()>.94,
                '右侧副本仍在，请检查实际归位结果，禁止重复拖动。')
        self.checked_return=actual
        self.job.log('归位已核实 · '+self.item['block']+' · 偏移 '+str(trace['offset']),position=actual,
                     offset=trace['offset'])
        return actual

    def check_timing(self,rgb,box):
        # Only after the renamed copy has been positively identified. The
        # same frame is used for its identity, timing and origin-free checks.
        old=self.d.get('oldTiming',{})
        new=timing.read(rgb,box)
        result=timing.compare(old,new,self.d.get('timingCheck'))
        self.observation['trace']['timingCheck']=result
        self.d['timingCheck']=result
        values='旧块 '+timing.describe(old)+' → 新块 '+timing.describe(new)
        if result['state']=='mismatch':
            pending='、'.join('OB' if key=='ob' else '组号/位置' for key in result['conflicts'])
            message='时序不一致 · '+values+'。尚未归位，请核对 '+pending+' 后继续。'
            # The pointer has not moved. Persist the conflict without consuming
            # a drag attempt or scheduling a second delete on Continue.
            self.job.save('新块仍在工作区，已保存时序复核断点。',uncertain='',timingCheck=result)
            self.job.log(message,timingCheck=result)
            raise Review(message)
        if result['state']=='warning':
            reason=new.get('reason') or old.get('reason') or '缺少旧块时序记录'
            self.job.log('警告 · 时序未完全读出 · '+values+' · '+reason+'，继续归位',timingCheck=result)
        else:
            self.job.log('时序一致 · '+values,timingCheck=result)

    def return_block(self):
        require(all(self.d.get(k) for k in ('deleted','renamed','fieldsVerified')),
                '缺少删除或改名核验记录，禁止归位。')
        box=self.d['copy']['box']
        old=self.d['original']['box']
        source=block_point(box,self.opts)
        destination=placement.return_point(old,self.opts)
        attempt=self.d.get('returnAttempts',0)+1
        require(attempt<=2,'请人工检查新块后继续，不再重复拖动。')
        motion=dict(attempt=attempt,sourceLocal=source,targetLocal=destination)
        self.observation={'trace':dict(stage='归位前核对',motion=motion)}
        rgb=self.photo()
        require(target.inside(box,self.right) and box!=self.templateBox and
                cfc_return.origin_free(rgb,self.left,old),
                '原位被占用或右侧副本位置不符，未拖动。')
        self.read_copy([self.item['block']],rgb=rgb)
        self.check_timing(rgb,box)
        self.job.save('已核实归位起点和原位置 · '+self.item['block'],
                      returnAttempts=attempt,uncertain='returned')
        self.observation['trace']['stage']='跨图纸归位'
        self.drag_return(self.point(source),self.point(destination),motion)
        self.job.log('已到达归位目标并松开左键，核对实际块框。',motion=motion)
        return self.check_returned()

    def verify_final(self,actions):
        if self.checked_return is None or self.checked_return!=self.d.get('returned'):
            self.d['returned']=self.check_returned()
        for op in actions:
            if op.method=='constant':
                require(self.constant(op)==op.value,'归位后仿真 Value 不一致。')
        self.job.log('已核对归位及仿真设置，仍需人工核对相邻块和远端。')
