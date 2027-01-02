"""Build a local Apple Silicon app from this repository, without installing it."""
from pathlib import Path
import shutil,subprocess,tempfile,zipfile

root=Path(__file__).resolve().parents[2]
output=root/'build/macOS'
output.mkdir(parents=True,exist_ok=True)
final=output/'JETT-DATA-1.1.2-macOS-AppleSilicon.zip'
if final.exists():raise SystemExit('已有构建结果，请先将它另存后再重新构建：'+str(final))
with tempfile.TemporaryDirectory(prefix='jett-build-') as temporary:
 bundle=Path(temporary)/'JETT DATA.app';contents=bundle/'Contents';resources=contents/'Resources';executable=contents/'MacOS/JETTLauncher';application=resources/'JETTApp'
 executable.parent.mkdir(parents=True);application.mkdir(parents=True)
 native=root/'native/macos'
 shutil.copy2(native/'Info.plist',contents/'Info.plist')
 shutil.copy2(native/'AppIconWhite.icns',resources/'AppIconWhite.icns')
 subprocess.run(['xcrun','swiftc','-O','-file-prefix-map',str(root)+'=.','-target','arm64-apple-macos14.0','-framework','Cocoa','-framework','WebKit',str(native/'JETTLauncher.swift'),'-o',str(executable)],check=True)
 for name in ['LICENSE','NOTICE.md','desktop_app.py','main.py','JETT篮球数据系统.html','sports.html','requirements.txt','package.json']:
  shutil.copy2(root/name,application/name)
 shutil.copy2(native/'install_offline.sh', application/'install_offline.sh')
 subprocess.run(['/bin/bash', native/'build_runtime.sh', resources],check=True)
 for name in ['src','assets','templates','tools']:
  shutil.copytree(root/name,application/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.DS_Store','node_modules','.env','.env.*','*.log','*.pem','*.key'))
 # Finder metadata copied with source assets is not valid in a signed bundle.
 # Remove only those metadata attributes from the new build, not the source.
 subprocess.run(['/usr/bin/xattr','-cr',str(bundle)],check=True)
 subprocess.run(['codesign','--force','--sign','-',str(bundle)],check=True)
 subprocess.run(['codesign','--verify','--strict',str(bundle)],check=True)
 # Archive file bytes and permissions without Finder/resource-fork metadata.
 with zipfile.ZipFile(final,'w',zipfile.ZIP_STORED) as archive:
  for file in bundle.rglob('*'):
   if file.is_file():archive.write(file,str(Path(bundle.name)/file.relative_to(bundle)))
 with zipfile.ZipFile(final) as archive:
  if archive.testzip() is not None:raise RuntimeError('构建压缩包校验失败。')
print(final)
