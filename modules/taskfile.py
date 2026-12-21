"""Read a flat exported CFC block list without modifying the source file."""
import csv
from io import StringIO
from pathlib import Path


def decode_csv(data):
    if data.startswith((b'\xff\xfe',b'\xfe\xff')):
        return data.decode('utf-16'),'UTF-16'
    for encoding in ('utf-8-sig','gb18030','cp1252'):
        try:
            text=data.decode(encoding)
            if '\0' not in text:
                return text,encoding
        except UnicodeDecodeError:
            continue
    raise ValueError('无法判断文件编码，请使用原始 CSV 或 UTF-8 文本。')


def separator(text):
    # Use the header, since Siemens comments can contain quoted punctuation.
    first=next((line for line in text.splitlines() if line.strip()),'')
    return max(('\t',';',','),key=lambda ch:len(next(csv.reader([first],delimiter=ch))))


def read(name, data):
    encoding,delimiter='XLSX',None
    suffix=Path(name).suffix.lower()
    if suffix=='.xlsx':
        from . import excel
        wb=excel.book(data)
        ws=excel.sheet(wb,'')
        if ws.max_row>10001 or ws.max_column>128:
            raise ValueError('任务表不能超过 10,000 条记录和 128 列。')
        rows=ws.values
    elif suffix in ('.txt','.csv','.tsv'):
        text,encoding=decode_csv(data)
        delimiter=separator(text)
        rows=csv.reader(StringIO(text,newline=''),delimiter=delimiter,strict=True)
    else:
        raise ValueError('请选择 .xlsx、.csv、.tsv 或 .txt 清单。')
    result=[]
    matrix=[]
    try:
        for row in rows:
            if len(row)>128 or len(result)>=10001:
                raise ValueError('任务表最多 10,000 条记录和 128 列。')
            cells=['' if v is None else str(v) for v in row]
            if not any(v.strip() for v in cells):
                continue
            matrix.append(cells)
            result.append('\t'.join(' '.join(v.splitlines()).replace('\t',' ').strip() for v in cells))
    except csv.Error as error:
        raise ValueError('CSV 引号或分隔符异常，请核对源文件。') from error
    if not matrix:
        raise ValueError('清单为空。')
    return dict(text='\n'.join(result),matrix=matrix,encoding=encoding,delimiter=delimiter)
