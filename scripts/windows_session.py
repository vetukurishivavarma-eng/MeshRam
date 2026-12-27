"""Run exclusively inside a fresh verified extraction. Requires Windows x64 Python 3.12."""
import ctypes
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent
os.chdir(root)
if sys.platform != "win32" or sys.version_info[:2] != (3,12) or platform.machine().lower()!="amd64" or sys.maxsize<2**32:
    sys.exit("Use 64-bit Windows and official x64 Python 3.12.")
if ctypes.windll.shell32.IsUserAnAdmin():
    sys.exit("Use a non-elevated terminal.")
if shutil.disk_usage(root).free < 2*2**30:
    sys.exit("Allow 2 GiB free for temporary installation.")
print("MeshRAM private alpha 3 | Windows CPU | llama.cpp b12584")
print("This foreground session installs hash-pinned PyPI wheels and the verified CPU runtime in a temporary folder.")
print("No startup task or admin access. Model downloads need separate consent. Ctrl+C stops the session.")
if input("Type INSTALL to continue: ") != "INSTALL":
    sys.exit()
os.environ.pop("MESHRAM_LLAMA_DIR",None)
os.environ.pop("PYTHONPATH",None)
os.environ["PIP_CONFIG_FILE"]=os.devnull
subprocess.run([sys.executable,"-I","-m","venv","venv"],check=True)
python = str(root/"venv"/"Scripts"/"python.exe")
subprocess.run([python,"-I","-m","pip","--isolated","install","--index-url","https://pypi.org/simple",
                "--only-binary=:all:","--require-hashes","-r","windows.lock"],check=True)
subprocess.run([python,"-I","scripts/setup.py","--model","none"],check=True)
server = next((root/"runtime"/"llama").rglob("llama-server.exe"))
v = subprocess.run([server,"--version"],capture_output=True,timeout=20,text=True,check=True)
if "12584" not in v.stderr+v.stdout:
    sys.exit("Unexpected llama.cpp version")
print("Agent ready. Copy only your own ticket from the approved room.")
sys.exit(subprocess.call([python,"-E","-s","-m","meshram.agent"]))
