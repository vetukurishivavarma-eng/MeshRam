import hashlib,base64,zipfile,io,sys
from pathlib import Path

buf=io.BytesIO()
with zipfile.ZipFile(buf,"w") as archive:
    for name in ("coordinator.py","windows.py","windows.lock"):
        archive.writestr(zipfile.ZipInfo(name),Path(name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    archive.writestr(zipfile.ZipInfo("model.py"),Path("../lab/model.py").read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    for line in Path("windows.lock").read_text().splitlines():
        pin,sha=line.split(" --hash=sha256:")
        name,version=pin.split("==")
        wheel,=Path(sys.argv[1]).glob(f"{name}-{version}-*.whl")
        payload=wheel.read_bytes()
        assert hashlib.sha256(payload).hexdigest()==sha
        archive.writestr(zipfile.ZipInfo("wheels/"+wheel.name),payload)
data=buf.getvalue()
digest=hashlib.sha256(data).hexdigest()
command=("import sys,io,pathlib,base64,hashlib,zipfile,tempfile,subprocess;"
         "b=base64.b64decode(pathlib.Path(sys.argv[1]).read_bytes().rsplit(b':LAN_DATA',1)[1]);"
         f"hashlib.sha256(b).hexdigest()=='{digest}' or sys.exit('Launcher corrupted');"
         "t=tempfile.TemporaryDirectory(prefix='MeshRAM-LAN-');"
         "zipfile.ZipFile(io.BytesIO(b)).extractall(t.name);"
         "del b;sys.exit(subprocess.call([sys.executable,'-I','windows.py',str(pathlib.Path(sys.argv[1]).with_name('Story-Windows.bin'))],cwd=t.name))")
lines=['@echo off','setlocal DisableDelayedExpansion',
       r'set "runner=%SystemRoot%\py.exe"',
       r'if not exist "%runner%" set "runner=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"',
       'if not exist "%runner%" (echo Python 3.12 with official launcher required & pause & exit /b 1)',
       '"%runner%" -3.12 -I -c "'+command+'" "%~f0"',
       'set "rc=%errorlevel%"','pause','exit /b %rc%',':LAN_DATA']
payload=base64.b64encode(data).decode()
Path("MeshRAM-Story.cmd").write_bytes(("\r\n".join(lines+[payload[i:i+120] for i in range(0,len(payload),120)])+"\r\n").encode())
