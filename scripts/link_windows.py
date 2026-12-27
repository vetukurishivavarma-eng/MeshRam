import ctypes
import os
import platform
import shutil
import subprocess
import sys
import time

if sys.platform!="win32" or sys.version_info[:2]!=(3,12) or platform.machine().lower()!="amd64" or sys.maxsize<2**32 or ctypes.windll.shell32.IsUserAnAdmin():
    sys.exit("Use non-admin x64 Windows Python 3.12.")
def check(ram, drive):
    state = (ctypes.c_uint64*8)()
    state[0] = ctypes.sizeof(state)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
        sys.exit("Memory sensor unavailable")
    free = state[2]//2**20
    disk = shutil.disk_usage(".").free//2**20
    if free < ram or disk < drive:
        sys.exit(f"Available RAM {free} MiB, required {ram} MiB. Temporary drive free {disk} MiB, required {drive} MiB.")

print("MeshRAM Link Test | CONNECTION ONLY | 5 encrypted echoes, no inference. Ctrl+C stops.")
print("Temporary hash-verified PyPI wheels. No admin, startup, llama runtime or model.")
check(704,768)
if input("Type INSTALL for this session: ")!="INSTALL":
    sys.exit()
os.environ["PIP_CONFIG_FILE"]=os.devnull
check(704,768)
with subprocess.Popen([sys.executable,"-I","-m","pip","--isolated","install","--target","deps","--no-cache-dir","--no-compile","--only-binary=:all:","--require-hashes","--index-url","https://pypi.org/simple","-r","link.lock"]) as proc:
    try:
        while proc.poll() is None:
            check(512,64)
            time.sleep(.3)
        if proc.returncode:
            sys.exit("Setup failed")
    finally:
        if proc.poll() is None:
            proc.kill()
check(608,64)
sys.path.insert(0,os.path.abspath("deps"))
sys.path.insert(0,os.getcwd())
import runpy
runpy.run_path("link_test.py",run_name="__main__")
