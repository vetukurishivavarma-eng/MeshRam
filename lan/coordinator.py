"""One consented LAN challenge per run. No HTTP, discovery, RPC or commands."""
import datetime
import sys
import ctypes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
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

PORT=48571
RANGES=[ipaddress.ip_network(v) for v in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")]
PATTERNS=("1111110","0110000","1101101","1111001","0110011",
          "1011011","1011111","1110000","1111111","1111011")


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


def verify(seed,size,samples,results):
    # Stream one row. Each input coefficient covers a run of 256 features.
    stream=Cipher(algorithms.AES(seed),modes.CTR(bytes(16))).encryptor()
    zeros=bytes(4096)
    for row in range(size*256):
        if row%1024==0:
            samples.append(host_sample())
        weights=stream.update(zeros)
        partial=[sum(weights[k:k+256])-32768 for k in range(0,4096,256)]
        for x,output in results:
            expected=max(0,sum(a*b for a,b in zip(x,partial)))
            if struct.unpack_from(">i",output,row*4)[0]!=expected:
                raise ValueError("layer mismatch")


def offload(s,size,show):
    samples=[host_sample()]
    seed=secrets.token_bytes(16)
    start=time.perf_counter_ns()
    s.sendall(seed)
    allocated,initial,free=struct.unpack(">IQQ",read(s,20))
    if allocated!=size*M:
        raise ValueError("wrong allocation")
    show(f"Phone reports {allocated:,} weight bytes allocated in {(time.perf_counter_ns()-start)/1e6:.1f} ms including network")
    show(f"Before allocation: phone heap {initial/M:.1f} MiB, phone free {free/M:.1f} MiB")
    results=[]
    for i in range(3):
        if i:
            time.sleep(1)
        samples.append(host_sample())
        x=bytes(secrets.randbelow(8)+1 for _ in range(16))
        label=secrets.randbelow(10)
        features=bytes((90 if bit=="1" else 0)+secrets.randbelow(11) for bit in PATTERNS[label])
        start=time.perf_counter_ns()
        s.sendall(x+features)
        packet=read(s,68+size*1024)
        elapsed=(time.perf_counter_ns()-start)/1e6
        ns,heap,avail,held=struct.unpack_from(">QQQI",packet)
        if held!=allocated or heap<held or ns>12_000_000_000:
            raise ValueError("invalid sample")
        logits=struct.unpack_from(">10i",packet,len(packet)-40)
        if max(range(10),key=logits.__getitem__)!=label:
            raise ValueError("digit mismatch")
        results.append((x,packet[28:-40]))
        show(f"Pass {i+1}: held {held:,} B | phone heap {heap/M:.1f} MiB | free {avail/M:.1f} MiB | phone {ns/1e6:.2f} ms | round trip {elapsed:.2f} ms | digit {label}")
    start=time.perf_counter_ns()
    verify(seed,size,samples,results)
    samples.append(host_sample())
    show(f"Streamed verification {(time.perf_counter_ns()-start)/1e6:.1f} ms | laptop coordinator RSS start {samples[0][0]/M:.1f} MiB, sampled peak {max(r for r,_ in samples)/M:.1f} MiB | lowest free {min(f for _,f in samples)/M:.1f} MiB")
    s.sendall(bytes([1]))
    show(f"VERIFIED {3*size*256:,} layer outputs and 3 digit labels | application bytes 86 sent, {27+3*(68+size*1024)} received")
    show("One session complete. Restart the CMD for each new test. No Windows memory added.")


def serve(addr,ask=input,show=print):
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
            limit=threading.Timer(100,abort)
            limit.daemon=True
            limit.start()
            try:
                mode=read(s,1)[0]
                code=read(s,6)
                if mode not in (4,8,16,32,64) or not code.isdigit():
                    raise ValueError("bad request")
                show(f"Phone {peer} requests three passes on {mode} MiB of phone weights plus three synthetic digit predictions.")
                answer=ask("Approve by entering the six digits on YOUR phone within 40 seconds, or Enter to cancel: ")
                if not secrets.compare_digest(answer.encode(),code):
                    raise ValueError("rejected")
                s.settimeout(15)
                offload(s,mode,show)
            finally:
                limit.cancel()


if __name__=="__main__":
    try:
        print("MeshRAM LAN | One phone, one task. Ctrl+C stops. Use only trusted private Wi-Fi.")
        print("Find the Wi-Fi IPv4 address with ipconfig. Never use a VPN or public adapter.")
        addr=ipaddress.IPv4Address(input("Laptop Wi-Fi IPv4: ").strip())
        if not any(addr in net for net in RANGES):
            raise ValueError("private IPv4 only")
        host_sample()
        serve(addr)
    except (OSError,EOFError,KeyboardInterrupt,ValueError):
        raise SystemExit("Stopped or unverified. Check Wi-Fi address, private firewall, pairing and time limits.")
