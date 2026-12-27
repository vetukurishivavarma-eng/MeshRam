"""Loopback test, using the same Java inference code with a desktop JVM."""
import ipaddress,os,subprocess,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"lab"))
import coordinator as c
root=Path(sys.argv[1])
host=root/"Story-Windows.bin"
phone=root/"Story-Phone.bin"
c.check_file(host)

def exercise(mode,classes):
    children=[]
    def show(line):
        if len(line)==79 and all(ch in "0123456789ABCDEF " for ch in line):
            fp=line.replace(" ","") if mode!="mismatch" else "0"*64
            file=phone if mode!="badfile" else host
            children.append(subprocess.Popen(["java","-Xmx64m","-cp",classes,"dev.meshram.lan.Probe",mode,fp,str(file)],
                                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
        elif mode in ("normal","pause"):
            print(line,flush=True)
    def approve(prompt):
        code=children[0].stdout.readline().strip()
        assert len(code)==6 and code.isdigit()
        return code if mode!="wrong" else str((int(code)+1)%1000000).zfill(6)
    valid=mode in ("normal","pause")
    try:
        c.serve(ipaddress.IPv4Address("127.0.0.1"),host,approve,show)
        assert valid
    except (OSError,ValueError):
        assert not valid
    finally:
        if children:
            out,err=children[0].communicate(timeout=20)
            if valid and err:print(err)
    assert ("Laptop verified" in out)==valid and (children[0].returncode==0)==valid,err
    print(mode,"PASS",flush=True)

with tempfile.TemporaryDirectory() as classes:
    subprocess.run(["java","-jar",os.environ["ECJ"],"-proc:none","-1.8","-d",classes,
                    "Story.java","Worker.java","Probe.java"],check=True)
    for mode in ("normal","pause","pressure","drop","badfile","wrong","mismatch"):
        exercise(mode,classes)
