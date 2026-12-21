"""Shared parameter catalogue, validation and portable, local-only preferences."""
from base64 import b64decode
from pathlib import Path
from hashlib import sha256
import json
import math
import os
import re
import tempfile

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
VERSION = '1.0.12'
PROFILE = json.loads((ASSETS/'mapping.json').read_text(encoding='utf-8'))
INPUTS = {'DI': ['VALUE','VALUE_QC','Q_LAST','SIM_ON','SIM_I','LAST_ON','SUBS_ON','SUBS_I'],
          'DO': ['I','SIM_ON','SIM_I']}
PINS = {'DI':INPUTS['DI']+['QBAD','QSIM','QSUBS','QLAST','Q','QUALITY'],
        'DO':INPUTS['DO']+['QBAD','QSIM','VALUE','QUALITY','QMOD_ERR']}
PAIRS = '\n'.join(f'INP{i}_{j}=TAG{i}_{j}' for j in (1,2) for i in range(1,5))
TOOLS = {
    'block': ['01','CFC 块替换','定位回路，核对 DI / DO 模板与接线，在离线工程副本中执行替换。'],
    'tag': ['02','INP → TAG','按校验列配对 INP 与 TAG，预览后生成新的 Excel 副本。'],
    'layout': ['04','CFC 布局修复','独立选择回路和分区，检测重叠与越界，核对移动结果。'],
    'sync': ['03','16BO 管脚同步','对照旧表和新表，按层级、回路、块名和管脚匹配 VP_DUMMY_16BO。']
}


def field(label, default, hint='', bounds=None, choices=None):
    return {'label':label,'default':default,'hint':hint,'bounds':bounds,'choices':choices}


