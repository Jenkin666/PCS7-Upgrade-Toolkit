"""Bind tasks to exact live list rows and MDI children, not row numbers."""
import re
import time
from . import windows as win
from .windows import U,one,charts,title,rect,cls,send,value,bridge,listing,pid
from .operations import require,Review
from .block import Replacement
from .layout import Layout
from .sequence import Sequence
from .search import Search,identity,match_reference,reference_windows
from .reference import caption_context

def chart_name(s):
    return re.sub(r'^CFC\s*[-–]\s*','',s).strip('[] ').split(' -- ',1)[0].strip()

def contains(text,key):
    return bool(re.search(r'(?<![\w])'+re.escape(key)+r'(?![\w])',text,re.I))

def context(spec,description):
    return all(contains(description,spec[k]) for k in ('project','cpu'))

def template_context(spec,label):
    ctx=caption_context(label)
    return bool(ctx and all(ctx[k].casefold()==spec[k].casefold() for k in ('project','cpu')))

def path_matches(label,chart):
    parts=chart.split('\\')
    if chart_name(label)!=parts[-1]:
        return False
    if len(parts)>1:
        folder='\\'.join(p for p in parts[:-1] if p)
        return ('\\'+folder+'\\').lower() in ('\\'+label.replace(' -- ','\\')+'\\').lower()
    return True

def table_index(table,tool):
    if table['count']!=len(table['rows']):
        return {}
    headers=[re.sub(r'[\s_./-]','',s.casefold()) for s in table['headers']]
    def column(names,default):
        indices=[i for i,name in enumerate(headers) if name in names]
        return indices[0] if len(indices)==1 else default if not headers else None
    if tool=='block':
        fields=[column(('chart','chartname','回路','图表'),2),column(('block','blockname','块','块名'),3),
                column(('blocktype','type','块类型','类型'),0)]
    else:
        fields=[column(('objectname','对象名称','名称','name'),0)]
    if None in fields:
        return {}
    result={}
    for row in table['rows']:
        cells=row.split('\t')
        if len(cells)<=max(fields):
            continue
        key=tuple(cells[i].strip() for i in fields)
        result[key]=None if key in result else row
    return result

def key(item):
    return (item['chart'],item['block'],'CH_'+item['io']) if 'io' in item else (item['chart'],)

def match_table(spec,table):
    if spec['tool']=='layout':
        tree=table['tree']
        return bool(tree and tree[-1].casefold() in ('charts','图表') and tree[0]==spec['project'] and spec['cpu'] in tree[1:-1])
    return context(spec,table['title'])

