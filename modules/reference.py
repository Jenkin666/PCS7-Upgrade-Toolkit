"""Identity and field checks shared by CSV import, live controls and visual confirmation."""
import re
from .operations import require

HEADERS=('Block type','S7 name','Chart','Block','Block comment')
_TITLE=re.compile(r'^Display Chart Reference Data\s*-\s*\[(.*?)\s*\(Block Types\)\s*--\s*([^\\\]]+)\\([^\\\]]+)(?:\\[^\]]*)?\]$',re.I)

def parse_title(label):
    m=_TITLE.fullmatch(label.strip())
    if not m:
        return None
    scope,project,cpu=[v.strip() for v in m.groups()]
    return dict(scope=scope,project=project,cpu=cpu) if project and cpu else None

def caption_context(caption):
    if ' -- ' not in caption:
        return None
    parts=caption.split(' -- ',1)[1].split('\\')
    if len(parts)<3:
        return None
    return dict(project=parts[0].strip(),cpu=parts[1].strip())

def is_template(chart,template):
    return bool(re.fullmatch(re.escape(template.strip())+r'(?:\(\d+\))?',chart.split('\\')[-1],re.I))

def canonical_chart(path):
    return '\\'.join(p for p in path.split('\\') if p)

def selection(headers,fields):
    names=[s.strip().casefold() for s in headers]
    if not names or any(names.count(k.lower())!=1 for k in HEADERS):
        return None
    indices=[names.index(k.lower()) for k in HEADERS]
    if max(indices)>=len(fields):
        return None
    return [fields[i] for i in indices]

def expected(item):
    return ['CH_'+item['io'],item.get('s7',''),item['chart'],item['block'],item.get('comment','')]

def check_selected(item,fields):
    require(fields and len(fields)==5,'Block Types 选中行列数不完整。')
    for label,actual,wanted in zip(HEADERS,fields,expected(item)):
        if label=='Block comment' and 'comment' not in item:
            continue
        if label=='S7 name' and not wanted:
            continue
        normalize=lambda x:x.replace('\r\n','\n').strip()
        require(normalize(actual)==normalize(wanted),f'选中行 {label} 不符，已停止。请检查同名项、部分匹配或过期清单。')
    return True

def include_metadata(row,item):
    if 'comment' in row:
        value=row['comment']
        if not isinstance(value,str) or '\0' in value or len(value)>32767:
            raise ValueError('Block comment 内容无效。')
        item['comment']=value.replace('\r\n','\n').replace('\r','\n').replace('\n','\r\n')
    if 's7' in row:
        if not isinstance(row['s7'],str) or len(row['s7'])>128:
            raise ValueError('S7 name 无效。')
        item['s7']=row['s7'].strip()
    if type(row.get('row')) is int:
        item['row']=row['row']
