"""Independent offline reference with the official Transformers architecture."""
import os
os.environ["HF_HUB_OFFLINE"]="1"
import sys,json
from pathlib import Path
from model import verify,IDS,PROMPT,NEW
import torch
from tokenizers import Tokenizer
from transformers import LlamaConfig,LlamaForCausalLM
from safetensors.torch import load_file

root=Path(sys.argv[1])
verify(root)
torch.set_num_threads(1)
tok=Tokenizer.from_file(str(root/"tokenizer.json"))
assert tok.encode(PROMPT).ids==IDS
cfg=LlamaConfig.from_json_file(str(root/"config.json"))
cfg._attn_implementation="eager"
net=LlamaForCausalLM(cfg)
state=load_file(str(root/"model.safetensors"))
missing,unexpected=net.load_state_dict(state,strict=False)
assert not unexpected and set(missing)=={"lm_head.weight"}
net.tie_weights()
net.eval()
seq=list(IDS)
with torch.inference_mode():
    for i in range(NEW):
        out=net(torch.tensor([seq]),use_cache=False)
        seq.append(int(out.logits[0,-1].argmax()))
print(json.dumps(dict(ids=seq[len(IDS):],text=tok.decode(seq))))
