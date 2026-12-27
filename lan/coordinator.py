"""One consented LAN challenge per run. No HTTP, discovery, RPC or commands."""
import datetime
import sys
import ctypes
import hashlib,json
import ipaddress
import secrets
import socket
import ssl
import struct
import tempfile
import threading
import time
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec

PORT=48572
RANGES=[ipaddress.ip_network(v) for v in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")]


def context(addr):
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"MeshRAM LAN")])
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name)
          .public_key(key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now-datetime.timedelta(minutes=2))
          .not_valid_after(now+datetime.timedelta(minutes=6))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(addr)]),False)
          .sign(key,hashes.SHA256()))
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_3
    ctx.num_tickets=0
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"session.pem"
        path.write_bytes(cert.public_bytes(serialization.Encoding.PEM)+key.private_bytes(
            serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        ctx.load_cert_chain(path)
    return ctx,cert.fingerprint(hashes.SHA256()).hex().upper()


def read(sock,n):
    buf=bytearray()
    while len(buf)<n:
        part=sock.recv(n-len(buf))
        if not part:
            raise ValueError("short reply")
        buf.extend(part)
    return bytes(buf)


M=1<<20


def host_sample():
    if sys.platform=="win32":
        # PROCESS_MEMORY_COUNTERS: two DWORD fields then eight SIZE_T values.
        counters=(ctypes.c_size_t*9)()
        counters[0]=ctypes.sizeof(counters)
        state=(ctypes.c_uint64*8)()
        state[0]=ctypes.sizeof(state)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(counters),ctypes.sizeof(counters)):
            raise OSError("Working set sensor")
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
            raise OSError("RAM sensor")
        available,rss=state[2],counters[2]
    else:
        def kb(file,label):
            return next(int(line.split()[1])*1024 for line in Path(file).read_text().splitlines() if line.startswith(label))
        available,rss=kb("/proc/meminfo","MemAvailable:"),kb("/proc/self/status","VmRSS:")
    if available<512*M:
        raise ValueError("memory pressure")
    return rss,available


HOST_HASH="50ef91f60bc950e7ac8d7a7671f9a755dd9629a407ce76158193d1ada0a21fc4"
EXPECTED=[665,436,253,1838,8180,3365,14176,30,2306,4161,281,253,2066,2291,351,874]


def check_file(path):
    if not path.is_file() or path.stat().st_size!=129572792:
        raise ValueError("Put Story-Windows.bin beside the CMD. Check file size.")
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=HOST_HASH:
            raise ValueError("wrong shard")


def decode(path,ids):
    with path.open("rb") as f:
        f.seek(30536+127426176)
        vocab=json.loads(f.read(2104556))["model"]["vocab"]
    chars=list(range(33,127))+list(range(161,173))+list(range(174,256))
    inverse={chr(c):c for c in chars}
    inverse.update({chr(256+i):c for i,c in enumerate(c for c in range(256) if c not in chars)})
    tokens={n:t for t,n in vocab.items() if n in ids}
    return bytes(inverse[c] for i in ids for c in tokens[i]).decode("utf8")


def safe(load=False):
    sample=host_sample()
    if sample[1]<(1100 if load else 768)*M or sample[0]>448*M:
        raise ValueError("memory guard")
    if not load and sample[1]<896*M:
        for _ in range(12):
            time.sleep(.25)
            sample=host_sample()
            if sample[1]<768*M:
                raise ValueError("memory guard")
            if sample[1]>=960*M:
                return sample
        raise ValueError("memory pause expired")
    return sample


def offload(s,path,show):
    import numpy as np
    from model import Decoder,IDS,STEPS,PROMPT
    check_file(path)
    samples=[safe(True)]
    start=time.perf_counter()
    s.sendall(bytes([4]))
    decoder=Decoder(None,0,10,shard=path)
    if read(s,1)!=bytes([4]):
        raise ValueError("worker not ready")
    samples.append(safe())
    show(f"Both shards ready in {time.perf_counter()-start:.2f} s. Prompt: {PROMPT}")
    output=[]
    stamps=[]
    phone=[]
    start=time.perf_counter()
    for step in range(STEPS):
        samples.append(safe())
        x=decoder.forward(decoder.embed(IDS[step] if step<len(IDS) else output[-1]))
        sent=time.perf_counter()
        s.sendall(x.astype("<f4",copy=False).tobytes())
        data=read(s,2328)
        now=time.perf_counter()
        elapsed,heap,available=struct.unpack_from(">QQQ",data)
        if elapsed>15_000_000_000:
            raise ValueError("invalid timing")
        phone.append((elapsed/1e6,heap/M,available/M,(now-sent)*1000))
        y=np.frombuffer(data,dtype="<f4",offset=24)
        if not np.isfinite(y).all() or np.max(np.abs(y))>1e5:
            raise ValueError("bad activation")
        if step>=len(IDS)-1:
            token=decoder.greedy(y)
            if token!=EXPECTED[len(output)]:
                raise ValueError("reference mismatch")
            output.append(token)
            stamps.append(time.perf_counter())
            show(f"Token {len(output)}/16 | ID {token}")
    text=decode(path,IDS+output)
    samples.append(safe())
    s.sendall(bytes([1]))
    show(f"VERIFIED 16/16 tokens | {text}")
    show(f"First token {(stamps[0]-start)*1000:.1f} ms | decode {15/(stamps[-1]-stamps[0]):.2f} tokens/s | mean exchange {sum(p[3] for p in phone)/20:.1f} ms")
    show(f"Coordinator sampled peak RSS {max(p[0] for p in samples)/M:.1f} MiB | min available {min(p[1] for p in samples)/M:.1f} MiB")
    show(f"Worker sampled heap {max(p[1] for p in phone):.1f} MiB plus 135.0 MiB file mapping | min available {min(p[2] for p in phone):.1f} MiB | compute {sum(p[0] for p in phone)/1000:.2f} s")
    show("Application bytes 46,082 sent and 46,568 received. Restart CMD for another run.")


def serve(addr,path,ask=input,show=print):
    ctx,fp=context(addr)
    with socket.socket() as listener:
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        listener.bind((str(addr),PORT))
        listener.listen(1)
        listener.settimeout(120)
        show(f"Phone destination {addr}  |  Waiting up to 120 seconds")
        show("Compare ALL groups on your phone before accepting")
        show(" ".join(fp[i:i+4] for i in range(0,64,4)))
        raw,(peer,_)=listener.accept()
    with raw:
        if ipaddress.ip_address(peer) not in ipaddress.ip_network(f"{addr}/24",strict=False):
            raise ValueError("wrong subnet")
        raw.settimeout(50)
        with ctx.wrap_socket(raw,server_side=True) as s:
            def abort():
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            limit=threading.Timer(165,abort)
            limit.daemon=True
            limit.start()
            try:
                mode=read(s,1)[0]
                code=read(s,6)
                if mode!=4 or not code.isdigit():
                    raise ValueError("bad request")
                show(f"Phone {peer} requests one SmolLM2-135M run (16 tokens, phone layers 10-29).")
                answer=ask("Approve by entering the six digits on YOUR phone within 40 seconds, or Enter to cancel: ")
                if not secrets.compare_digest(answer.encode(),code):
                    raise ValueError("rejected")
                s.settimeout(15)
                offload(s,path,show)
            finally:
                limit.cancel()


if __name__=="__main__":
    try:
        print("MeshRAM LAN | One phone, one task. Ctrl+C stops. Use only trusted private Wi-Fi.")
        print("Find the Wi-Fi IPv4 address with ipconfig. Never use a VPN or public adapter.")
        addr=ipaddress.IPv4Address(input("Laptop Wi-Fi IPv4: ").strip())
        if not any(addr in net for net in RANGES):
            raise ValueError("private IPv4 only")
        path=Path(sys.argv[1])
        check_file(path)
        safe(True)
        serve(addr,path)
    except ValueError as e:
        raise SystemExit("Stopped: "+str(e))
    except (OSError,EOFError,KeyboardInterrupt):
        raise SystemExit("Stopped or unverified. Check Wi-Fi address, private firewall, pairing and time limits.")
