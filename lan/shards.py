"""Offline conversion of the pinned Apache 2.0 checkpoint into two flat data files."""
import sys,hashlib,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"lab"))
from model import REV,REPO,verify
root,dest=map(Path,sys.argv[1:])
verify(root)
notice=(f"\nHugging Face {REPO} at {REV}. Modified for MeshRAM: split and reordered original BF16 weights, no retraining.\n".encode()+Path("MODEL-LICENSE.txt").read_bytes())
phone=dest/"Story-Phone.bin"
host=dest/"Story-Windows.bin"
with (root/"model.safetensors").open("rb") as f, phone.open("wb") as p, host.open("wb") as h:
    n=int.from_bytes(f.read(8),"little")
    meta=json.loads(f.read(n))
    base=8+n
    def copy(name,out):
        a,b=meta[name]["data_offsets"]
        f.seek(base+a)
        out.write(f.read(b-a))
    order=("input_layernorm","self_attn.q_proj","self_attn.k_proj","self_attn.v_proj",
           "self_attn.o_proj","post_attention_layernorm","mlp.gate_proj","mlp.up_proj","mlp.down_proj")
    for layer in range(10,30):
        for name in order:
            copy(f"model.layers.{layer}.{name}.weight",p)
    assert p.tell()==141603840
    p.write(notice)
    h.seek(base)
    items={}
    for name,info in meta.items():
        if name=="__metadata__" or (name.startswith("model.layers.") and int(name.split(".")[2])>=10):
            continue
        pos=h.tell()-base
        copy(name,h)
        items[name]=dict(info,data_offsets=[pos,h.tell()-base])
    assert h.tell()==base+127426176
    h.write((root/"tokenizer.json").read_bytes())
    h.write(notice)
    header=json.dumps(items,separators=(",",":")).encode()
    assert len(header)<n
    h.seek(0)
    h.write(n.to_bytes(8,"little")+header.ljust(n))
for path in (phone,host):
    with path.open("rb") as f:
        print(path.name,path.stat().st_size,hashlib.file_digest(f,"sha256").hexdigest())
