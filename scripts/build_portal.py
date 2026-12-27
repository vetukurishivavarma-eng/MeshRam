"""Build a deterministic, self-contained Windows foreground launcher; no signing keys."""
import base64
import hashlib
import io
from pathlib import Path
import textwrap
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build(link=False):
    buffer = io.BytesIO()
    assert link or (ROOT/"web/dist/index.html").is_file(), "Build web first"
    with zipfile.ZipFile(buffer,"w") as archive:
        files = {}
        for pattern in ("meshram/*.py","meshram/targets.json","scripts/setup.py",
                        "scripts/sha256.json","web/dist/**/*"):
            for f in ROOT.glob(pattern):
                if f.is_file() and f.name not in ("portal.py","turn_config.py"):
                    files[f.relative_to(ROOT).as_posix()] = f
        for path in ROOT.glob("web/node_modules/@fontsource*/*/LICENSE"):
            files["licenses/"+path.parent.name+".txt"] = path
        for name in ("windows_session.py","windows.lock"):
            files[name] = ROOT/"scripts"/name
        if link:
            files = {n:ROOT/"scripts"/n for n in ("link_test.py","link_windows.py","link.lock")}
            files["meshram/turn_config.py"] = ROOT/"meshram/turn_config.py"
            files["meshram/__init__.py"] = ROOT/"meshram/__init__.py"
        for name, path in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(name),path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    data = buffer.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    command = ("import sys,io,tempfile,base64,hashlib,zipfile,subprocess,pathlib;"
               "d=base64.b64decode(pathlib.Path(sys.argv[1]).read_bytes().rsplit(b':MESH_PAYLOAD',1)[1]);"
               f"hashlib.sha256(d).hexdigest()=='{sha}' or sys.exit('Invalid agent archive');"
               "t=tempfile.TemporaryDirectory(prefix='MeshRAM-');"
               "zipfile.ZipFile(io.BytesIO(d)).extractall(t.name);"
               "sys.exit(subprocess.call([sys.executable,'-I','windows_session.py'],cwd=t.name))")
    if link:
        command = command.replace("windows_session.py","link_windows.py")
    lines = ['@echo off','setlocal DisableDelayedExpansion',
             'set "runner=%SystemRoot%\\py.exe"',
             'if not exist "%runner%" set "runner=%LOCALAPPDATA%\\Programs\\Python\\Launcher\\py.exe"',
             'if not exist "%runner%" (echo Install Python 3.12 with the official Python launcher first. & pause & exit /b 1)',
             '"%runner%" -3.12 -I -c "'+command+'" "%~f0"',
             'set "rc=%errorlevel%"','pause','exit /b %rc%',':MESH_PAYLOAD']
    out = ROOT/("portal/MeshRAM-Link-Global.cmd" if link else "portal/MeshRAM.cmd")
    out.write_bytes(("\r\n".join(lines+textwrap.wrap(base64.b64encode(data).decode(),120))+"\r\n").encode())
    print(hashlib.sha256(out.read_bytes()).hexdigest(),out.name)


if __name__ == "__main__":
    import sys
    build("--link" in sys.argv)