def preflight(spec,todo,reopening=False):
    win.dpi()
    try:
        layout=spec['tool']=='layout'
        h=one(win.windows(),'请打开且仅保留一个可见 CFC 主窗口。')
        require(not U.IsIconic(h) or spec['opts']['autoFocus'],'请先还原 CFC 主窗口。')
        md=charts(h)
        live=dict(h=h,pid=pid(h),title=title(h),existing=list(md))
        if not layout:
            template=spec['opts']['template'].strip()
            tpl=one((k for k,n in md.items() if chart_name(n)==template),'请打开唯一的模板回路 '+template)
            require(template_context(spec,md[tpl]),'模板标题中的工程、CPU 与输入不符或不可读。')
            live['tpl']=tpl
            require(len(md)<=2,'请保留模板和至多一个目标回路，以便核对并排工作区。')
        if spec['source']=='current':
            require(len(todo)==1,'当前窗口只支持一个对象。批量请使用现场清单。')
            item=spec['items'][todo[0]]
            label=one((s for s in md.values() if path_matches(s,item['chart'])),'未找到当前唯一的目标回路，请核对完整名称。')
            description=label if layout else label+' '+md[live['tpl']]
            if layout and not context(spec,label) and contains(label,spec['cpu']):
                candidates=[table for source in win.sources(True) for table in bridge(source,'list')['lists']
                            if match_table(spec,table) and table_index(table,'layout').get(key(item))]
                one(candidates,'回路标题缺少工程名，请同时在 SIMATIC Manager 选中对应 CPU 的 Charts。')
            else:
                require(context(spec,description),'当前工程、CPU 无法核实，请使用已选中 Charts 的现场清单。')
            if layout:
                require(len(md)==1,'当前分区模式请只保留目标回路。')
        else:
            other={k:v for k,v in md.items() if k!=live.get('tpl')}
            if other:
                require(reopening and len(other)==1 and path_matches(next(iter(other.values())),spec['items'][todo[0]]['chart']),
                        '清单模式请只保留 01 模板或 04 空白主窗口。断点恢复时可同时保留对应中断图纸。')
                live['reopened']=next(iter(other))
            pending=todo[1:] if other else todo
            if not pending:
                return live
            if not layout:
                live.update(identity(match_reference(spec)))
                live['title']=live['listTitle']
                return live
            matches=[]
            for source in win.sources(layout):
                for table in bridge(source,'list')['lists']:
                    if not match_table(spec,table):
                        continue
                    mapping=table_index(table,spec['tool'])
                    if all(mapping.get(key(spec['items'][i])) for i in pending):
                        matches.append(dict(listH=source,listPid=pid(source),listTitle=title(source),
                            index=table['index'],tree='\\'.join(table['tree']),rows=mapping))
            live.update(one(matches,'无法将每项唯一绑定到当前工程与 CPU 的完整列表。请检查表头、路径、重复项和可见范围。'))
            live['title']=live['listTitle']
        return live
    except Review as error:
        raise ValueError(str(error)) from error

def probe_window(probe,spec):
    win.dpi()
    try:
        if probe in ('find','row','open','walk'):
            source=match_reference(spec)
        elif probe=='listFocus':
            source=one(reference_windows(),'请只打开一个 Display Chart Reference Data → Block Types。')
        else:
            source=None
        if probe in ('listFocus','find','row','walk'):
            return dict(h=source,pid=pid(source),title=title(source),existing=[],**identity(source))
        h=one(win.windows(),'请打开唯一的 CFC 主窗口。')
        md=charts(h)
        live=dict(h=h,pid=pid(h),title=title(h),existing=list(md))
        if probe=='open':
            live.update(identity(source))
            require(all(chart_name(n)==spec['opts']['template'].strip() for n in md.values()),
                    '回路打开测试请先关闭目标图纸，只保留模板或空白 CFC 主窗口。')
            if md:
                tpl=one(md,'模板不唯一。')
                require(template_context(spec,md[tpl]),'模板与清单上下文不符。')
                live['tpl']=tpl
        if probe=='template':
            tpl=one((k for k,n in md.items() if chart_name(n)==spec['opts']['template'].strip()),'请打开唯一的 Template Chart。')
            live['tpl']=tpl
        return live
    except Review as error:
        raise ValueError(str(error)) from error


