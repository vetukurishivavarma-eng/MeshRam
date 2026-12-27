import base64,hashlib,io,ipaddress,os,subprocess,tempfile,zipfile
from pathlib import Path
import coordinator as c

data=Path("MeshRAM-Offload.cmd").read_bytes()
blob=base64.b64decode(data.rsplit(b":LAN_DATA",1)[1])
assert hashlib.sha256(blob).hexdigest().encode() in data
with zipfile.ZipFile(io.BytesIO(blob)) as z:
    for name in z.namelist():
        if name.startswith("wheels/"):
            assert hashlib.sha256(z.read(name)).hexdigest() in Path("windows.lock").read_text()
        else:
            assert z.read(name)==Path(name).read_bytes()

def exercise(mode,classes):
    children=[]
    def show(line):
        if len(line)==79 and all(ch in "0123456789ABCDEF " for ch in line):
            fp=line.replace(" ","") if mode!="mismatch" else "0"*64
            children.append(subprocess.Popen(["java","-Xmx384m","-ea","-cp",classes,"dev.meshram.lan.Probe",mode,fp],
                                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
        elif mode.isdigit():
            print(line)
    def approve(prompt):
        code=children[0].stdout.readline().strip()
        assert len(code)==6 and code.isdigit()
        return code if mode!="wrong" else str((int(code)+1)%1000000).zfill(6)
    valid=mode.isdigit()
    original=c.read
    def altered(sock,n):
        b=original(sock,n)
        if mode=="corrupt" and n>4096:
            return b[:28]+bytes([b[28]^128])+b[29:]
        return b
    c.read=altered
    try:
        c.serve(ipaddress.IPv4Address("127.0.0.1"),approve,show)
        assert valid
    except (OSError,ValueError):
        assert not valid
    finally:
        c.read=original
    child=children[0]
    out,err=child.communicate(timeout=10)
    assert ("Laptop verified" in out)==valid and (child.returncode==0)==valid,err
    print(mode,"PASS")

with tempfile.TemporaryDirectory() as classes:
    subprocess.run(["java","-jar",os.environ["ECJ"],"-proc:none","-1.8","-d",classes,
                    "Digits.java","Worker.java","Probe.java"],check=True)
    for mode in ("4","8","16","32","64","wrong","mismatch","unsafe","pressure","disconnect","corrupt"):
        exercise(mode,classes)
