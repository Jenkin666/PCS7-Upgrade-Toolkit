"""Independent chart/partition workflow. Re-plan after each verified drop."""
from functools import lru_cache
import cv2
import numpy as np
from PIL import Image
from . import planner as plan, cfc
from .operations import require,Review
from .windows import cls,listing,rect,U,send,one

@lru_cache(1)
def icons():
    return [np.array(Image.open(cfc.ASSETS/('overview'+str(i)+'.png')).convert('L')) for i in range(2)]

def overview_button(rgb):
    gray=cv2.cvtColor(rgb[:140],cv2.COLOR_RGB2GRAY)
    score=None
    for tile in icons():
        m=cv2.matchTemplate(gray,tile,cv2.TM_CCOEFF_NORMED)
        score=m if score is None else np.maximum(score,m)
    candidates=np.argwhere(score>.95)
    require(len(candidates)>0 and np.ptp(candidates,axis=0).max()<=4,'未找到唯一概览按钮，请切换到 Overview。')
    _,_,_,(x,y)=cv2.minMaxLoc(score)
    return x+12,y+12

def config(options):
    return dict(cfc.CONFIG,header_offset=[8,5],min_block=[options['minW'],options['minH']],
            max_block=[options['maxW'],options['maxH']],overview_line_tolerance=options['tolerance'],
            overview_line_coverage=options['coverage'],ignore_outside_tall_ratio=options['ignoreTall'],
            blue_fraction=options['blueFraction'],layout_gap=options['gap'],anomaly_gap=options['anomalyGap'],
            wall_gap=8,wall_gap_y=6,anomaly_wall_gap=8,landing_tolerance=10)

def first_move(held,cell,cfg,sheet,before,attempt,needed):
    blocks=plan.parse_drag_view(held,cell,cfg,pre_rgb=before,sheet=sheet)
    selected=[i for i,b in enumerate(blocks) if b['kind']=='selected' and b.get('has_dashed')]
    if len(selected)!=1 or len(blocks)<needed:
        return None
    sel=selected[0]
    obstacles=plan.detect_below_sheet_tail_obstacles(held,sheet,blocks,cfg['cells'],cfg)
    targets,level,gap=plan.plan_sheet_global_layout(blocks,cell,cfg,must_move_indices={sel},
                                round_num=attempt,extra_obstacles=obstacles)
    require(targets is not None,'没有可用空间，请人工处理后复核。')
    moves=plan.schedule_safe_moves(blocks,targets,cell)
    require(moves,'无法规划安全的移动顺序。')
    move=moves[0]
    original=blocks[move['index']]['body']
    delta=[int(move['to'][i]-move['from'][i]) for i in (0,1)]
    return dict(delta=delta,held=sel==move['index'],box=list(map(int,original)),level=level)

