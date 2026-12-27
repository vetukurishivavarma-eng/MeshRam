import ctypes
import os
import platform
import runpy
import shutil
import subprocess
import sys

def guard():
    state=(ctypes.c_uint64*8)()
    state[0]=ctypes.sizeof(state)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
        sys.exit("Memory sensor unavailable")
    free=state[2]//2**20
    disk=shutil.disk_usage(".").free//2**20
    if free<1100 or disk<512:
        sys.exit(f"Free RAM {free}/1100 MiB required. Temporary drive free {disk}/512 MiB required.")

if sys.platform!="win32" or platform.machine().lower()!="amd64" or sys.version_info[:2]!=(3,12) or sys.maxsize<2**32 or ctypes.windll.shell32.IsUserAnAdmin():
    sys.exit("Use Windows x64 with non-admin Python 3.12.")
if not os.path.isfile(sys.argv[1]) or os.path.getsize(sys.argv[1])!=129572792:
    sys.exit("Place Story-Windows.bin beside this CMD and verify size.")
for name in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
    os.environ[name]="1"
guard()
print("MeshRAM Story | SmolLM2-135M | Apache 2.0 | 16 tokens. Ctrl+C to stop.")
print("Offline setup extracts five hash-checked Python wheels to a temporary directory.")
print("Only the local Wi-Fi connection is used for pairing and compute.")
if input("Type SETUP to continue: ")!="SETUP":
    sys.exit()
guard()
os.environ["PIP_CONFIG_FILE"]=os.devnull
subprocess.run([sys.executable,"-I","-m","pip","--isolated","install","--target","deps",
    "--only-binary=:all:","--no-compile","--no-cache-dir","--require-hashes",
    "--disable-pip-version-check","--no-index","--find-links","wheels","-r","windows.lock"],check=True)
guard()
sys.path.insert(0,os.path.abspath("deps"))
sys.path.insert(0,os.getcwd())
runpy.run_path("coordinator.py",run_name="__main__")
