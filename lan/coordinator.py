"""One consented LAN challenge per run. No HTTP, discovery, RPC or commands."""
import datetime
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

PORT=48570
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


def challenge(mode):
    if mode==1:
        return bytes(b%10 for b in secrets.token_bytes(2048)),None
    label=secrets.randbelow(10)
    return bytes((90 if bit=="1" else 0)+secrets.randbelow(11) for bit in PATTERNS[label]),label


def expected(data,label):
    if label is not None:
        return bytes([label])
    return struct.pack(">1024H",*(sum(data[i*32+k]*data[1024+k*32+j] for k in range(32))
                                  for i in range(32) for j in range(32)))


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
                if mode not in (1,2) or not code.isdigit():
                    raise ValueError("bad request")
                show(f"Phone {peer} requests "+("one 32 x 32 matrix product" if mode==1 else "one synthetic digit classification"))
                answer=ask("Approve by entering the six digits on YOUR phone within 40 seconds, or Enter to cancel: ")
                if not secrets.compare_digest(answer.encode(),code):
                    raise ValueError("rejected")
                s.settimeout(8)
                data,label=challenge(mode)
                start=time.perf_counter_ns()
                s.sendall(data)
                ns=struct.unpack(">Q",read(s,8))[0]
                result=read(s,2048 if mode==1 else 1)
                elapsed=(time.perf_counter_ns()-start)/1e6
                ok=result==expected(data,label) and ns<=8_000_000_000
                s.sendall(bytes([int(ok)]))
                if not ok:
                    raise ValueError("unverified result")
                show("VERIFIED "+("1024/1024 cells" if mode==1 else f"digit {label}"))
                show(f"Phone reports {ns/1e6:.4f} ms | round trip {elapsed:.2f} ms | application bytes {len(data)+1} sent, {len(result)+15} received")
            finally:
                limit.cancel()


if __name__=="__main__":
    try:
        print("MeshRAM LAN | One phone, one task. Ctrl+C stops. Use only trusted private Wi-Fi.")
        print("Find the Wi-Fi IPv4 address with ipconfig. Never use a VPN or public adapter.")
        addr=ipaddress.IPv4Address(input("Laptop Wi-Fi IPv4: ").strip())
        if not any(addr in net for net in RANGES):
            raise ValueError("private IPv4 only")
        serve(addr)
    except (OSError,EOFError,KeyboardInterrupt,ValueError):
        raise SystemExit("Stopped or unverified. Check Wi-Fi address, private firewall, pairing and time limits.")
