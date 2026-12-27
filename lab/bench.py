"""One fixed workload over a private inherited socket pair. No listener or download."""
import os
for name in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","BLIS_NUM_THREADS"):
    os.environ[name]="1"

import hashlib
import ipaddress
import json
import multiprocessing as mp
from pathlib import Path
import socket
import ssl
import sys
import threading
import time

import psutil
import numpy as np
from model import Decoder,CUT,IDS,NEW,STEPS,WIDTH,verify,REV
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"lan"))
from coordinator import context

M=1<<20
REFERENCE=[665,436,253,1838,8180,3365,14176,30,2306,4161,281,253,2066,2291,351,874]
CLOCK=time.monotonic
MODES=("local","split","delay","static","guard","drop","persistent","hard")
SIZE=WIDTH*4


class Stop(Exception):
    pass


class Channel:
    """Count TLS records in both directions, including handshake, excluding shutdown."""
    def __init__(self,sock,ctx,server):
        self.sock=sock
        sock.settimeout(6)
        self.rx,self.tx=ssl.MemoryBIO(),ssl.MemoryBIO()
        self.tls=ctx.wrap_bio(self.rx,self.tx,server_side=server)
        self.sent=self.received=0
        self.transfer(self.tls.do_handshake)

    def transfer(self,fn):
        while True:
            try:
                return fn()
            except ssl.SSLWantReadError:
                pass
            finally:
                if self.tx.pending:
                    b=self.tx.read()
                    self.sock.sendall(b)
                    self.sent+=len(b)
            b=self.sock.recv(8192)
            if not b:
                raise Stop("disconnected")
            self.received+=len(b)
            self.rx.write(b)

    def send(self,b):
        if len(b)!=SIZE or self.transfer(lambda:self.tls.write(b))!=SIZE:
            raise Stop("size")

    def receive(self):
        b=bytearray()
        while len(b)<SIZE:
            b.extend(self.transfer(lambda:self.tls.read(SIZE-len(b))))
        x=np.frombuffer(b,dtype="<f4")
        if not np.isfinite(x).all():
            raise Stop("bad activation")
        return x


class Guard:
    """Real memory floors always apply. Extra signals exist only in this lab."""
    def __init__(self,role,mode):
        self.role,self.mode=role,mode
        self.events=[]
        self.exposed=0
        self.trigger=None
        self.process=psutil.Process()
        self.peak=0
        self.minimum=2**64
        self.loads=0

    def sample(self):
        vm=psutil.virtual_memory()
        self.minimum=min(self.minimum,vm.available)
        self.peak=max(self.peak,self.process.memory_info().rss)
        if vm.available < (768 if self.role=="host" else 512)*M:
            raise Stop("critical memory")
        return vm.available/M

    def load(self,root,start,end):
        if self.sample()<2048:
            raise Stop("not enough free RAM in cloud lab")
        self.loads+=1
        self.d=Decoder(root,start,end)
        self.sample()

    def boundary(self):
        step=self.d.position
        started=CLOCK()
        stable=0
        paused=False
        while True:
            available=self.sample()
            now=CLOCK()
            if self.mode=="hard" and step==6 and self.role=="host":
                raise Stop("critical synthetic pressure")
            floor=1280 if self.role=="host" else 768
            source="real memory"
            caution=available<floor
            if self.mode in ("guard","static","persistent"):
                onset=6 if self.role=="host" else 12
                if step==onset and self.trigger is None:
                    self.trigger=now
                synthetic=self.trigger is not None and (self.mode=="persistent" or now-self.trigger<.30)
                if synthetic:
                    source="synthetic laptop memory" if self.role=="host" else "synthetic worker thermal"
                    if self.mode=="static" and not caution:
                        self.exposed+=1
                    else:
                        caution=True
            if not caution and not paused:
                return
            if not paused:
                paused=True
                self.events.append(dict(reason=source,position=step,kv_bytes=self.d.cache.nbytes,
                                        elapsed_ms=None))
            if now-started>2:
                raise Stop("pause deadline")
            stable=stable+1 if not caution and available>=floor+128 else 0
            if stable>=2:
                if self.d.position!=step:
                    raise Stop("checkpoint advanced")
                self.events[-1]["elapsed_ms"]=round((now-started)*1000,2)
                return
            time.sleep(.05)

    def report(self):
        self.sample()
        return dict(weights=self.d.weight_bytes,kv=self.d.cache.nbytes,loads=self.loads,
                    rss_peak_sample=self.peak,available_min_sample=self.minimum,
                    paused=self.events,exposed_boundaries=self.exposed,position=self.d.position)