DISPLAY = {
 'showHud':field('执行信息浮窗',True,'固定在 CFC 所在屏幕，取图与暂停时保持显示。'),
 'showBorder':field('操作状态边框',True,'运行时青绿，等待或暂停时橙黄。任务结束时关闭。'),
 'hudTransparency':field('浮窗透明度 · %',50,'数值越大越透明，0 为完全不透明。',[0,95,1]),
 'hudPosition':field('浮窗位置','BC','相对 CFC 所在屏幕的工作区，避开任务栏。',choices={
    'TL':'左上','TC':'顶部居中','TR':'右上','ML':'左侧居中','MC':'屏幕中央','MR':'右侧居中',
    'BL':'左下','BC':'底部居中','BR':'右下'}),
 'hudOffsetX':field('浮窗水平偏移 · px',0,'正数向右，负数向左，超出工作区自动收回。',[-9999,9999,1]),
 'hudOffsetY':field('浮窗垂直偏移 · px',0,'正数向下，负数向上。',[-9999,9999,1]),
}
MOUSE = {
 'moveMs':field('鼠标移动 · 毫秒',100,'到达点击或拖动起点的用时。0 为直接定位。',[0,2000,1]),
 'moveSettleMs':field('到达后等待 · 毫秒',40,'到位后等待，再核对窗口和按下鼠标。',[10,200,1]),
 'clickMs':field('点击按住 · 毫秒',35,'单击和双击中每一次按住左键的时长。',[10,150,1]),
 'doubleGapMs':field('双击间隔 · 毫秒',40,'第一次松开至第二次定位前的等待。',[10,200,1]),
 'dragMs':field('普通拖动 · 毫秒',450,'按住鼠标移动的用时，数值越大越慢。',[200,4000,1]),
 'dragStartMs':field('拖动前按住 · 毫秒',100,'按下左键到开始移动。',[20,1500,1]),
 'dragEndMs':field('落点停留 · 毫秒',80,'到达落点后再松开左键。',[20,1500,1]),
 'dragSteps':field('普通拖动步数',16,'同一段拖动的采样点数。',[8,100,1]),
 'settle':field('动作后等待 · 毫秒',350,'松开鼠标或键盘后，给 CFC 留出刷新时间。',[150,5000,1]),
}
RETURN_MOTION = {
 'returnApproachMs':field('移动到副本 · 毫秒',500,'准备归位时，先移动到副本块头。',[0,3000,1]),
 'returnHoldMs':field('归位前按住 · 毫秒',150,'按住新块到开始移动。',[20,2000,1]),
 'returnDragMs':field('跨图纸拖动 · 毫秒',600,'从右图移至左图的用时，数值越大越慢。',[200,5000,1]),
 'returnSteps':field('归位拖动步数',32,'默认分 32 步移动，步数越多，每一步距离越短。',[8,120,1]),
 'returnEndMs':field('原位置停留 · 毫秒',150,'到达原位置后，松开左键前的等待。',[20,2000,1]),
 'returnSettleMs':field('松开后等待 · 毫秒',600,'等待图纸刷新，再截图核对落位。',[150,5000,1]),
 'returnSwitchMs':field('跨图纸切换等待上限 · 毫秒',1500,'CFC 短暂未就绪时保持静止等待。最小化、弹窗或切到其他程序仍会停止。',[100,5000,1]),
}
HANDOVER = {
 'autoFocus':field('自动激活目标窗口',True,'关闭后由你切换。程序始终核验实际前台窗口。'),
 'startDelay':field('开始倒计时 · 秒',5,'只在开始批次和独立测试时倒计时。',[0,30,1]),
 'resumeDelay':field('网页继续 · 秒',3,'点击继续后等待。',[0,30,1]),
 'keyDelay':field('快捷键继续 · 秒',1,'Ctrl + Alt + F9 松开后等待。',[0,30,1]),
 'focusTimeout':field('等待前台窗口 · 秒',30,'倒计时结束仍未就绪时继续等待，超时暂停。',[3,120,1]),
 'chime':field('倒计时提示音',True,'剩余 3 秒起，每秒响一次。')
}
FIELDS = {
 'block':{
  '基本设置':{
   'io':field('Block type','AUTO','自动模式按输入与输出特征判断。',choices={'AUTO':'自动识别','DI':'仅 CH_DI','DO':'仅 CH_DO'}),
   'rowMethod':field('Block Types 高亮行核验','imageFirst','优先图像可跳过控件等待。发现字段冲突始终停止。',choices={'imageFirst':'优先图像识别','controlFirst':'优先控件读取','imageOnly':'仅图像识别'}),
   'template':field('Template Chart','00Template','读取窗口时用于识别模板子窗口。'),
   'targetCheck':field('核对新块',True,'从同一张截图中查找灰色或选中的目标块，检查类型和管脚。'),
   'sim':field('检查 SIM 常量迁移',True,'SIM_ON 为 1 时检查两个未接线的仿真值。'),
  },
  '浮窗与边框':DISPLAY,
  '鼠标与拖动':MOUSE,
  '新块归位时间':RETURN_MOTION,
  '窗口切换与倒计时':HANDOVER,
  '执行与模板定位':{
   'runMode':field('默认执行方式','first',choices={'single':'单块','first':'首块确认后批量','auto':'全自动'}),
   'findTimeout':field('Find 等待上限 · 秒',8,'等待查找框打开、关闭及返回列表。',[2,60,1]),
   'rememberProject':field('记住 Project 与 CPU / Station',True,'仅在本机保存已通过预检的工程与站名。每批仍重新核对。'),
   'autoSheet':field('自动选择模板 Sheet',True,'关闭后在需要换页时暂停，仍核对实际页和模板。'),
   **{key+io:spec for io,i in [('DI',1),('DO',2)] for key,spec in [
       ('name',field(io+' · Template Block','TPL_'+io,'仅查找原件，不改原模板名。')),
       ('part',field(io+' · Partition','A','填写一个大写字母 A 到 Z。')),
       ('sheet',field(io+' · Sheet',i,'模板所在图页。',[1,6,1]))]},
   'retries':field('单条接线额外重试',3,'仅在原线仍在且目标空闲时重试。',[0,3,1]),
  },
  '常用位置与偏移':{
   'oldX':field('旧块暂存 X · %',66,'按模板子窗口百分比优先找空白区，已框选时限于框内。',[5,95,1]),
   'oldY':field('旧块暂存 Y · %',16,'自动换算抓取偏移，在画面标定页查看落点预览。',[5,95,1]),
   'newX':field('新副本 X · %',66,'优先靠近该位置，自动避开图框和暂存旧块。',[5,95,1]),
   'newY':field('新副本 Y · %',52,'只在空白区复制模板。',[5,95,1]),
   'oldGrabX':field('旧块抓取 X · px',25,'相对左图旧块左上角，按两侧缩放换算落点。',[1,40,1]),
   'oldGrabY':field('旧块抓取 Y · px',5,'向下为正。',[1,16,1]),
   'selectDx':field('暂存后单击 X · px',1,'相对旧块释放点，向右为正。',[-80,80,1]),
   'selectDy':field('暂存后单击 Y · px',10,'相对释放点，向下为正。',[-40,60,1]),
   'copyGrabX':field('模板和副本抓取 X · px',12,'相对块框左上角。复制、改名和归位使用同一组偏移。',[2,60,1]),
   'copyGrabY':field('模板和副本抓取 Y · px',8,'请保持在块头内。',[2,16,1]),
   'returnDx':field('归位偏移 X · px',5,'相对旧块原左上角，向右为正。',[-15,15,1]),
   'returnDy':field('归位偏移 Y · px',0,'相对旧块原左上角，向下为正。',[-15,15,1])
  },
  'Comment 迁移':{
   'commentDI':field('CH_DI 默认 Block comment','Digital Input','仅完整匹配或空白时保留模板注释。'),
   'commentDO':field('CH_DO 默认 Block comment','Digital Output','留空时遇到非空注释将暂停核对。')
  },
  '管脚与连线':{
   'minScore':field('管脚匹配下限',0.9,'越高越严格。若丢失已知管脚，先检查截图缩放。',[0.7,1,0.01]),
   'margin':field('首选与次选最小分差',0.05,'相似管脚分数太接近时转人工复核。',[0.01,0.4,0.01]),
   'wireMin':field('最短连线 · px',25,'达到此长度或构成拐弯时判为已接线。',[10,160,1]),
   'wireScan':field('向外扫描距离 · px',80,'应大于或等于最短连线。',[20,300,1]),
   'wireGap':field('连线允许断点 · px',3,'允许的最大连续空白像素。',[0,8,1]),
   'bendMin':field('最小拐弯长度 · px',6,'垂直段达到该值时视为转弯。',[3,40,1]),
   'pinTolerance':field('管脚底色容差',10,'每个颜色通道与灰色 234 的最大偏差。',[1,20,1]),
   'constWidth':field('常量搜索宽度 · px',40,'未接线时读取短线左侧的 0 或 1。',[12,100,1]),
   'targetScore':field('新块名称匹配下限',0.9,'同时用于新块类型和新块管脚文字。',[0.8,1,0.01]),
  },
  '旧块选中区域':{
   'minArea':field('最小蓝色轮廓面积 · px²',500,'过滤工具栏小图标。',[100,50000,1]),
   'hueLow':field('蓝色色相下限',110,'OpenCV HSV 色相。',[0,179,1]),
   'hueHigh':field('蓝色色相上限',130,'上限不能低于下限。',[0,179,1]),
   'saturation':field('最低饱和度',200,'提高后减少浅色背景干扰。',[0,255,1]),
   'valueLow':field('最低亮度',140,'蓝色选中轮廓的亮度下限。',[0,255,1]),
   'valueHigh':field('最高亮度',180,'蓝色选中轮廓的亮度上限。',[0,255,1]),
  },
  'Block Types · 自定义列号':{
   'detectHeader':field('自动识别表头',True,'识别中英文回路名、块名、CPU 和类型列。'),
   'cpuCol':field('CPU / Station',1,'从 1 计数，没有此列填 0。',[0,128,1]),
   'chartCol':field('Chart',2,'未识别表头时按此列取值。',[1,128,1]),
   'blockCol':field('Block',3,'未识别表头时按此列取值。',[1,128,1]),
   'typeCol':field('Block type',0,'可选，0 表示没有类型列。',[0,128,1]),
   'startRow':field('起始数据行',1,'未识别表头时生效。',[1,10000,1]),
   'batch':field('默认选取条数',0,'0 表示全部，按筛选后的条目计算。',[0,10000,1]),
  }
 },
 'tag':{
  '表格与列':{
   'sheet':field('工作表','','留空使用活动表。'),
   'columns':field('校验、类型、内容列','B,F,L','按此顺序填写三个不同列的字母。'),
   'prefix':field('新增前缀','&','允许留空，禁止用 = 开头。'),
  },
  '保留规则':{
   'skip':field('INP 跳过字符','@','含该字符的源内容跳过，留空取消该规则。'),
   'protect':field('仅写入指定原值',True,'建议开启，避免改动已有 TAG。'),
   'marker':field('允许写入的 TAG 原值',"'@'","'@' 包含两个单引号，与 @ 不同。"),
   'protectHash':field('保留原值 #',False,'优先于允许写入规则。'),
   'pairs':field('INP 与 TAG 映射',PAIRS,'一行一对，来源、目标各自不能重复。')
  }
 },
 'layout':{
  '浮窗与边框':DISPLAY,
  '窗口切换与倒计时':HANDOVER,
  '鼠标与拖动':dict(MOUSE,settle=field('移动后等待 · 毫秒',450,'等待 CFC 刷新。',[150,5000,1])),
  '实际修复':{
   'gap':field('常规间距 · px',4,'用于拖动轮廓布局。',[1,40,1]),
   'anomalyGap':field('异常块间距 · px',8,'优先保留的空白。',[1,64,1]),
   'moveLimit':field('单个分区移动上限',18,'单次运行达到上限后暂停复核。',[1,100,1]),
   'retries':field('轮廓识别重试次数',3,'同一落点不重复盲拖。',[0,5,1]),
   'hold':field('按住预览 · 毫秒',800,'等待灰框和虚线轮廓。',[350,3000,50]),
  },
  '候选筛选':{
   'filter':field('默认筛选','all','只影响候选列表和红框。',choices={'all':'全部候选','outside':'仅越界','blue':'仅蓝色块'}),
   'blueFraction':field('蓝色面积占比下限',0.35,'超过该比例时标为蓝色候选。',[0.05,0.95,0.01]),
   'ignoreTall':field('忽略高块越界的高度比例',0.72,'仅有越界且块高达到该比例时忽略，0 表示不忽略。',[0,1,0.01]),
   'minW':field('最小块宽 · px',18,'过滤细线和文字。',[5,260,1]),
   'minH':field('最小块高 · px',14,'过滤尺寸过小的区域。',[5,400,1]),
   'maxW':field('最大块宽 · px',260,'排除大面积非块背景。',[10,1000,1]),
   'maxH':field('最大块高 · px',400,'排除大面积非块背景。',[10,1500,1]),
  },
  '概览定位':{
   'tolerance':field('分隔线搜索容差 · px',4,'预期边缘两侧的检查范围。',[1,12,1]),
   'coverage':field('分隔线最低覆盖率',0.8,'六个图格都须满足该值。',[0.65,1,0.01])
  }
 },
 'sync':{
  '工作表':{
   'oldSheet':field('旧表工作表','','留空使用旧工作簿活动表。'),
   'sheet':field('新表工作表','','留空使用新工作簿活动表。'),
   'start':field('起始行',1,'第 1 行为表头时填 2。',[1,150000,1]),
  },
  '匹配与复制':{
   'keys':field('层级、回路、块、管脚列','A,B,D,F','按此顺序填写四个匹配列。'),
   'copy':field('所有匹配行同步列','L,O','逗号分隔。源单元格为空也会复制。'),
   'special':field('仅 IN0 至 IN15 同步列','N','单列，不能与其他列重复。'),
   'fallback':field('允许层级变更匹配',True,'仅新旧两边的回路、块、管脚组合都唯一时使用。'),
   'style':field('同步源样式',True,'源单元格有样式时一并复制。')
  }
 }
}
SPECS = {k:{name:s for section in groups.values() for name,s in section.items()} for k,groups in FIELDS.items()}