class Layout:
    def strip(self):
        h=self.chart if 'tpl' not in self.live else self.tpl
        rgb=self.photo()
        regions=[]
        for control in listing(h):
            if not cls(control).startswith(('Afx:','SysTabControl32')):
                continue
            r=self.local(rect(control))
            if 12<=r[3]-r[1]<=32 and r[1]>self.local(rect(h))[3]-145:
                centers,more,arrow=plan.detect_partition_tabs(rgb,r)
                if centers:
                    regions.append((centers,more,arrow))
        return one(regions,'无法识别分区栏，请展开底部所有分区标签。')

    def switch_partition(self,part):
        if self.page()[0]==part:
            return
        centers,_,_=self.strip()
        i=ord(part)-65
        require(0<=i<len(centers),'请展开分区栏并切换至 '+part)
        self.click(self.point(centers[i]))
        require(self.page()[0]==part,'分区与预期不符，请手动切换到 '+part)

    def layout(self,item):
        job=self.job
        job.step('定位布局回路 '+item['chart'])
        self.open_item(item)
        self.activate(self.chart)
        if not U.IsZoomed(self.chart):
            send(U.GetParent(self.chart),0x225,self.chart)
            self.wait()
        self.fixed=self.geometry()
        part=item['part']
        if not job.data.get('scope'):
            if part=='ALL':
                centers,_,_=self.strip()
                # Read the status bar after selecting each visible tab. Never infer a
                # partition from its horizontal position alone.
                scope=[]
                for pos in centers:
                    self.click(self.point(pos))
                    scope.append(self.page()[0])
                require(scope==[chr(65+i) for i in range(len(scope))],'分区未完整展开，请从 A 开始显示全部标签。')
                # Right arrow must be disabled. Check ink in the central glyph, not its bevel.
                _,_,(ax,ay)=self.strip()
                require(self.photo()[ay-3:ay+4,ax-2:ax+3].min()>95,'存在未展开的分区，请拉宽标签栏后重试。')
            else:
                scope=[self.page()[0] if part=='CURRENT' else part]
            job.save('已核对分区范围',scope=scope,partitions={})
        for letter in job.data['scope']:
            if letter in job.data['partitions']:
                continue
            self.switch_partition(letter)
            job.step(letter+' 分区 · 核对六格概览')
            if self.page()[1]!='overview':
                self.click(self.point(overview_button(self.photo())))
                require(self.page()==(letter,'overview'),'请切换到六格概览。')
            result=self.process_partition(letter)
            job.save(letter+' 分区已核对',partitions={**job.data['partitions'],letter:result})
        self.finish()

    def process_partition(self,part):
        cfg=config(self.opts)
        job=self.job
        rgb=self.photo()
        cfg['cells']=require(plan.locate_grid(rgb,cfg),'未识别完整六格，禁止拖动。')
        self.overlay.avoid=[self.point(r[:2])+self.point(r[2:]) for r in cfg['cells'].values()]
        job.step(part+' 分区 · 检测重叠与越界')
        self.evidence(part+'-before')
        count=job.data.get('moveCounts',{}).get(part,0)
        while True:
            rgb=self.photo()
            require(plan.is_overview(rgb,cfg),'概览位置变化，已取消拖动。')
            blocks=plan.detect(rgb,cfg)
            alerts=[b for b in blocks if b['reasons']]
            if self.spec['mode']=='detect':
                job.log(f'{part} 分区 · 检出 {len(alerts)} 项候选，未移动。')
                return dict(candidates=alerts,moves=0)
            if plan.has_selection_highlight(rgb,cfg):
                blank=require(plan.find_blank_point_in_cells(rgb,cfg),'找不到可取消选择的空白区。')
                self.click(self.point(blank))
                rgb=self.photo()
                require(not plan.has_selection_highlight(rgb,cfg),'无法排除选中高亮，已暂停。')
                blocks=plan.detect(rgb,cfg)
                alerts=[b for b in blocks if b['reasons']]
            if not alerts:
                self.evidence(part+'-after')
                return dict(candidates=[],moves=count)
            require(count<self.opts['moveLimit'],'达到分区移动上限，请人工复核。')
            require(self.page()==(part,'overview'),'活动分区已变化。')
            candidate=alerts[0]
            sheet=candidate['sheet']
            cell=cfg['cells'][sheet]
            needed=sum(b['sheet']==sheet for b in blocks)
            moved=False
            for i in range(self.opts['retries']+1):
                job.step(f'{part} / Sheet {sheet} · 第 {count+1} 轮 · 轮廓识别 {i+1}')
                grab=plan.pick_header_point(rgb,candidate,cfg,mode=('body_center','header_center','header_left')[i%3])
                try:
                    self.press(self.point(grab))
                    self.wait(self.opts['hold']/1000)
                    move=first_move(self.photo(),cell,cfg,sheet,rgb,count+1,needed)
                    if not move:
                        continue
                    if not move['held']:
                        # A neighbour must move first. Re-measure its footprint before moving it.
                        self.release()
                        self.wait(.55)
                        b=move['box']
                        grab=((b[0]+b[2])//2,(b[1]+b[3])//2)
                        self.press(self.point(grab))
                        self.wait(self.opts['hold']/1000)
                        view=plan.parse_drag_view(self.photo(),cell,cfg,pre_rgb=rgb,sheet=sheet)
                        selected=one((v for v in view if v['kind']=='selected' and v.get('has_dashed')),
                                     '未能核对需让位的相邻块。')
                        require(max(abs(a-b) for a,b in zip(selected['body'],move['box']))<=4,'相邻块轮廓不匹配。')
                    dx,dy=move['delta']
                    job.before(f'{part} / Sheet {sheet} · 移动 ({dx:+d}, {dy:+d})')
                    self.drag(self.point(grab),self.point([grab[0]+dx,grab[1]+dy]),held=True)
                    x,y,r,b=move['box']
                    status,_=plan.locate_dropped_selection(self.photo(),(r-x,b-y),(x+dx,y+dy),(x,y),cfg)
                    require(status=='landed','落点未核实，禁止继续移动，请复核现场。')
                    count+=1
                    job.save(f'{part} / Sheet {sheet} · 落点已核对',lastMove=[part,sheet,dx,dy],moveCounts={**job.data.get('moveCounts',{}),part:count})
                    moved=True
                    break
                finally:
                    self.release()
                    self.wait(.20)
            require(moved,'没有获得可信的拖动轮廓，请先人工复核。')
