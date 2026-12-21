"""Build a private Windows runtime from the libraries already present on this PC."""
import importlib.metadata as md
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import cv2, numpy, PIL, openpyxl, et_xmlfile

APP = Path(__file__).resolve().parents[1]
RT = APP / 'runtime'
BASE = Path(sys.base_prefix)
CSC = Path(r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe')


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def runtime():
    RT.mkdir(exist_ok=False)
    for f in ['python.exe', 'pythonw.exe', 'python312.dll', 'python3.dll',
              'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt']:
        copy(BASE/f, RT/f)
    for f in (BASE/'DLLs').iterdir():
        if not f.name.startswith(('_test', '_ctypes_test', 'tk', 'tcl', '_tkinter', 'sqlite', '_sqlite')):
            copy(f, RT/'DLLs'/f.name)
    with ZipFile(RT/'python312.zip','w', ZIP_DEFLATED) as z:
        for f in (BASE/'Lib').rglob('*.py'):
            rel=f.relative_to(BASE/'Lib')
            if rel.parts[0] not in {'site-packages','test','idlelib','ensurepip','lib2to3','tkinter','venv','turtledemo'}:
                z.write(f,rel.as_posix())
    (RT/'python312._pth').write_text('python312.zip\nDLLs\n.\nLib\n..\n',encoding='ascii')
    for mod in [numpy, PIL, cv2, openpyxl, et_xmlfile]:
        src=Path(mod.__file__).parent
        for f in src.rglob('*'):
            if not f.is_file() or {'tests','__pycache__','benchmarks'} & set(f.parts):
                continue
            if f.suffix not in {'.py','.dll','.pyd','.txt'}:
                continue
            if f.name.startswith(('opencv_videoio_ffmpeg','_avif.','_webp.','_imagingft.','_imagingtk.')):
                continue
            copy(f,RT/'Lib'/mod.__name__/f.relative_to(src))
    shutil.copytree(Path(numpy.__file__).parent.parent/'numpy.libs',RT/'Lib'/'numpy.libs')
    for dist in md.distributions():
        name=dist.name.lower().replace('_','-')
        if name in {'numpy','pillow','et-xmlfile','openpyxl'} or name.startswith('opencv-'):
            for f in dist.files or ():
                if any(token in f.name.lower() for token in ('license', 'licence', 'notice')):
                    copy(Path(dist.locate_file(f)),RT/'licenses'/name/f.name)


def compile_windows():
    wpf=CSC.parent/'WPF'
    refs=['UIAutomationClient.dll','UIAutomationTypes.dll','WindowsBase.dll']
    subprocess.run([str(CSC),'/nologo','/platform:x64','/target:winexe','/optimize+','/codepage:65001',
                    '/out:'+str(APP/'PCS7_Upgrade.exe'),str(APP/'build/Launcher.cs')],check=True)
    subprocess.run([str(CSC),'/nologo','/platform:x64','/target:exe','/optimize+','/codepage:65001',
                    '/r:System.Web.Extensions.dll',*['/r:'+str(wpf/s) for s in refs],
                    '/out:'+str(APP/'assets/Bridge.exe'),str(APP/'build/Bridge.cs')],check=True)


    compile_overlay()

def compile_overlay():
    subprocess.run([str(CSC),'/nologo','/platform:x64','/target:exe','/optimize+','/codepage:65001',
                    '/r:System.Web.Extensions.dll','/r:System.Drawing.dll','/r:System.Windows.Forms.dll',
                    '/out:'+str(APP/'assets/Overlay.exe'),str(APP/'build/Overlay.cs')],check=True)


def archive():
    path=APP.parent/'PCS7_Upgrade_Toolkit_v1.0.12_win64.zip'
    with ZipFile(path,'x',ZIP_DEFLATED,compresslevel=6) as z:
        for folder in ['runtime','assets','web','modules']:
            for f in sorted((APP/folder).rglob('*')):
                if f.is_file() and '__pycache__' not in f.parts and f.relative_to(APP).as_posix() not in {'assets/di.png','assets/do.png','assets/layout.png','assets/CfcReader.exe'}:
                    z.write(f, 'PCS7_Upgrade_Toolkit_v1.0.12/'+f.relative_to(APP).as_posix())
        for name in ['PCS7_Upgrade.exe','server.py','README.md','现场验收清单.md']:
            z.write(APP/name,'PCS7_Upgrade_Toolkit_v1.0.12/'+name)
    print(path.name,path.stat().st_size)


if __name__ == '__main__':
    {'runtime':runtime,'compile':compile_windows,'overlay':compile_overlay,'archive':archive}[sys.argv[1]]()
