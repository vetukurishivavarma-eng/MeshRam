"""Fit a small softmax model to synthetic seven-segment displays. No external data."""
import math,random
from pathlib import Path

patterns = ["1111110","0110000","1101101","1111001","0110011",
            "1011011","1011111","1110000","1111111","1111011"]
rng=random.Random(51)
weights=[[0.0]*8 for _ in patterns]
for step in range(16000):
    label=rng.randrange(10)
    x=[rng.randint(80,100) if bit=="1" else rng.randint(0,20) for bit in patterns[label]]+[100]
    scores=[math.exp(sum(a*b for a,b in zip(w,x))/100) for w in weights]
    total=sum(scores)
    for i,w in enumerate(weights):
        for j,v in enumerate(x):
            w[j]+=0.001*v*((i==label)-scores[i]/total)
flat=[round(a*1000) for row in weights for a in row]
Path("Digits.java").write_text("package dev.meshram.lan;\nfinal class Digits {\n    static final int[] W = {"+
    ",".join(map(str,flat))+"};\n}\n")
