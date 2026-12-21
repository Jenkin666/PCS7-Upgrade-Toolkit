"""Offline, side-by-side updates. Only the new version directory is published.

Also embedded in the first USB updater. Use only the Python standard library.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from zipfile import ZipFile, BadZipFile

FORMAT='pcs7-toolkit-delta-1'
VERSION=re.compile(r'(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}')
MAX_PATCH=24*1024*1024
MAX_PAYLOAD=80*1024*1024
FIXED=('PCS7_Upgrade.exe','server.py','README.md','现场验收清单.md')
REQUIRED=(*FIXED,'modules/settings.py','runtime/python.exe','runtime/pythonw.exe','web/index.html')
USER_FILES=('settings.json','last-project.json')

def ensure(ok,reason):
    if not ok:
        raise ValueError(reason)

def digest(data):
    return sha256(data).hexdigest()

def valid_path(key):
    if not isinstance(key,str) or not 1<=len(key)<=210:
        return False
    parts=key.split('/')
    if key not in FIXED and (len(parts)<2 or parts[0] not in ('modules','web','assets','runtime')):
        return False
    for part in parts:
        if (not part or part[-1] in '. ' or re.search(r'[<>:"\\|?*\x00-\x1f]',part)
                or re.fullmatch(r'CON|NUL|PRN|AUX|COM[0-9]|LPT[0-9]',part.split('.')[0],re.I)):
            return False
    return True

def unique(pairs):
    result={}
    for key,value in pairs:
        ensure(key not in result,'清单中存在重复键。')
        result[key]=value
    return result

def validate_files(files):
    ensure(isinstance(files,dict) and 1<=len(files)<=5000,'补丁文件清单无效。')
    ensure(all(valid_path(k) and isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v)
               for k,v in files.items()),'补丁文件名或摘要无效。')
    ensure(len(set(k.casefold() for k in files))==len(files),'补丁文件名有冲突。')
    ensure(all(k in files for k in REQUIRED),'缺少运行文件清单。')

def parse(raw):
    ensure(0<len(raw)<=MAX_PATCH,'请选择 24 MB 内的 update.zip；运行环境更新请使用完整版。')
    try:
        with ZipFile(BytesIO(raw)) as z:
            entries=z.infolist()
            names={i.filename for i in entries}
            ensure('manifest.json' in names and len(names)==len(entries)<=5001,
                   '请解压 U 盘补丁外包，选择里面的 update.zip。')
            ensure(z.getinfo('manifest.json').file_size<=2*1024*1024 and
                   sum(i.file_size for i in entries)<=MAX_PAYLOAD,'补丁超过允许大小。')
            ensure(all(i.orig_filename==i.filename and not i.is_dir() and not i.flag_bits & 1
                       and not stat.S_ISLNK(i.external_attr>>16) and i.compress_type in (0,8)
                       for i in entries),'补丁不能包含加密项、链接或特殊路径。')
            meta=json.loads(z.read('manifest.json').decode('utf8'),object_pairs_hook=unique)
            ensure(isinstance(meta,dict) and meta.get('format')==FORMAT,'不支持的补丁格式。')
            old,new=meta.get('base'),meta.get('target')
            ensure(all(isinstance(v,str) and VERSION.fullmatch(v) for v in [old,new]),'版本号无效。')
            ensure(tuple(map(int,new.split('.')))>tuple(map(int,old.split('.'))),'目标版本需高于原版本。')
            base,final=meta.get('before'),meta.get('after')
            validate_files(base)
            validate_files(final)
            ensure({k:v for k,v in base.items() if k.startswith('runtime/')}==
                   {k:v for k,v in final.items() if k.startswith('runtime/')},'运行环境有变化，请使用完整版。')
            changed=[k for k in final if final[k]!=base.get(k)]
            ensure('modules/settings.py' in changed and names=={'files/'+k for k in changed}|{'manifest.json'},
                   '补丁内容与清单不符。')
            payload={}
            for k in changed:
                data=z.read('files/'+k)
                ensure(digest(data)==final[k],'补丁校验失败 · '+k)
                payload[k]=data
            ensure(version_of(payload['modules/settings.py'])==new,'补丁实际版本不匹配。')
            return meta,payload
    except (BadZipFile,KeyError,UnicodeError,json.JSONDecodeError,RuntimeError,EOFError) as e:
        raise ValueError('补丁不完整或格式错误，请重新复制。') from e

def version_of(data):
    m=re.search(rb"^VERSION\s*=\s*['\"]([0-9.]+)['\"]",data,re.M)
    return m[1].decode('ascii') if m else ''

def from_source(root,key):
    path=root/key
    ensure(path.is_file() and path.resolve()==path and not path.is_symlink(),'原版缺少文件或包含链接 · '+key)
    return path.read_bytes()

def verify(root,raw):
    meta,payload=parse(raw)
    ensure(version_of(from_source(root,'modules/settings.py'))==meta['base'],
           '补丁只适用于 v'+meta['base']+'，请核对所选软件版本。')
    target=root.parent/('PCS7_Upgrade_Toolkit_v'+meta['target'])
    ensure(not os.path.lexists(target),'已有同名新版目录，未覆盖 · '+str(target))
    for k,expected in meta['before'].items():
        ensure(digest(from_source(root,k))==expected,'旧版文件已变化，请使用完整版 · '+k)
    return meta,payload,target

def preview(root,raw):
    meta,payload,target=verify(root.resolve(),raw)
    return dict(base=meta['base'],target=meta['target'],count=len(payload),digest=digest(raw),
                directory=str(target),changed=sorted(payload),removed=sorted(meta['before'].keys()-meta['after'].keys()))

def install(root,raw,confirmed):
    root=root.resolve()
    ensure(confirmed==digest(raw),'文件已变化，请重新选择并校验。')
    meta,payload,target=verify(root,raw)
    tmp=Path(tempfile.mkdtemp(prefix='.pcs7-stage-',dir=root.parent))
    try:
        for key,expected in meta['after'].items():
            dest=tmp/key
            dest.parent.mkdir(parents=True,exist_ok=True)
            data=payload[key] if key in payload else from_source(root,key)
            with dest.open('xb') as f:
                f.write(data)
            ensure(digest(dest.read_bytes())==expected,'写入后校验失败 · '+key)
        for key in USER_FILES:
            if not (root/'userdata'/key).exists():
                continue
            data=from_source(root,'userdata/'+key)
            ensure(isinstance(json.loads(data.decode('utf-8-sig')),dict),'设置文件异常 · '+key)
            dest=tmp/'userdata'/key
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
            ensure(dest.read_bytes()==data,'设置复制失败 · '+key)
        ensure(not os.path.lexists(target),'目标目录已存在，未覆盖。')
        tmp.rename(target)
    finally:
        # Only this invocation's fresh, private staging directory may be cleaned.
        if tmp.exists() and tmp.resolve().parent==root.parent and tmp.name.startswith('.pcs7-stage-'):
            shutil.rmtree(tmp)
    return dict(directory=str(target),version=meta['target'])

if __name__=='__main__':
    try:
        source=Path.cwd().resolve()
        raw=Path(sys.argv[1]).read_bytes()
        result=install(source,raw,sys.argv[2])
        print(result['directory'],flush=True)
    except Exception as exc:
        print('旧版保持原样。'+str(exc),file=sys.stderr)
        sys.exit(1)
