"""Shared config + small helpers. Standard library only."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

VERSION = "0.1.0"

WORKSPACE = Path(os.environ.get("STUDIO_WORKSPACE", "/workspace"))
COMFY_DIR = Path(os.environ.get("COMFY_DIR", str(WORKSPACE / "ComfyUI")))
VENV_DIR = Path(os.environ.get("STUDIO_VENV", str(WORKSPACE / "venv")))
DATA_DIR = Path(os.environ.get("STUDIO_DATA", str(WORKSPACE / "studio")))
APP_DIR = Path(__file__).resolve().parent.parent
UI_DIR = Path(__file__).resolve().parent / "ui"

COMFY_PORT = int(os.environ.get("COMFY_PORT", "8188"))
STUDIO_PORT = int(os.environ.get("STUDIO_PORT", "8080"))
COMFY_REPO_DEFAULT = "https://github.com/Comfy-Org/ComfyUI.git"
BRAND = os.environ.get("STUDIO_BRAND", "Synara")


def manifest_dirs() -> list[Path]:
    dirs = [APP_DIR / "manifests", DATA_DIR / "manifests"]
    for extra in os.environ.get("STUDIO_MANIFEST_DIRS", "").split(os.pathsep):
        if extra.strip():
            dirs.append(Path(extra.strip()))
    return dirs


def venv_python() -> str:
    p = VENV_DIR / "bin" / "python"
    return str(p)


# --------------------------------------------------------------------------- io

_io_lock = threading.RLock()


def read_json(path: Path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path: Path, data, private: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with _io_lock:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
        if private:
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)


def human(n: float | int | None) -> str:
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or unit == "TB":
            if unit in ("B", "KB"):
                return f"{n:.0f} {unit}"
            return f"{n:.2f} {unit}" if unit == "GB" else f"{n:.1f} {unit}"
        n /= 1000.0
    return f"{n:.1f} TB"


_SIZE_RE = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*([kmgt]?i?b?)\s*$", re.I)


def parse_size(v) -> int | None:
    """'13.14 GB' -> bytes (decimal, matching what Hugging Face shows). None/'unknown' -> None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = _SIZE_RE.match(str(v))
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2).lower()
    binary = "i" in unit
    unit = unit.replace("i", "").replace("b", "")
    pow_ = {"": 0, "k": 1, "m": 2, "g": 3, "t": 4}[unit]
    base = 1024 if binary else 1000
    return int(num * (base ** pow_))


def sha256_file(path: Path, limit: int | None = None) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_text(s: str) -> str:
    import hashlib

    return hashlib.sha256(s.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ settings

class Settings:
    """Tokens and prefs persisted on the volume (chmod 600). Env vars act as defaults."""

    ENV = {
        "hf_token": ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"),
        "civitai_token": ("CIVITAI_TOKEN",),
        "github_token": ("GITHUB_TOKEN",),
    }

    def __init__(self):
        self.path = DATA_DIR / "settings.json"

    def _load(self) -> dict:
        return read_json(self.path, {}) or {}

    def get(self, name: str, default=None):
        val = self._load().get(name)
        if val:
            return val
        for env in self.ENV.get(name, ()):
            if os.environ.get(env):
                return os.environ[env]
        return default

    def update(self, **kw) -> None:
        cur = self._load()
        for k, v in kw.items():
            if v is None:
                continue
            if v == "":
                cur.pop(k, None)
            else:
                cur[k] = v
        write_json(self.path, cur, private=True)

    def public(self) -> dict:
        return {
            "hf_token": bool(self.get("hf_token")),
            "civitai_token": bool(self.get("civitai_token")),
            "github_token": bool(self.get("github_token")),
            "auto_start": self._load().get("auto_start", True),
        }


settings = Settings()


class State:
    """Install bookkeeping (what hash of requirements was installed, file hashes, resolved commits)."""

    def __init__(self):
        self.path = DATA_DIR / "state.json"
        self.lock = threading.RLock()

    def all(self) -> dict:
        return read_json(self.path, {}) or {}

    def get(self, section: str, key: str, default=None):
        return self.all().get(section, {}).get(key, default)

    def set(self, section: str, key: str, value) -> None:
        with self.lock:
            data = self.all()
            data.setdefault(section, {})[key] = value
            write_json(self.path, data)


state = State()


class Overrides:
    """User-supplied links for items whose source is TBD in the manifest."""

    def __init__(self):
        self.path = DATA_DIR / "overrides.json"

    def all(self) -> dict:
        return read_json(self.path, {}) or {}

    def set(self, key: str, url: str) -> None:
        data = self.all()
        if url:
            data[key] = {"url": url}
        else:
            data.pop(key, None)
        write_json(self.path, data)


overrides = Overrides()


# --------------------------------------------------------------- system info

def gpu_info() -> dict:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            name, total, used = [x.strip() for x in out.stdout.strip().splitlines()[0].split(",")]
            total_gb = float(total) / 1024.0
            name_short = re.sub(r"^NVIDIA\s+|GeForce\s+", "", name).strip() or name
            return {"present": True, "name": name, "short": name_short,
                    "vram_gb": round(total_gb, 1), "used_gb": round(float(used) / 1024.0, 1)}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"present": False, "name": "No GPU", "short": "No GPU", "vram_gb": 0, "used_gb": 0}


def disk_info() -> dict:
    p = WORKSPACE if WORKSPACE.exists() else Path("/")
    du = shutil.disk_usage(p)
    return {"total": du.total, "free": du.free, "used": du.used, "path": str(p)}


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def now() -> float:
    return time.time()
