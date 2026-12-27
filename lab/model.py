"""Fixed SmolLM2-135M decoder. No remote code, generation options or downloads."""
import hashlib
import json
from pathlib import Path
import numpy as np

REPO = "HuggingFaceTB/SmolLM2-135M"
REV = "93efa2f097d58c2a74874c7e644dbc9b0cee75a2"
HASH = {
    "model.safetensors":"80521b40281d6ce74e35c9282c22539e75aa0ac8578892b2a59955ef78d55da1",
    "config.json":"1d556eab73b69c7f11f64c557a2f9c6f440bd4c6b89bb2584a6b498c92603843",
    "tokenizer.json":"9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
    "README.md":"d1ba68cae64a89b6b434b11526e6e2271ee5ffd2c914ec35ed515f9d84c6085c",
}
PROMPT="Once upon a time,"
IDS=[6403,1980,253,655,28]
NEW=16
STEPS=len(IDS)+NEW-1
WIDTH=576
CUT=10


def verify(root):
    for name,digest in HASH.items():
        with (Path(root)/name).open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:
                raise ValueError(f"Wrong file: {name}")


def norm(x,weight):
    return weight*(x/np.sqrt(np.mean(x*x)+np.float32(1e-5)))


class Decoder:
    def __init__(self,root,start,end,shard=None):
        self.layers=range(start,end)
        self.position=0
        self.weights={}
        self.cache=np.empty((end-start,2,3,STEPS,64),dtype=np.float32)
        self.freq=np.float32(100000)**(-np.arange(32,dtype=np.float32)/32)
        with (shard if shard else Path(root)/"model.safetensors").open("rb") as f:
            n=int.from_bytes(f.read(8),"little")
            if n!=30528:
                raise ValueError("Wrong header")
            entries=json.loads(f.read(n))
            for key,info in entries.items():
                if key=="__metadata__":
                    continue
                if key.startswith("model.layers."):
                    if int(key.split(".")[2]) not in self.layers:
                        continue
                elif start!=0:
                    continue
                if info["dtype"]!="BF16":
                    raise ValueError("Wrong dtype")
                a,b=info["data_offsets"]
                f.seek(n+8+a)
                arr=np.empty((b-a)//2,dtype="<u4")
                for offset in range(0,arr.size,65536):
                    dst=arr[offset:offset+65536]
                    dst[:]=np.frombuffer(f.read(dst.size*2),dtype="<u2")
                    dst <<= 16
                self.weights[key]=arr.view("<f4").reshape(info["shape"])
        self.weight_bytes=sum(x.nbytes for x in self.weights.values())

    def forward(self,x):
        p=self.position
        if p>=STEPS:
            raise ValueError("context exhausted")
        angle=self.freq*p
        c,s=np.cos(angle),np.sin(angle)
        def rotate(v):
            a,b=np.split(v.reshape(-1,64),2,axis=-1)
            return np.concatenate((a*c-b*s,b*c+a*s),axis=-1)
        for i,layer in enumerate(self.layers):
            prefix=f"model.layers.{layer}."
            def w(suffix):
                return self.weights[prefix+suffix+".weight"]
            y=norm(x,w("input_layernorm"))
            q=rotate(w("self_attn.q_proj")@y).reshape(3,3,64)
            k,v=self.cache[i]
            k[:,p]=rotate(w("self_attn.k_proj")@y)
            v[:,p]=(w("self_attn.v_proj")@y).reshape(3,64)
            scores=q@k[:,:p+1].transpose(0,2,1)/8
            prob=np.exp(scores-scores.max(axis=-1,keepdims=True))
            prob/=prob.sum(axis=-1,keepdims=True)
            x=x+w("self_attn.o_proj")@(prob@v[:,:p+1]).reshape(-1)
            y=norm(x,w("post_attention_layernorm"))
            gate=w("mlp.gate_proj")@y
            x=x+w("mlp.down_proj")@((gate/(1+np.exp(-gate)))*(w("mlp.up_proj")@y))
        self.position+=1
        if not np.isfinite(x).all():
            raise ValueError("nonfinite activation")
        return x

    def embed(self,token):
        return self.weights["model.embed_tokens.weight"][token]

    def greedy(self,x):
        return int((self.weights["model.embed_tokens.weight"]@norm(x,self.weights["model.norm.weight"])).argmax())