class Desktop(Sequence,Search,Replacement,Layout,win.Transport):
    def next_index(self,pending):
        if not self.spec.get('probe') or self.spec['probe']=='stage':
            require(not (set(charts(self.h))-{self.live.get('tpl')}),
                    '请先关闭已核实完成的图纸，只保留模板。')
        return super().next_index(pending)

    def test_only(self,kind,item):
        if kind in ('cfcFocus','listFocus'):
            self.focus(self.h)
            return '窗口切换成功 · '+title(self.h)
        if kind=='walk':
            return self.walk()
        if self.spec.get('sequential') and kind in ('row','open','stage'):
            item=self.spec['items'][self.next_index(set(range(len(self.spec['items']))))]
        if kind=='stage':
            from .operations import stage_old
            require(self.spec['mode']=='stage' and self.spec.get('probe')=='stage','请重新确认试拖范围。')
            stage_old(self,item,self.job,self.opts)
            self.evidence('trial-staged')
            box=self.job.data['staged']
            return (f"试拖完成 · {item['block']} 已停在暂存区 ({box[0]}, {box[1]})。"
                    '未复制、接线或删除。请还原试验副本后再正式执行。')
        if kind in ('find','row'):
            self.reference_point(item,search=kind=='find')
            return '高亮行核对通过 · '+item['block']+'，未双击'
        if kind=='open':
            self.open_item(item)
            return '回路标题与路径已核对 · '+item['chart']+'，请在 CFC 核对选中块'
        require(kind=='template','未知测试。')
        self.focus(self.h)
        self.tpl=self.live['tpl']
        self.activate(self.tpl)
        io=item['io']
        require(self.page()==(self.opts['part'+io],str(self.opts['sheet'+io])),'请先手动切换到配置的 Partition / Sheet。')
        from .block import read_template,TYPES
        template=read_template(self.photo(),self.opts,self.local(rect(self.tpl,True)),io)
        return '截图核对通过 · '+template['name']+' / '+TYPES[io]+'，未打开属性'

    def open_item(self,item):
        self.fixed=None
        self.row_verified=False
        h=self.h
        require(pid(h)==self.live['pid'],'CFC 已重新启动，请重新预检。')
        found=[k for k,n in charts(h).items() if path_matches(n,item['chart'])]
        if not found:
            require(not (set(charts(h))-{self.live.get('tpl')}),'请先关闭已核实完成的图纸，保留模板或空白主窗口。')
        if not found and self.spec['source']=='list':
            require('listH' in self.live,'中断的图纸未打开，请手动恢复该回路。')
            source=self.live['listH']
            if self.spec['tool']=='block':
                p=self.reference_point(item,search=False)
            else:
                self.focus(source)
                self.job.step('按完整对象名称定位 '+item['chart'])
                p=bridge(source,'locate',self.live['index'],self.live['rows'][key(item)],self.live['tree'])['point']
            self.click(p,source,double=True)
            if self.spec.get('sequential'):
                self.job.log('已双击 Block type · '+item['chart']+' / '+item['block'],
                             action='双击',chart=item['chart'],block=item['block'],csvRow=item.get('row'),
                             blockType='CH_'+item['io'],taskIndex=self.job.index)
            self.observation={}
            for _ in range(40):
                found=[k for k,n in charts(h).items() if path_matches(n,item['chart'])]
                if found and U.GetForegroundWindow()==h:
                    break
                self.wait(.2)
        self.chart=one(found,'目标没有打开，回路名称、路径不符或不唯一。请手动定位并复核。')
        self.focus(h)
        require(pid(h)==self.live['pid'] and self.chart in charts(h) and path_matches(title(self.chart),item['chart']),
                '目标图纸或 CFC 实例已变化。')
        label=title(self.chart)
        require(contains(label,self.spec['project']) or contains(label,self.spec['cpu']),'目标回路标题与工程或 CPU 不符。')
        require(set(charts(h))=={self.chart}|({self.live['tpl']} if 'tpl' in self.live else set()),'存在其他图纸，停止以保护用户窗口。')

    def activate(self,child):
        self.guard()
        mdi=U.GetParent(child)
        require(cls(mdi).lower()=='mdiclient','目标不是 CFC 图纸。')
        if send(mdi,0x229)!=child:
            send(mdi,0x222,child)
            self.wait(.14)
        self.guard()
        require(send(mdi,0x229)==child,'子窗口没有激活。')

    def page(self):
        self.guard()
        texts=bridge(self.h,'status')['texts']
        matches=set()
        for text in texts:
            m=re.fullmatch(r'\s*([A-Z])\s*[/／]\s*(?:Sheet\s*)?([1-6]|Overview)\s*',text,re.I)
            if m:
                matches.add((m[1].upper(),m[2].lower()))
        return one(matches,'无法从 CFC 状态栏核实分区和 Sheet，请检查状态栏。')

    def change_sheet(self,part,sheet):
        actual=self.page()
        if actual==(part,str(sheet)):
            return
        why=f'请手动切换模板到 {part} / Sheet {sheet}，核对后继续。'
        require(self.opts['autoSheet'],why)
        if actual[0]!=part:
            self.switch_partition(part)
        combos=[k for k in listing(self.h) if cls(k)=='ComboBox' and U.IsWindowEnabled(k)
                and rect(k)[1]<rect(self.h)[1]+160 and value(k).strip() in ('*','1','2','3','4','5','6')]
        combo=one(combos,why)
        self.guard()
        # Select a visible numbered item using only the verified toolbar combo.
        # Select a verified entry and notify the toolbar, never type an unchecked Enter.
        n=send(combo,0x146)
        require(6<=n<=10,why)
        import ctypes
        choices=[]
        for i in range(n):
            size=send(combo,0x149,i)
            require(size<=20,why)
            text=ctypes.create_unicode_buffer(size+1)
            send(combo,0x148,i,ctypes.addressof(text))
            if text.value.strip()==str(sheet):
                choices.append(i)
        index=one(choices,why)
        self.guard()
        require(send(combo,0x14e,index)==index,why)
        self.guard()
        send(U.GetParent(combo),0x111,(U.GetDlgCtrlID(combo)&0xffff)|(1<<16),combo)
        self.wait()
        require(self.page()==(part,str(sheet)),why)

    def closed_after_verify(self,item):
        # A pause may arrive after WM_CLOSE but before the completion record.
        # Never reopen such a chart through its now stale Block Types entry.
        require(self.spec['tool']=='block' and self.spec['source']=='list'
                and self.job.data.get('returned') and self.job.data.get('renamed')
                and self.job.data.get('deleted'),'关窗断点不完整，请核对原批次。')
        self.fixed=None
        self.focus(self.h)
        md=charts(self.h)
        if any(path_matches(label,item['chart']) for label in md.values()):
            return False
        tpl=self.live['tpl']
        require(set(md)=={tpl} and chart_name(md[tpl])==self.opts['template'].strip()
                and template_context(self.spec,md[tpl]),'关闭后模板或工程不符，请检查现场。')
        self.job.log('已核实上次已关闭目标回路 · '+item['chart'])
        return True

    def close_verified_chart(self):
        item=self.spec['items'][self.job.index]
        self.activate(self.chart)
        md=charts(self.h)
        require(set(md)=={self.chart,self.tpl} and self.chart!=self.tpl
                and path_matches(md[self.chart],item['chart'])
                and chart_name(md[self.tpl])==self.template and template_context(self.spec,md[self.tpl]),
                '关闭前目标回路或模板发生变化，未发送关闭命令。')
        self.job.save('已完成归位核对，正在关闭 '+item['chart'],closing=True)
        self.guard()
        self.fixed=None
        send(self.chart,0x10)
        for _ in range(25):
            self.wait(.08)
            self.guard()
            md=charts(self.h)
            if self.chart not in md:
                require(set(md)=={self.tpl} and chart_name(md[self.tpl])==self.template
                        and template_context(self.spec,md[self.tpl]),'目标回路关闭后无法确认模板。')
                self.job.log('已关闭目标回路 · '+item['chart']+' / '+item['block'])
                return
        raise Review('目标回路未关闭。请检查 CFC 提示后继续，已完成的替换不会重做。')

    def finish(self):
        self.evidence('after')
        if self.spec['tool']=='block' and self.spec['source']=='list':
            self.close_verified_chart()
            return
        if self.chart==self.live.get('reopened') and self.job.completed+1<len(self.spec['items']):
            self.job.log('保留恢复时已打开的图纸。下一项开始前请手动关闭该图纸。')
        if self.chart not in self.live['existing']:
            self.activate(self.chart)
            require(path_matches(title(self.chart),self.spec['items'][self.job.index]['chart']),'关闭前回路名称已变。')
            self.fixed=None
            self.guard()
            send(self.chart,0x10)
            self.wait()
            require(self.chart not in charts(self.h),'回路未关闭，请核对提示框。')
        self.fixed=None
