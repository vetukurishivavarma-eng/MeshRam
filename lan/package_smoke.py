"""Check actual installer payload and run its coordinator in CLI mode on Linux loopback."""
import os,sys,re,hashlib,subprocess,tempfile,ipaddress
from pathlib import Path
from unittest.mock import patch
import runpy
from types import SimpleNamespace

root=Path(sys.argv[1]).resolve()
cmd=Path("MeshRAM-Story.cmd").resolve()
expected=Path("../lab/reference.json").read_text()
source=Path.cwd()
def test(argv,cwd):
    directory=Path(cwd)
    assert argv[-1]==str(cmd.with_name("Story-Windows.bin"))
    for f in ("windows.py","coordinator.py","windows.lock","model.py"):
        orig=source/f if f!="model.py" else source/"../lab/model.py"
        assert orig.read_bytes()==(directory/f).read_bytes()
    for w in (directory/"wheels").glob("*.whl"):
        assert hashlib.sha256(w.read_bytes()).hexdigest() in (directory/"windows.lock").read_text()
    # Verify windows x64 resolution without executing any Windows libraries.
    subprocess.run([sys.executable,"-m","pip","install","--dry-run","--ignore-installed",
        "--platform","win_amd64","--python-version","3.12","--no-index","--find-links","wheels","--target","check",
        "--only-binary=:all:","--require-hashes","-r","windows.lock"],cwd=cwd,check=True)
    subprocess.run(["java","-jar",os.environ["ECJ"],"-proc:none","-1.8","-d",cwd,
                    "Story.java","Worker.java","Probe.java"],check=True)
    children=[]
    summary=[]
    def ask(prompt):
        if "IPv4" in prompt:return "127.0.0.1"
        code=children[0].stdout.readline().strip()
        assert code.isdigit() and len(code)==6
        return code
    def show(line):
        if re.fullmatch(r"[0-9A-F ]{79}",line):
            children.append(subprocess.Popen(["java","-Xmx64m","-cp",cwd,"dev.meshram.lan.Probe",
                     "normal",line.replace(" ",""),str(root/"Story-Phone.bin")],stdout=subprocess.PIPE,text=True))
        else:
            summary.append(line)
            sys.stdout.write(line+"\n")
    original=ipaddress.ip_network
    def fixture(net,*args,**kwargs):
        return original("127.0.0.0/8" if net=="10.0.0.0/8" else net,*args,**kwargs)
    sys.path.insert(0,cwd)
    with patch("builtins.input",ask),patch("builtins.print",show),patch("ipaddress.ip_network",fixture),patch.object(sys,"argv",["coordinator.py",str(root/"Story-Windows.bin")]):
        runpy.run_path(str(directory/"coordinator.py"),run_name="__main__")
    out,_=children[0].communicate(timeout=10)
    assert "Laptop verified" in out and children[0].returncode==0
    import json
    assert "VERIFIED 16/16 tokens | "+json.loads(expected)["text"] in summary
    print("PASS packaged CLI, desktop JVM, isolated loopback")
    return 0
command=cmd.read_text().splitlines()[5].split(' -c "',1)[1].split('" "%~f0"',1)[0]
# Intercept only the platform-specific Windows child dispatch.
original_call=subprocess.call
def dispatch(argv,cwd):
    with patch.object(subprocess,"call",original_call):
        return test(argv,cwd)
with patch.object(subprocess,"call",dispatch),patch.object(sys,"argv",["-c",str(cmd)]):
    exec(compile(command,"launcher","exec"),{})
