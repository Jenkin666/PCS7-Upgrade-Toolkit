"""New workbook copies only. Inputs are immutable byte strings."""
from collections import defaultdict, Counter
from copy import copy
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from xml.etree.ElementTree import ParseError
import re

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

PAIRS = {f'INP{i}_{j}':f'TAG{i}_{j}' for j in (1,2) for i in range(1,5)}
PINS = {f'IN{i}' for i in range(16)}


def book(data):
    try:
        with ZipFile(BytesIO(data)) as z:
            if len(z.infolist())>5000 or sum(a.file_size for a in z.infolist())>85*1024**2:
                raise ValueError('工作簿解压后过大，请分批处理。')
            if 'xl/workbook.xml' not in z.namelist() or 'xl/vbaProject.bin' in z.namelist():
                raise ValueError('请使用不含宏的 .xlsx 文件。')
        return load_workbook(BytesIO(data))
    except (BadZipFile,InvalidFileException,KeyError,ParseError,OSError) as e:
        raise ValueError('工作簿无法打开，请确认是未加密的 .xlsx。') from e


def sheet(wb, name):
    if name and name not in wb.sheetnames:
        raise ValueError('找不到工作表 '+name+'。可选工作表有 '+', '.join(wb.sheetnames))
    ws = wb[name] if name else wb.active
    if not hasattr(ws,'max_row') or ws.max_row>150000 or ws.max_column>512:
        raise ValueError('请选择不超过 15 万行、512 列的数据工作表。')
    return ws


def text(v):
    return '' if v is None else str(v).strip()


def columns(spec, count=None):
    parts=re.split(r'[,，\s]+',spec.strip().upper())
    try:
        ids=[column_index_from_string(p) for p in parts]
    except ValueError as e:
        raise ValueError('请输入 Excel 列字母，用逗号分隔。') from e
    if (count and len(ids)!=count) or len(set(ids))!=len(ids) or max(ids)>512 or len(ids)>16:
        raise ValueError('列数、重复列或列范围有误，请检查列设置。')
    return ids


def style(src,dst):
    for attr in ('font','fill','alignment','border','number_format','protection'):
        setattr(dst,attr,copy(getattr(src,attr)))


def to_bytes(wb):
    out=BytesIO()
    wb.save(out)
    return out.getvalue()


def tag_rules(opts):
    prefix=opts.get('prefix','&')
    marker=opts.get('marker',"'@'")
    skip=opts.get('skip','@')
    if prefix.startswith('=') or len(prefix)>32:
        raise ValueError('前缀不能是公式或超过 32 个字符。')
    pairs=PAIRS
    if opts.get('pairs'):
        pairs={}
        for line in opts['pairs'].splitlines():
            if not line.strip():
                continue
            parts=[s.strip() for s in line.split('=')]
            if len(parts)!=2 or not all(parts) or parts[0] in pairs or parts[1] in pairs.values():
                raise ValueError('每行请使用唯一的 INP1_1=TAG1_1 格式。')
            pairs[parts[0]]=parts[1]
        if not pairs or set(pairs)&set(pairs.values()):
            raise ValueError('映射为空或来源、目标有重叠。')
    return prefix,marker,skip,pairs


