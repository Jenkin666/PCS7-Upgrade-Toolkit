"""Build a small first-install kit from the exact distributed ZIPs. Run after bundle.py archive."""
from pathlib import Path
import sys
import json
import subprocess
from zipfile import ZipFile,ZIP_DEFLATED
from modules.upgrade import FORMAT,digest,parse
from modules.settings import VERSION
APP=Path(__file__).resolve().parents[1]
CSC=Path(r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe')

def package(version):
    folder='PCS7_Upgrade_Toolkit_v'+version
    with ZipFile(APP.parent/(folder+'_win64.zip')) as z:
        return {n[len(folder)+1:]:digest(z.read(n)) for n in z.namelist() if n.startswith(folder+'/')}

def build(base):
    before,after=package(base),package(VERSION)
    meta=dict(format=FORMAT,base=base,target=VERSION,before=before,after=after)
    output=APP/'build'/('patch-'+base)
    output.mkdir(exist_ok=True)
    update=output/'update.zip'
    with ZipFile(update,'w',ZIP_DEFLATED,compresslevel=9) as z:
        z.writestr('manifest.json',json.dumps(meta,ensure_ascii=False,separators=(',',':')).encode('utf8'))
        for path,sha in after.items():
            if before.get(path)!=sha:
                z.write(APP/path,'files/'+path)
    raw=update.read_bytes()
    _,changed=parse(raw)
    src=(APP/'build/Updater.cs').read_text('utf8')
    for k,v in {'BASE':base,'TARGET':VERSION,'PATCH_HASH':digest(raw),'RUNTIME_HASH':before['runtime/python.exe']}.items():
        src=src.replace('@'+k+'@',v)
    (output/'Updater.cs').write_text(src,encoding='utf8')
    subprocess.run([str(CSC),'/nologo','/platform:x64','/target:winexe','/optimize+','/codepage:65001',
                    '/r:System.Windows.Forms.dll','/resource:'+str(APP/'modules/upgrade.py')+',upgrade.py',
                    '/out:'+str(output/'PCS7_Update.exe'),str(output/'Updater.cs')],check=True)
    kit=APP.parent/f'PCS7_Patch_v{base}_to_v{VERSION}_win64.zip'
    help_text=f"""PCS 7 Upgrade Toolkit · v{base} → v{VERSION}

1. 完整解压本包，确保 PCS7_Update.exe 和 update.zip 位于同一目录。
2. 先结束旧版任务，点击网页右上角「退出」。不要在替换或恢复过程中更新。
3. 双击 PCS7_Update.exe，选择旧版文件夹里的 PCS7_Upgrade.exe，确认后稍候。
4. 打开旧版旁边的 PCS7_Upgrade_Toolkit_v{VERSION} 文件夹，双击 PCS7_Upgrade.exe。
5. 01 按 ↓ 换行，核对高亮再双击。转接不再逐条选蓝旧块。升级后请刷新 CSV，从未处理的行开始，先顺序试走。旧块暂存选蓝后记录 OB 和组号/位置，新块归位前比对。未读出仅记警告，明确不一致暂停。运行记录中可查看两次读数。\n6. 取图和暂停时浮窗与边框会持续显示。升级保留原位置。要改到底部，请选「底部居中」，水平、垂直偏移都设为 0。浮窗默认透明度 50%。可在 01 参数设置中分别调整鼠标、常用位置及新块归位时间，点保存后新建批次生效。上次若已删除旧块并改名，先核对新块位置和接线，不要从头重做。请在未修改的离线试验副本测试键盘 Y 和跨图纸归位。画面标定可查看落点。独立试拖会真实移动一块并停在暂存区，使用后请还原试验副本。失败时点「导出诊断包」，将诊断 ZIP 带回个人电脑。

只需传输本包。新目录需约 150 MB 本地空间。保留旧版与历史记录，复制设置、上次工程与标定。
不要把更新文件解压覆盖到旧版。如需回退，退出新版，直接打开原来的目录。
v1.0.2 及之后版本也可从「全局设置 → 版本更新」导入对应的 update.zip。
update.zip SHA-256  {digest(raw)}
"""
    with ZipFile(kit,'x',ZIP_DEFLATED,compresslevel=9) as z:
        for name in ('PCS7_Update.exe','update.zip'):
            z.write(output/name,name)
        z.writestr('升级说明.txt',help_text.encode('utf-8-sig'))
    print(kit.name,kit.stat().st_size,digest(kit.read_bytes()))
    print('update.zip',len(changed),'files',len(raw),digest(raw))

if __name__=='__main__':
    build(sys.argv[1])
