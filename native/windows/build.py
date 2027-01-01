"""Build the complete Windows x64 offline bundle on a Windows build machine."""
from __future__ import annotations
import argparse,hashlib,json,os,shutil,subprocess,sys,urllib.request,zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
PYTHON='3.13.17'
NODE='24.22.1'
FFMPEG='9.0.2'


def download(url,target):
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    if not target.is_file():
        temp=target.with_suffix(target.suffix+'.part')
        with urllib.request.urlopen(url,timeout=120) as source,temp.open('wb') as output:shutil.copyfileobj(source,output)
        temp.replace(target)
    return target


def extract(archive,destination):
    destination=Path(destination).resolve();destination.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as zipped:
        if zipped.testzip() is not None:raise ValueError('Archive CRC validation failed')
        for item in zipped.infolist():
            if not (destination/item.filename).resolve().is_relative_to(destination):raise ValueError('Archive path escaped build folder')
        zipped.extractall(destination)


def run(*args,**kwargs):
    print('BUILD:',*map(str,args),flush=True)
    subprocess.run(list(map(str,args)),check=True,**kwargs)


def bundle_vision(runtime, python):
    # Reuse the same pinned NanoDet revision, licenses, digests and wheels as macOS.
    # pip runs only on the build host. The embedded interpreter never needs pip.
    sys.path.insert(0, str(ROOT))
    from tools import setup_analytics
    from src.analytics_vision import MODEL_HASH, RUNTIME_NAME
    if RUNTIME_NAME != 'py3.13-amd64':
        raise RuntimeError('Use CPython 3.13 x64 on Windows to match the bundled native wheels.')
    vision = runtime / 'analytics-runtime'
    setup_analytics.install(vision, cpu=False)

    # The embeddable distribution ignores PYTHONPATH. Keep the isolated search
    # list intact and add only the application-local, versioned wheel directory.
    pth = next(python.glob('python*._pth'))
    text = pth.read_text(encoding='utf-8')
    pth.write_text(text.replace('import site\n', f'../analytics-runtime/{RUNTIME_NAME}\nimport site\n'),
                   encoding='utf-8')

    # Deploy the x64 Visual C++ CRT app-locally, without an admin install.
    vswhere = Path(os.environ['ProgramFiles(x86)']) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    redists = subprocess.check_output([vswhere, '-latest', '-products', '*', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath',
        '-utf8'], encoding='utf-8-sig').strip()
    folders = (Path(redists) / 'VC/Redist/MSVC').glob('*/x64/Microsoft.VC*.CRT')
    crt = max((d for d in folders if d.parents[1].name.replace('.', '').isdigit()),
              key=lambda d: tuple(map(int, d.parents[1].name.split('.'))))
    for library in crt.glob('*.dll'):
        if not (python / library.name).exists():
            shutil.copyfile(library, python / library.name)
    if not (python / 'msvcp140.dll').is_file():
        raise RuntimeError('Missing x64 Visual C++ runtime')
    verify = """import sys, pathlib, cv2, onnxruntime as ort, numpy
from src.analytics_vision import MODEL, RUNTIME_NAME, check_model
root = pathlib.Path(sys.executable).resolve().parents[1] / 'analytics-runtime'
check_model(root / MODEL)
for module in (cv2, ort):
    assert pathlib.Path(module.__file__).resolve().is_relative_to(root / RUNTIME_NAME)
assert {'CPUExecutionProvider','DmlExecutionProvider'} <= set(ort.get_available_providers())
print('Local vision ready', cv2.__version__, ort.__version__, ort.get_available_providers())
"""
    run(python / 'python.exe', '-B', '-X', 'utf8', '-c', verify)
    return dict(model=setup_analytics.MODEL, sha256=MODEL_HASH,
                opencv_zoo=setup_analytics.REVISION, wheels=setup_analytics.wheels(False),
                vc_runtime=crt.parents[1].name)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=ROOT/'build/windows');parser.add_argument('--skip-installer',action='store_true');args=parser.parse_args()
    if sys.platform!='win32' or sys.maxsize<=2**32:raise SystemExit('Build on Windows x64 with 64-bit Python.')
    out=args.output.resolve();bundle=out/'JETT DATA';cache=out/'downloads'
    if bundle.exists():raise SystemExit('Refusing to overwrite an existing bundle: '+str(bundle))
    app=bundle/'app';app.mkdir(parents=True);runtime=bundle/'runtime';runtime.mkdir()
    # Explicit source allowlist excludes all real matches, local settings and credentials.
    for name in ['LICENSE','NOTICE.md','desktop_app.py','main.py','JETT篮球数据系统.html','sports.html','requirements.txt','package.json']:
        shutil.copyfile(ROOT/name,app/name)
    for name in ['src','assets','templates','tools']:
        shutil.copytree(ROOT/name,app/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.DS_Store','node_modules'))
    from PIL import Image
    icon=out/'AppIcon.ico';image=Image.open(ROOT/'native/macos/AppIconWhite.icns');image.save(icon,format='ICO',sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
    run('dotnet','publish',ROOT/'native/windows/JettData.csproj','-c','Release','-r','win-x64','--self-contained','true','-o',bundle,f'-p:JETTIcon={icon}')
    python_zip=download(f'https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip',cache/'python.zip')
    python=runtime/'python';extract(python_zip,python)
    site=python/'Lib/site-packages';site.mkdir(parents=True)
    run(sys.executable,'-m','pip','install','--disable-pip-version-check','--no-compile','--only-binary=:all:','--target',site,'-r',ROOT/'requirements.txt')
    pth=next(python.glob('python*._pth'));short=''.join(PYTHON.split('.')[:2]);pth.write_text(f'python{short}.zip\n.\nLib/site-packages\n../../app\nimport site\n',encoding='utf-8')
    vision = bundle_vision(runtime, python)
    node_zip=download(f'https://nodejs.org/dist/v{NODE}/node-v{NODE}-win-x64.zip',cache/'node.zip')
    sums=urllib.request.urlopen(f'https://nodejs.org/dist/v{NODE}/SHASUMS256.txt').read().decode()
    expected=next(line.split()[0] for line in sums.splitlines() if line.endswith(f'node-v{NODE}-win-x64.zip'))
    if hashlib.sha256(node_zip.read_bytes()).hexdigest()!=expected:raise ValueError('Node archive checksum mismatch')
    extract(node_zip,out/'node-extract');shutil.move(str(out/'node-extract'/f'node-v{NODE}-win-x64'),runtime/'node')
    shutil.copyfile(ROOT/'package.json',runtime/'node/package.json')
    node=runtime/'node/node.exe';npm=runtime/'node/node_modules/npm/bin/npm-cli.js'
    run(node,npm,'install','--omit=dev','--no-audit','--no-fund',cwd=runtime/'node')
    browsers=runtime/'playwright-browsers';env=os.environ.copy();env['PLAYWRIGHT_BROWSERS_PATH']=str(browsers)
    run(node,runtime/'node/node_modules/playwright/cli.js','install','chromium','--only-shell',env=env)
    ffmpeg_url=f'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-{FFMPEG}-essentials_build.zip'
    ffmpeg_zip=download(ffmpeg_url,cache/'ffmpeg.zip');extract(ffmpeg_zip,out/'ffmpeg-extract')
    source=next((out/'ffmpeg-extract').rglob('ffmpeg.exe')).parent;bin_dir=runtime/'ffmpeg/bin';bin_dir.mkdir(parents=True)
    for name in ['ffmpeg.exe','ffprobe.exe']:shutil.copyfile(source/name,bin_dir/name)
    for file in source.parent.glob('*LICENSE*'):shutil.copyfile(file,runtime/'ffmpeg'/file.name)
    for file in source.parent.glob('*README*'):shutil.copyfile(file,runtime/'ffmpeg'/file.name)
    webview=download('https://go.microsoft.com/fwlink/p/?LinkId=2124701',cache/'WebView2RuntimeInstallerX64.exe')
    signature_command="if ((Get-AuthenticodeSignature -LiteralPath '"+str(webview).replace("'","''")+"').Status -ne 'Valid') { throw 'WebView2 signature invalid' }"
    run(shutil.which('pwsh') or 'powershell','-NoProfile','-Command',"$ErrorActionPreference='Stop'; "+signature_command)
    shutil.copyfile(webview,bundle/webview.name)
    checks={'python':subprocess.check_output([python/'python.exe','-X','utf8','-c','import pandas,openpyxl,imageio_ffmpeg; import desktop_app; print("python_runtime_ok")'],cwd=app,env={**os.environ,'JETT_DATA_ROOT':str(out/'qa/matches'),'JETT_SUPPORT_ROOT':str(out/'qa/support')},text=True).strip(),
            'ffmpeg':subprocess.check_output([bin_dir/'ffmpeg.exe','-version'],text=True).splitlines()[0],
            'node':subprocess.check_output([node,'--version'],text=True).strip()}
    if 'python_runtime_ok' not in checks['python']:raise ValueError('Packaged Python failed startup')
    (bundle/'build-manifest.json').write_text(json.dumps({'python':PYTHON,'node':NODE,'ffmpeg':FFMPEG,'vision':vision,'checks':checks,'revision':os.environ.get('GITHUB_SHA','local'), 'version':json.loads((ROOT/'package.json').read_text(encoding='utf-8'))['version']},indent=2),encoding='utf-8')
    revision=os.environ.get('GITHUB_SHA')
    if revision:
        (bundle/'SOURCE.txt').write_text(
            'JETT DATA 1.1.1 (GPL-3.0-only)\nhttps://github.com/stevenjett-309/jett-data-open/tree/'+revision+
            '\nSee app/LICENSE, app/NOTICE.md and DEPENDENCIES.txt.\n',encoding='utf-8')
    # Include dependency licenses supplied by their distributions and retain FFmpeg source/license notices.
    (bundle/'DEPENDENCIES.txt').write_text('JETT DATA Windows preview\nPython: https://www.python.org/\nNode.js: https://nodejs.org/\nFFmpeg GPL build and corresponding source: https://www.gyan.dev/ffmpeg/builds/ ; https://ffmpeg.org/download.html\nWebView2 Runtime: https://developer.microsoft.com/microsoft-edge/webview2/\nNanoDet (Apache-2.0): runtime/analytics-runtime/LICENSE and NanoDet.md\nOpenCV, ONNX Runtime DirectML and vision wheels: runtime/analytics-runtime/py3.13-amd64/\nMicrosoft Visual C++ x64 runtime: https://visualstudio.microsoft.com/license-terms/\nPython and npm package license files are included under runtime/.\n',encoding='utf-8')
    (out/'bundle-path.txt').write_text(str(bundle),encoding='utf-8')
    if not args.skip_installer:
        iscc=shutil.which('ISCC') or str(Path(os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'))/'Inno Setup 6/ISCC.exe')
        run(iscc,f'/DBundleDir={bundle}',f'/DOutputDir={out}',f'/DIconPath={icon}',ROOT/'native/windows/installer.iss')
    print(json.dumps({'bundle':str(bundle),'checks':checks}),flush=True)

if __name__=='__main__':main()
