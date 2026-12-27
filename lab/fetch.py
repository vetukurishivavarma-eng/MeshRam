"""Explicit opt-in download to a new cloud test directory."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import urllib.request
from model import REPO,REV,HASH,verify

sizes={"README.md":16384,"model.safetensors":269060552,"config.json":8192,"tokenizer.json":3000000}
cli=argparse.ArgumentParser(description="Fetch pinned SmolLM2-135M for the isolated cloud benchmark")
cli.add_argument("--download-272MB",action="store_true",required=True)
cli.add_argument("destination",type=Path)
dest=cli.parse_args().destination
dest.mkdir(exist_ok=False)
if shutil.disk_usage(dest).free<512*2**20:
    raise SystemExit("Insufficient storage")
for name,digest in HASH.items():
    h=hashlib.sha256()
    tmp=dest/(name+".part")
    try:
        with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{REV}/{name}",timeout=120) as r, tmp.open("xb") as out:
            if not r.geturl().startswith("https://"):
                raise ValueError("HTTPS required")
            while data:=r.read(65536):
                if out.tell()+len(data)>sizes[name]:
                    raise ValueError("Oversize file")
                h.update(data)
                out.write(data)
        if h.hexdigest()!=digest:
            raise ValueError("Checksum mismatch")
        os.replace(tmp,dest/name)
    finally:
        tmp.unlink(missing_ok=True)
verify(dest)
