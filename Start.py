"""MeshRAM alpha room kit. Run from an extracted private copy."""
import os
from pathlib import Path
import subprocess
import sys

os.chdir(Path(__file__).resolve().parent)
os.umask(0o077)
python = Path(".env/Scripts/python.exe" if os.name == "nt" else ".env/bin/python")
print("MeshRAM  |  Two trusted laptops")
print("1  Install worker      2  Install coordinator with 0.5B model")
print("3  Create room         4  Join room")
choice = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] == "--selected" else input("Choose 1-4 or Enter to quit: ").strip()
if choice not in list("1234"):
    sys.exit()
if choice in ("1", "2"):
    if sys.version_info[:2] != (3, 12):
        sys.exit("Please use Python 3.12 for setup.")
    if input("Download dependencies and llama.cpp from the internet? Type YES: ") != "YES":
        sys.exit()
    subprocess.run([sys.executable, "-m", "venv", ".env"], check=True)
    subprocess.run([python, "-m", "pip", "install", "-r", "requirements-peer.txt"], check=True)
    subprocess.run([python, "scripts/setup.py", "--model", "none" if choice == "1" else "0.5b"], check=True)
    sys.exit()
if not python.exists():
    sys.exit("Run setup first.")
if Path(sys.prefix).resolve() != Path(".env").resolve():
    sys.exit(subprocess.call(
             [str(python.absolute()), "-u", "Start.py", "--selected", choice]))
from meshram.invite import launch
launch(choice == "3")