def tag(data, opts, write=False):
    wb=book(data)
    ws=sheet(wb,opts.get('sheet'))
    key,typ,value=columns(opts.get('columns','B,F,L'),3)
    if max(key,typ,value)>ws.max_column:
        raise ValueError('输入表缺少指定列，请检查工作表和列设置。')
    prefix,marker,skip,pairs=tag_rules(opts)
    groups=defaultdict(lambda:defaultdict(list))
    types=set(pairs)|set(pairs.values())
    for i in range(1,ws.max_row+1):
        t=text(ws.cell(i,typ).value)
        if t in types:
            groups[text(ws.cell(i,key).value)][t].append(i)
    if not groups:
        raise ValueError('未找到任何 INP / TAG 配对类型，请检查工作表和类型列。')
    rows=[]
    for name,group in groups.items():
        for source,target in pairs.items():
            left,right=group[source],group[target]
            for j in range(max(len(left),len(right))):
                a=left[j] if j<len(left) else None
                b=right[j] if j<len(right) else None
                src=ws.cell(a,value) if a else None
                dst=ws.cell(b,value) if b else None
                old=text(dst.value) if dst else ''
                content=text(src.value) if src else ''
                new=prefix+content
                if not name: status='校验值空'
                elif not a or not b: status='缺少配对'
                elif not content: status='INP 为空'
                elif skip and skip in content: status='INP 含跳过字符'
                elif opts.get('protectHash') and old=='#': status='保留 #'
                elif opts.get('protect',True) and old!=marker: status='保留旧 TAG'
                elif src.data_type=='f' or dst.data_type=='f' or new.startswith('='): status='含公式待复核'
                elif len(new)>32767: status='超出单元格长度'
                else:
                    status='写入副本'
                    if write:
                        dst.value=new
                        style(src,dst)
                rows.append([name,source+' → '+target,a,b,old,new if status=='写入副本' else old,status])
    total=sum(r[-1]=='写入副本' for r in rows)
    report=dict(sheet=ws.title,headers=['校验值','映射','源行','目标行','原值','结果','处理'],rows=rows,
                stats={'检查项目':len(rows),'写入副本':total,'保留或跳过':len(rows)-total})
    return report,to_bytes(wb) if write and total else None


def sync_columns(opts):
    keys=columns(opts.get('keys','A,B,D,F'),4)
    common=columns(opts.get('copy','L,O'))
    special=columns(opts.get('special','N'),1)[0]
    if set(keys)&set(common+[special]) or special in common:
        raise ValueError('匹配列、同步列、条件列必须互不重复。')
    return keys,common,special


def sync(old_data,new_data,opts,write=False):
    original,wb=book(old_data),book(new_data)
    old=sheet(original,opts.get('oldSheet'))
    new=sheet(wb,opts.get('sheet'))
    keys,common,special=sync_columns(opts)
    start=int(opts.get('start',1))
    if not 1<=start<=min(old.max_row,new.max_row):
        raise ValueError('起始行超出工作表范围。')
    if max(keys+common+[special])>min(old.max_column,new.max_column):
        raise ValueError('工作表缺少指定列，请检查列设置。')

    def records(ws):
        return {i:tuple(text(ws.cell(i,col).value) for col in keys) for i in range(start,ws.max_row+1)}

    old_rows,new_rows=records(old),records(new)
    full,short=defaultdict(list),defaultdict(list)
    for i,key in old_rows.items():
        if all(key[1:]):
            full[key].append(i)
            short[key[1:]].append(i)
    freq=Counter(new_rows.values())
    freq_short=Counter(k[1:] for k in new_rows.values())
    rows=[]
    exact=fallback=conditional=0
    for j,k in new_rows.items():
        if not any(k):
            continue
        matches=full.get(k,[])
        chosen=None
        status='未匹配'
        if not all(k[1:]):
            status='关键字段缺失'
        elif len(matches)>1 or freq[k]>1:
            status='重复待复核'
        elif matches:
            status='精确匹配'
            chosen=matches[0]
            exact+=1
        elif opts.get('fallback',True):
            possible=short.get(k[1:],[])
            if len(possible)==1 and freq_short[k[1:]]==1:
                status='层级变更'
                chosen=possible[0]
                fallback+=1
            elif possible:
                status='冲突待复核'
        changes=[]
        if chosen is not None:
            cols=common.copy()
            if k[-1] in PINS:
                cols.append(special)
                conditional+=1
            for col in cols:
                src,dst=old.cell(chosen,col),new.cell(j,col)
                if src.value!=dst.value:
                    changes.append(f'{get_column_letter(col)}: {text(dst.value)} → {text(src.value)}')
                if write:
                    dst.value=src.value
                    dst.data_type=src.data_type
                    if opts.get('style',True) and src.has_style:
                        style(src,dst)
        rows.append([chosen,j,k[1],k[2],k[3],' / '.join(changes) or ('值相同' if chosen else '—'),status])
    report=dict(sheet=new.title,oldSheet=old.title,headers=['旧行','新行','回路','块','管脚','值变更','处理'],rows=rows,
                stats={'精确匹配':exact,'层级变更':fallback,'条件列同步':conditional,'未同步':len(rows)-exact-fallback})
    return report,to_bytes(wb) if write and exact+fallback else None