def worker(sock,fp,root,mode,report):
    try:
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version=ssl.TLSVersion.TLSv1_3
        ctx.check_hostname=False
        ctx.verify_mode=ssl.CERT_NONE
        ch=Channel(sock,ctx,False)
        if hashlib.sha256(ch.tls.getpeercert(True)).hexdigest().upper()!=fp:
            raise Stop("certificate mismatch")
        guard=Guard("worker",mode)
        guard.load(root,CUT,30)
        report.send("ready")
        for step in range(STEPS):
            x=ch.receive()
            if mode=="drop" and step==9:
                return
            guard.boundary()
            y=guard.d.forward(x)
            guard.sample()
            ch.send(y.tobytes())
        report.send(guard.report())
    except (Stop,OSError) as e:
        report.send(str(e))
    finally:
        sock.close()
        report.close()


def probe(done,lags):
    # Scheduling proxy only. No desktop or synthetic memory exhaustion.
    while not done.is_set():
        start=CLOCK()
        if done.wait(.010):
            break
        lags.append(max(0,CLOCK()-start-.010)*1000)


def run(root,mode):
    verify(root)
    g=Guard("host",mode)
    if g.sample()<2048:
        raise Stop("cloud admission failed")
    parent=child=proc=ch=None
    output=[]
    result=dict(mode=mode,revision=REV)
    start=CLOCK()
    try:
        if mode!="local":
            ctx,fp=context(ipaddress.IPv4Address("127.0.0.1"))
            parent,child=socket.socketpair()
            spawn=mp.get_context("spawn")
            rx,tx=spawn.Pipe(duplex=False)
            proc=spawn.Process(target=worker,args=(child,fp,root,mode,tx))
            proc.start()
            tx.close()
            child.close()
            ch=Channel(parent,ctx,True)
        g.load(root,0,CUT if ch else 30)
        if ch and (not rx.poll(15) or rx.recv()!="ready"):
            raise Stop("worker refused")
        result["load_ms"]=round(1000*(CLOCK()-start),2)
        lags=[]
        done=threading.Event()
        thread=threading.Thread(target=probe,args=(done,lags),daemon=True)
        thread.start()
        stamps=[]
        start=CLOCK()
        try:
            for step in range(STEPS):
                if CLOCK()-start>30:
                    raise Stop("session timeout")
                g.boundary()
                x=g.d.forward(g.d.embed(IDS[step] if step<len(IDS) else output[-1]))
                if ch:
                    if mode in ("guard","static","delay"):
                        time.sleep(.019)
                    ch.send(x.tobytes())
                    x=ch.receive()
                    if mode in ("guard","static","delay"):
                        time.sleep(.019)
                if step>=len(IDS)-1:
                    output.append(g.d.greedy(x))
                    stamps.append(CLOCK())
                g.sample()
        finally:
            done.set()
            thread.join(1)
        if ch:
            if not rx.poll(3):
                raise Stop("missing worker report")
            result["worker"]=rx.recv()
            if not isinstance(result["worker"],dict):
                raise Stop("worker failed")
            result["tls_bytes"]=ch.sent+ch.received
        result.update(status="ok",ids=output,matched=output==REFERENCE,host=g.report(),
                      app_bytes=2*SIZE*STEPS if ch else 0,
                      ttft_ms=round(1000*(stamps[0]-start),2),
                      tokens_s=round((NEW-1)/(stamps[-1]-stamps[0]),3),
                      max_gap_ms=round(1000*max(np.diff(stamps)),2),
                      probe_p95_ms=round(float(np.percentile(lags,95)),3) if lags else None)
    except (Stop,OSError,EOFError) as e:
        result.update(status="stopped",reason=str(e),committed=len(output),ids=output)
    finally:
        if parent:
            parent.close()
        if child:
            child.close()
        if proc:
            proc.join(3)
            if proc.is_alive():
                proc.terminate()
                proc.join(2)
            rx.close()
    return result


if __name__=="__main__":
    root,mode=sys.argv[1:]
    if mode not in MODES:
        raise SystemExit("unknown fixed test")
    print(json.dumps(run(root,mode)))
