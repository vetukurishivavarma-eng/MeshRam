"""Run in isolated fresh processes. Retain raw samples, not only the medians."""
import json
from pathlib import Path
import statistics
import subprocess
import sys

root=Path(sys.argv[1]).resolve()
script=Path(__file__).with_name("bench.py")
runs=[]
modes=["local","split","delay","static","guard"]
for mode in modes+list(reversed(modes))+modes[2:]+modes[:2]+["drop","persistent","hard"]:
    output=subprocess.check_output([sys.executable,str(script),str(root),mode],timeout=75,text=True)
    row=json.loads(output)
    print(mode,row["status"],row.get("tokens_s",row.get("reason")),flush=True)
    if mode in modes:
        assert row["status"]=="ok" and row["matched"]
        roles=[row["host"]]+([row["worker"]] if mode!="local" else [])
        assert all(s["loads"]==1 and s["position"]==20 for s in roles)
        assert row["app_bytes"]==(0 if mode=="local" else 92160)
        if mode=="guard":
            assert all(len(s["paused"])==1 and s["paused"][0]["elapsed_ms"]>=300
                       and not s["exposed_boundaries"] for s in roles)
        elif mode=="static":
            assert all(s["exposed_boundaries"]>=1 for s in roles)
    else:
        assert row["status"]=="stopped"
        assert row["committed"]=={"drop":5,"persistent":2,"hard":2}[mode]
        assert row["ids"]==runs[0]["ids"][:row["committed"]]
        assert row["reason"]==dict(drop="disconnected",persistent="pause deadline",hard="critical synthetic pressure")[mode]
    runs.append(row)
for mode in modes:
    samples=[r for r in runs if r["mode"]==mode]
    med=lambda fn:round(statistics.median(fn(s) for s in samples),3)
    print(mode,med(lambda s:s["host"]["rss_peak_sample"]/2**20),
          med(lambda s:s["worker"]["rss_peak_sample"]/2**20) if mode!="local" else 0,
          *[med(lambda s:s[k]) for k in ("ttft_ms","tokens_s","max_gap_ms","probe_p95_ms")],
          med(lambda s:s.get("tls_bytes",0)))
Path(sys.argv[2]).write_text(json.dumps(runs,indent=2)+"\n")
