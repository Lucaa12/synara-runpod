"""Build-time helper: install everything pip-able that the manifests will ask for, so a fresh pod only has to confirm it.

Run in the Docker image build (system python). Never fatal: anything skipped here is installed by Studio at runtime."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/synara-studio")
PINS = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/torch-pins.txt")


def lines(text):
    return [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]


want = []
for mf in sorted((ROOT / "manifests").glob("*/manifest.json")):
    m = json.loads(mf.read_text())
    for p in m.get("packages", []):
        want += p.get("pip", [])
    for n in m.get("nodes", []):
        if not n.get("requirements"):
            continue
        if n.get("bundled") and (mf.parent / n["bundled"] / "requirements.txt").is_file():
            want += lines((mf.parent / n["bundled"] / "requirements.txt").read_text())
        elif n.get("repo") and "Lucaa12/synara-core" not in n["repo"]:
            with tempfile.TemporaryDirectory() as t:
                rc = subprocess.run(["git", "clone", "-q", "--depth", "1", n["repo"], t]).returncode
                r = Path(t) / "requirements.txt"
                if rc == 0 and r.is_file():
                    want += lines(r.read_text())
                else:
                    print(f"prebake: skipped {n['repo']}")
want = sorted(set(want))
print("prebake: installing", len(want), "requirement lines")
with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
    f.write("\n".join(want) + "\n")
rc = subprocess.run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-c", str(PINS), "-r", f.name]).returncode
print("prebake: pip exit", rc, "(non-zero is tolerated; Studio retries at runtime)")