def defaults():
    tools={k:{n:s['default'] for n,s in specs.items()} for k,specs in SPECS.items()}
    tools['block'].update(regions={}, learned={}, targets={
        k:{n:PROFILE[k]['targets'].get(n,'') for n in names} for k,names in PINS.items()
    })
    return {'schema':1,'enabled':dict.fromkeys(TOOLS,True),'home':'block','examples':True,'tools':tools}


def check_sample(value):
    if not isinstance(value,str) or len(value)>1250 or len(b64decode(value,validate=True))!=60*12:
        raise ValueError('目标模板尺寸异常。')


def validate_block(o):
    if o['wireMin']>o['wireScan'] or o['hueLow']>o['hueHigh'] or o['valueLow']>o['valueHigh']:
        raise ValueError('请检查扫描距离、连线长度和 HSV 上下限。')
    if not o['template'].strip() or len(o['template'])>128:
        raise ValueError('模板回路名称无效。')
    for io in PINS:
        if not re.fullmatch('[A-Z]',o['part'+io]) or not o['name'+io].strip():
            raise ValueError('请核对模板分区和实例名。')
    if o['nameDI'].strip().casefold()==o['nameDO'].strip().casefold():
        raise ValueError('DI、DO 模板实例名必须不同。')
    if abs(o['oldX']-o['newX'])<8 and abs(o['oldY']-o['newY'])<10:
        raise ValueError('请分开旧块暂存位置和副本位置。')
    cols=[o[key] for key in ('cpuCol','chartCol','blockCol','typeCol') if o[key]]
    if len(cols)!=len(set(cols)):
        raise ValueError('任务清单列号重复。未使用的 CPU 或类型列请设为 0。')
    for kind,names in PINS.items():
        m=o['targets'][kind]
        if set(m)!=set(names) or any(not isinstance(v,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,39}',v) for v in m.values() if v):
            raise ValueError(kind+' 映射表不完整或目标名称无效。')
        if any(type(v)!=str for v in m.values()) or len({v.lower() for v in m.values() if v})!=sum(bool(v) for v in m.values()):
            raise ValueError(kind+' 的目标管脚不能重复。')
    if set(o['targets'])!=set(PINS) or len(o['regions'])>12:
        raise ValueError('标定配置异常，最多保存 12 种截图尺寸。')
    for size,zones in o['regions'].items():
        if not re.fullmatch(r'\d{2,5}x\d{2,5}',size) or not isinstance(zones,dict) or not set(zones)<={'source','target','copy'}:
            raise ValueError('截图尺寸或区域无效。')
        w,h=map(int,size.split('x'))
        for box in zones.values():
            if type(box)!=list or len(box)!=4 or not all(type(x)==int for x in box):
                raise ValueError('标定范围须为四个整数。')
            x,y,r,b=box
            if not (0<=x<=r-40 and r<=w and 0<=y<=b-35 and b<=h):
                raise ValueError('请在截图内框选至少 40 × 35 像素的区域。')
    if not isinstance(o['learned'],dict) or not set(o['learned'])<=set(PINS):
        raise ValueError('目标模板类型有误。')
    for t in o['learned'].values():
        if set(t)!={'header','pins'} or not isinstance(t['pins'],dict) or not 1<=len(t['pins'])<=60:
            raise ValueError('请至少标注一个管脚。')
        check_sample(t['header'])
        used=set()
        for name,value in t['pins'].items():
            if not re.fullmatch(r'(in|out):[A-Za-z_][A-Za-z0-9_]{0,39}',name) or name.lower() in used:
                raise ValueError('目标模板中存在重复或无效的管脚名。')
            used.add(name.lower())
            check_sample(value)


def options(kind, values):
    if not isinstance(values,dict) or kind not in SPECS:
        raise ValueError('未知工具或参数格式。')
    out=defaults()['tools'][kind]
    if set(values)-set(out):
        raise ValueError('参数包含未知字段，请核对版本。')
    if kind=='block' and 'targets' in values and 'runMode' not in values:
        # v0.2 exported settings. Keep custom targets and supply only new defaults.
        for io,table in values['targets'].items():
            if io not in PINS or not isinstance(table,dict):
                raise ValueError('旧版管脚映射无效。')
            if io=='DI' and not table.get('QSUBS'):
                table['QSUBS']='OosAct'
            for name in (('Q_LAST','QLAST') if io=='DI' else ('QMOD_ERR',)):
                table.setdefault(name,'')
    out.update(values)
    if kind=='block':
        # Preserve longer delays saved before ordinary and return drags were split.
        for new,old in [('returnDragMs','dragMs'),('returnSettleMs','settle')]:
            if new not in values and type(out[old]) in (int,float):
                out[new]=max(out[new],round(out[old])) if math.isfinite(out[old]) else out[new]
    for key,s in SPECS[kind].items():
        v=out[key]
        if s['bounds']:
            lo,hi,step=s['bounds']
            if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi or (step==1 and type(v)!=int):
                raise ValueError(f"{s['label']} 应在 {lo} 到 {hi} 之间。")
        elif type(v)!=type(s['default']) or (s['choices'] and v not in s['choices']) or (isinstance(v,str) and len(v)>(4096 if key=='pairs' else 128)):
            raise ValueError(s['label']+' 格式错误或超出长度限制。')
    if kind=='block':
        validate_block(out)
    elif kind=='layout':
        if out['minW']>out['maxW'] or out['minH']>out['maxH']:
            raise ValueError('最小块尺寸不能超过最大块尺寸。')
    else:
        from . import excel
        if kind=='tag':
            excel.columns(out['columns'],3)
            excel.tag_rules(out)
        else:
            excel.sync_columns(out)
    return out


def validate(data):
    try:
        base=defaults()
        if set(data)!=set(base) or data['schema']!=1 or type(data['examples'])!=bool:
            raise ValueError('请选择本工具箱导出的设置文件。')
        if set(data['tools'])!=set(TOOLS) or set(data['enabled'])!=set(TOOLS) or any(type(b)!=bool for b in data['enabled'].values()):
            raise ValueError('工具列表有误。')
        allowed=[k for k in TOOLS if data['enabled'][k]]
        home=data['home']
        if home not in allowed+['settings']:
            home=allowed[0] if allowed else 'settings'
        return dict(base,home=home,enabled=data['enabled'],examples=data['examples'],
                    tools={k:options(k,v) for k,v in data['tools'].items()})
    except (TypeError,KeyError,AttributeError,OverflowError) as ex:
        raise ValueError('设置不完整，未写入。') from ex


class Store:
    def __init__(self, directory):
        self.path=directory/'settings.json'

    def load(self):
        if not self.path.exists():
            return defaults(),'new'
        raw=self.path.read_bytes()
        if len(raw)>1024*1024:
            raise ValueError('设置文件过大。')
        return validate(json.loads(raw.decode('utf-8-sig'))),sha256(raw).hexdigest()

    def snapshot(self):
        config,revision=self.load()
        last={}
        path=self.path.parent/'last-project.json'
        if config['tools']['block']['rememberProject'] and path.is_file():
            try:
                saved=json.loads(path.read_text(encoding='utf8'))
                if all(isinstance(saved[k],str) for k in ('project','cpu')):
                    last={k:saved[k] for k in ('project','cpu')}
            except (ValueError,KeyError,TypeError,OSError):
                last={}
        return dict(config=config,revision=revision,factory=defaults(),tools=TOOLS,lastProject=last,
                    version=VERSION,fields=FIELDS,pins=PINS,inputs=INPUTS)

    def save(self,obj):
        cfg=validate(obj.get('config'))
        if obj.get('revision')!=self.load()[1]:
            raise ValueError('另一窗口已更改设置。请刷新后再保存。')
        raw=json.dumps(cfg,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f:
            f.write(raw)
            os.fsync(f.fileno())
        try:
            os.replace(f.name,self.path)
        finally:
            Path(f.name).unlink(missing_ok=True)
        return self.snapshot()
