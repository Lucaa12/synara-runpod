"""Install engine: ComfyUI base, custom nodes, pip, models (resumable + verified), workflows, ComfyUI process.

Everything is idempotent: re-running skips what is installed, resumes `.part` files and re-verifies sizes.
Standard library only (the Studio server must run before anything else is installed).
"""
from __future__ import annotations

import base64
import http.client
import json
import hashlib
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs

from . import manifest as mf
from . import util
from .util import COMFY_DIR, COMFY_PORT, DATA_DIR, settings, state

UA = "synara-studio/" + util.VERSION
CHUNK = 4 * 1024 * 1024
CHILD_ENV_BASE = {"GIT_TERMINAL_PROMPT": "0", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONUNBUFFERED": "1"}


class Cancelled(Exception):
    pass


class NeedsSource(Exception):
    pass


class StepError(Exception):
    def __init__(self, msg: str = "", code: int | None = None):
        super().__init__(msg)
        self.code = code


# ================================================================== job model

class Job:
    def __init__(self, title: str, kind: str = "install"):
        self.id = uuid.uuid4().hex[:8]
        self.title = title
        self.kind = kind
        self.state = "running"          # running | done | attention | failed | cancelled
        self.phase = "Starting"
        self.items: list[dict] = []
        self._idx: dict[str, dict] = {}
        self.lines: list[str] = []
        self.dropped = 0
        self.cancel = threading.Event()
        self.lock = threading.RLock()
        self.started = time.time()
        self.finished: float | None = None
        self._samples: list[tuple[float, float]] = []
        self.open_comfy = False

    # -- items
    def add_item(self, key, label, group, total=0, optional=False, detail=""):
        it = {"key": key, "label": label, "group": group, "state": "pending", "done": 0,
              "total": int(total or 0), "msg": "", "optional": optional, "detail": detail}
        with self.lock:
            self.items.append(it)
            self._idx[key] = it
        return it

    def set(self, key, **kw):
        with self.lock:
            it = self._idx.get(key)
            if it:
                it.update(kw)

    def log(self, line: str):
        line = line.rstrip("\r\n")
        if not line:
            return
        with self.lock:
            self.lines.append(line[:500])
            if len(self.lines) > 4000:
                cut = len(self.lines) - 3000
                del self.lines[:cut]
                self.dropped += cut

    def check_cancel(self):
        if self.cancel.is_set():
            raise Cancelled()

    # -- progress
    def _weights(self):
        done = total = 0.0
        for it in self.items:
            w = it["total"] if it["total"] else 30e6
            total += w
            if it["state"] in ("done", "skip", "warn"):
                done += w
            elif it["state"] == "running" and it["total"]:
                done += min(it["done"], it["total"])
        return done, total

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            done, total = self._weights()
            now = time.time()
            dl = sum(i["done"] for i in self.items if i["state"] == "running") + \
                sum(i["total"] for i in self.items if i["state"] == "done" and i["total"])
            self._samples.append((now, dl))
            self._samples = [s for s in self._samples if now - s[0] <= 8]
            speed = 0.0
            if len(self._samples) >= 2:
                dt = self._samples[-1][0] - self._samples[0][0]
                if dt > 0.5:
                    speed = max(0.0, (self._samples[-1][1] - self._samples[0][1]) / dt)
            remaining = max(0.0, sum(max(i["total"] - i["done"], 0) for i in self.items
                                     if i["state"] in ("pending", "running") and i["total"]))
            eta = remaining / speed if speed > 1e5 and remaining else None
            start = max(since - self.dropped, 0)
            return {
                "id": self.id, "title": self.title, "kind": self.kind, "state": self.state, "phase": self.phase,
                "items": [dict(i) for i in self.items],
                "pct": round(100.0 * done / total, 1) if total else 0.0,
                "speed": speed, "eta": eta, "remaining": remaining,
                "started": self.started, "finished": self.finished,
                "log": {"lines": self.lines[start:], "next": self.dropped + len(self.lines)},
                "open_comfy": self.open_comfy,
                "counts": {s: sum(1 for i in self.items if i["state"] == s)
                           for s in ("done", "skip", "warn", "error", "needs_source", "pending", "running")},
            }


_current: Job | None = None
_current_lock = threading.Lock()


def current_job() -> Job | None:
    return _current


def start_job(job: Job, target, *args) -> Job:
    global _current
    with _current_lock:
        if _current and _current.state == "running":
            raise StepError("Another install is already running.")
        _current = job

    def runner():
        try:
            target(job, *args)
        except Cancelled:
            job.state = "cancelled"
            job.phase = "Cancelled"
            job.log("Cancelled by user. Partial downloads are kept and will resume next time.")
        except Exception as e:  # noqa: BLE001
            job.state = "failed"
            job.phase = "Failed"
            job.log(f"FATAL: {e}")
        finally:
            job.finished = time.time()

    threading.Thread(target=runner, daemon=True, name=f"job-{job.id}").start()
    return job


# ============================================================== subprocess/git

def run(job: Job, cmd: list[str], cwd: Path | None = None, env: dict | None = None, quiet: bool = False) -> int:
    e = dict(os.environ)
    e.update(CHILD_ENV_BASE)
    if env:
        e.update(env)
    job.log("$ " + " ".join(shlex.quote(c) for c in cmd if not c.startswith("http.extraheader")))
    p = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, env=e, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace")
    try:
        assert p.stdout
        for line in p.stdout:
            if not quiet:
                job.log(line)
            if job.cancel.is_set():
                p.terminate()
                raise Cancelled()
        return p.wait()
    finally:
        if p.poll() is None:
            p.kill()
        if p.stdout:
            p.stdout.close()


def git_base(url: str) -> list[str]:
    cmd = ["git", "-c", "advice.detachedHead=false", "-c", "protocol.version=2"]
    tok = settings.get("github_token")
    if tok and urlparse(url).netloc.lower() == "github.com":
        b64 = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        cmd += ["-c", f"http.extraheader=AUTHORIZATION: basic {b64}"]
    return cmd


def git_out(path: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_head(path: Path) -> str:
    return git_out(path, "rev-parse", "HEAD")


def git_sync(job: Job, url: str, dest: Path, commit: str | None, ref: str | None) -> str:
    """Clone/checkout `url` into `dest` (works in non-empty dirs). Returns HEAD sha."""
    g = git_base(url)
    dest.mkdir(parents=True, exist_ok=True)
    has_git = (dest / ".git").exists()
    if has_git:
        head = git_head(dest)
        if commit and not head.startswith(commit):
            job.log(f"Updating {dest.name} to pinned {commit[:10]}")
        else:
            return head
    else:
        if run(job, g + ["init", "-q"], cwd=dest) != 0:
            raise StepError("git init failed")
        run(job, ["git", "remote", "remove", "origin"], cwd=dest, quiet=True)
        if run(job, ["git", "remote", "add", "origin", url], cwd=dest) != 0:
            raise StepError("git remote add failed")
    if commit:
        rc = run(job, g + ["fetch", "--depth", "1", "origin", commit], cwd=dest)
        if rc != 0:
            job.log("Shallow fetch of the pinned commit failed, fetching full history...")
            rc = run(job, g + ["fetch", "origin"], cwd=dest)
        if rc != 0:
            raise StepError(_git_fail_hint(url))
        if run(job, g + ["checkout", "-q", "-f", commit], cwd=dest) != 0:
            raise StepError(f"commit {commit[:10]} not found in {url}")
    else:
        target = ref or "HEAD"
        if run(job, g + ["fetch", "--depth", "1", "origin", target], cwd=dest) != 0:
            raise StepError(_git_fail_hint(url))
        branch = ref if ref and not re.fullmatch(r"[0-9a-f]{7,40}", ref) else "main"
        if run(job, g + ["checkout", "-q", "-f", "-B", branch, "FETCH_HEAD"], cwd=dest) != 0:
            raise StepError("git checkout failed")
    return git_head(dest)


def _git_fail_hint(url: str) -> str:
    if urlparse(url).netloc.lower() == "github.com" and not settings.get("github_token"):
        return f"Could not fetch {url}. If this is a private repo, add a GitHub token in the menu."
    return f"Could not fetch {url} (see log)."


# ================================================================== networking

class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward Authorization to another host (HF/CivitAI redirect to signed CDN URLs)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urlparse(newurl).netloc != urlparse(req.full_url).netloc:
            for h in ("Authorization", "authorization"):
                new.headers.pop(h, None)
                new.unredirected_hdrs.pop(h, None)
        return new


_opener = urllib.request.build_opener(_DropAuthOnRedirect())


def http_open(url: str, headers: dict | None = None, timeout: float = 60):
    h = {"User-Agent": UA}
    h.update(headers or {})
    return _opener.open(urllib.request.Request(url, headers=h), timeout=timeout)


def http_json(url: str, headers: dict | None = None):
    with http_open(url, headers, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def auth_headers(url: str) -> dict:
    host = urlparse(url).netloc.lower()
    if host.endswith("huggingface.co") or host == "hf.co":
        t = settings.get("hf_token")
        return {"Authorization": f"Bearer {t}"} if t else {}
    if host.endswith(("civitai.com", "civitai.red")):
        t = settings.get("civitai_token")
        return {"Authorization": f"Bearer {t}"} if t else {}
    return {}


def _filename_from_cd(cd: str | None) -> str | None:
    if not cd:
        return None
    m = re.search(r"filename\*\s*=\s*[^']*'[^']*'([^;]+)", cd, re.I)
    if m:
        from urllib.parse import unquote
        return unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    return m.group(1).strip() if m else None


def probe(url: str, headers: dict) -> dict:
    """Range 0-0 request -> total size + filename, following redirects."""
    h = dict(headers)
    h["Range"] = "bytes=0-0"
    with http_open(url, h) as r:
        total = None
        cr = r.headers.get("Content-Range")
        if cr and "/" in cr:
            t = cr.rsplit("/", 1)[1]
            total = int(t) if t.isdigit() else None
        elif r.status == 200 and r.headers.get("Content-Length"):
            total = int(r.headers["Content-Length"])
        name = _filename_from_cd(r.headers.get("Content-Disposition"))
        if not name:
            name = os.path.basename(urlparse(r.geturl()).path) or None
        return {"total": total, "filename": name, "final": r.geturl()}


def http_hint(e: urllib.error.HTTPError, url: str) -> str:
    host = urlparse(url).netloc.lower()
    if e.code in (401, 403):
        if "huggingface" in host or host == "hf.co":
            m = re.match(r"^/([^/]+/[^/]+)/", urlparse(url).path)
            repo = m.group(1) if m else ""
            return (f"Hugging Face denied access (HTTP {e.code}). Add a token with read access in the menu"
                    + (f" and accept the licence at https://huggingface.co/{repo}" if repo else "") + ".")
        if "civitai" in host:
            return f"CivitAI denied access (HTTP {e.code}). Add your CivitAI token (needed for some / 18+ files)."
        return f"Access denied (HTTP {e.code})."
    if e.code == 404:
        return f"Not found (HTTP 404): {url}"
    return f"HTTP {e.code} {e.reason}"


# --------------------------------------------------------------- source resolve

def hf_url(src: dict, file: str | None = None) -> str:
    return "https://huggingface.co/{}/resolve/{}/{}".format(
        src["repo"], src.get("revision", "main"), quote(file or src["file"]))


def hf_find_file(src: dict) -> str | None:
    """If the exact path 404s, look the basename up in the repo tree."""
    try:
        tree = http_json(f"https://huggingface.co/api/models/{src['repo']}/tree/{src.get('revision', 'main')}?recursive=true",
                         auth_headers("https://huggingface.co/"))
        base = os.path.basename(src["file"])
        for ent in tree:
            if ent.get("type") == "file" and os.path.basename(ent.get("path", "")) == base:
                return ent["path"]
    except Exception:  # noqa: BLE001
        pass
    return None


def civitai_resolve(page_url: str, want: str | None = None) -> dict:
    """CivitAI page / API-download link -> {url, filename, size}."""
    u = urlparse(page_url)
    hdr = auth_headers(page_url)
    host = u.netloc.lower() or "civitai.com"  # stay on the host the link uses (civitai.red vs .com)
    if "/api/download/" in u.path:
        return {"url": page_url, "filename": None, "size": None}
    m = re.search(r"/models/(\d+)", u.path)
    if not m:
        raise StepError("That doesn't look like a CivitAI model link.")
    version = (parse_qs(u.query).get("modelVersionId") or [None])[0]
    if version:
        data = http_json(f"https://{host}/api/v1/model-versions/{version}", hdr)
        files = data.get("files", [])
    else:
        data = http_json(f"https://{host}/api/v1/models/{m.group(1)}", hdr)
        vers = data.get("modelVersions") or []
        if not vers:
            raise StepError("CivitAI model has no versions.")
        files = vers[0].get("files", [])
        if want:  # prefer the version that actually ships the file we need
            for v in vers:
                if any(str(f.get("name", "")).lower() == want.lower() for f in v.get("files", [])):
                    files = v["files"]
                    break
    if want:
        named = [f for f in files if str(f.get("name", "")).lower() == want.lower()]
        files = named or files
    cands = [f for f in files if str(f.get("name", "")).endswith(".safetensors")] or files
    cands.sort(key=lambda f: (not f.get("primary", False)))
    if not cands:
        raise StepError("CivitAI version has no downloadable file.")
    f = cands[0]
    dl = urlparse(f["downloadUrl"])
    if dl.netloc.lower().startswith("civitai.") and dl.netloc.lower() != host:
        f["downloadUrl"] = dl._replace(netloc=host).geturl()
    return {"url": f["downloadUrl"], "filename": f.get("name"), "size": int(f["sizeKB"] * 1024) if f.get("sizeKB") else None}


def resolve_manager(mid: str) -> str:
    data = http_json("https://raw.githubusercontent.com/ltdrdata/ComfyUI-Manager/main/custom-node-list.json")
    for n in data.get("custom_nodes", []):
        if str(n.get("id", "")).lower() == mid.lower() or str(n.get("title", "")).lower() == mid.lower():
            files = n.get("files") or [n.get("reference")]
            if files and files[0]:
                return files[0]
    raise StepError(f"ComfyUI-Manager has no node pack with id '{mid}'. Paste its git URL instead.")


# ==================================================================== download

def _expected_bounds(expected: int | None, tol: float):
    if not expected:
        return None, None
    return int(expected * (1 - tol)), int(expected * (1 + tol))


def download(job: Job, key: str, url: str, dest: Path, headers: dict, expected: int | None = None,
             tol: float = 0.03, sha256: str | None = None) -> str:
    """Resumable download with verification. Returns '' or a warning string."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    job.set(key, msg="Checking link...")
    try:
        info = probe(url, headers)
    except urllib.error.HTTPError as e:
        raise StepError(http_hint(e, url), code=e.code)
    total = info["total"]
    lo, hi = _expected_bounds(expected, tol)
    if total and lo and total < lo:
        raise StepError(f"Server file is {util.human(total)} but ~{util.human(expected)} was expected "
                        f"(wrong variant?). Nothing was downloaded.")
    have = part.stat().st_size if part.exists() else 0
    if total:
        free = shutil.disk_usage(dest.parent).free
        need = total - have
        if free < need + 300 * 1000 * 1000:
            raise StepError(f"Not enough disk space: need {util.human(need)}, have {util.human(free)} free.")
        job.set(key, total=total)
    attempts = 0
    last_ui = 0.0
    while True:
        job.check_cancel()
        have = part.stat().st_size if part.exists() else 0
        if total and have > total:
            part.unlink()
            have = 0
        if total and have == total:
            break
        h = dict(headers)
        if have:
            h["Range"] = f"bytes={have}-"
            job.log(f"Resuming {dest.name} at {util.human(have)}")
        try:
            r = http_open(url, h, timeout=45)
            mode = "ab"
            if have and r.status == 200:      # server ignored Range
                have, mode = 0, "wb"
            if not have:
                mode = "wb"
            with r, open(part, mode) as f:
                done = have
                while True:
                    job.check_cancel()
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    f.write(buf)
                    done += len(buf)
                    t = time.time()
                    if t - last_ui > 0.3:
                        last_ui = t
                        job.set(key, done=done, msg="")
            if not total:
                break
            attempts = 0
        except urllib.error.HTTPError as e:
            if e.code == 416:
                if part.exists():
                    part.unlink()
                attempts += 1
                if attempts > 2:
                    raise StepError("Server rejected resume request repeatedly.")
                continue
            raise StepError(http_hint(e, url), code=e.code)
        except (urllib.error.URLError, socket.timeout, ConnectionError, http.client.HTTPException, OSError) as e:
            if isinstance(e, Cancelled):
                raise
            attempts += 1
            if attempts > 6:
                raise StepError(f"Network error: {e}")
            wait = min(2 ** attempts, 20)
            job.log(f"Network hiccup ({e}); retrying in {wait}s")
            job.set(key, msg=f"Retrying in {wait}s...")
            for _ in range(wait):
                job.check_cancel()
                time.sleep(1)
    size = part.stat().st_size
    if total and size != total:
        raise StepError(f"Incomplete download: {util.human(size)} of {util.human(total)}.")
    warning = ""
    if lo and size < lo:
        part.unlink()
        raise StepError(f"Downloaded {util.human(size)} but expected ~{util.human(expected)}; file removed.")
    if hi and size > hi:
        warning = f"{util.human(size)} vs ~{util.human(expected)} expected"
    if sha256:
        job.set(key, msg="Verifying checksum...")
        if util.sha256_file(part) != sha256.lower():
            part.unlink()
            raise StepError("Checksum mismatch; file removed.")
    os.replace(part, dest)
    job.set(key, done=size, total=size)
    return warning


def fetch_model(job: Job, key: str, sources: list[dict], dest: Path, expected, tol, sha256=None) -> str:
    """Try each source in order. Returns warning text (may be empty)."""
    errors = []
    for src in sources:
        try:
            if src["type"] == "hf":
                urls = [hf_url(src)]
                try:
                    return download(job, key, urls[0], dest, auth_headers(urls[0]), expected, tol, sha256)
                except StepError as e:
                    if e.code != 404:
                        raise
                    alt = hf_find_file(src)
                    if not alt:
                        raise
                    job.log(f"{src['file']} not at that path; found {alt}")
                    return download(job, key, hf_url(src, alt), dest, auth_headers(urls[0]), expected, tol, sha256)
            if src["type"] == "civitai":
                r = civitai_resolve(src["url"], dest.name)
                return download(job, key, r["url"], dest, auth_headers(r["url"]), expected, tol, sha256)
            return download(job, key, src["url"], dest, auth_headers(src["url"]), expected, tol, sha256)
        except (Cancelled,):
            raise
        except urllib.error.HTTPError as e:
            errors.append(http_hint(e, src.get("url") or hf_url(src)))
        except StepError as e:
            errors.append(str(e))
        except (urllib.error.URLError, OSError, ValueError) as e:
            errors.append(str(e))
        job.log(f"Source failed ({mf.describe_source(src)}): {errors[-1]}")
    raise StepError(errors[-1] if errors else "No working source.")


# ================================================================== item status

def _dest_for(it: dict) -> Path:
    if it["kind"] == "model":
        return COMFY_DIR / it["folder"] / it["file"]
    return COMFY_DIR / it["dest"]


def _req_hash(d: Path) -> str | None:
    rq = d / "requirements.txt"
    if not rq.exists():
        return None
    return util.sha256_text(rq.read_text(errors="replace") + "|" + git_head(d))


def item_status(it: dict) -> dict:
    k = it["kind"]
    if k == "node":
        d = COMFY_DIR / "custom_nodes" / it["dir"]
        if not d.is_dir():
            return {"state": "missing"}
        if it.get("bundled_src") and not (d / ".git").exists() and state.get("bundled", it["id"]) != _tree_hash(Path(it["bundled_src"])):
            return {"state": "missing", "why": "update"}
        if (d / ".git").exists() and it.get("commit") and not git_head(d).startswith(it["commit"]):
            return {"state": "missing", "why": "pin changed"}
        if it.get("provides") and not any(d.glob(it["provides"])):
            return {"state": "missing", "why": "incomplete"}
        if it.get("requirements"):
            h = _req_hash(d) if has_reqs(d / "requirements.txt") else None
            if h and state.get("nodereq", it["id"]) != h:
                return {"state": "missing", "why": "deps"}
        return {"state": "installed"}
    if k == "package":
        want = util.sha256_text(" ".join(sorted(it["pip"])))
        return {"state": "installed" if state.get("pkgs", it["id"]) == want else "missing"}
    if k in ("model", "prefetch"):
        dest = _dest_for(it) if k == "model" else COMFY_DIR / it["dest"]
        exp = it.get("size")
        tol = it.get("tolerance", 0.03)
        if dest.exists():
            sz = dest.stat().st_size
            lo, _ = _expected_bounds(exp, tol)
            if sz > 0 and (lo is None or sz >= lo):
                return {"state": "installed", "have": sz}
        part = dest.with_name(dest.name + ".part")
        if part.exists():
            return {"state": "partial", "have": part.stat().st_size}
        return {"state": "missing", "have": 0}
    if k in ("workflow", "input"):
        dest = COMFY_DIR / it["dest"]
        src = Path(it["src_dir"]) / it["file"]
        if not dest.exists():
            return {"state": "missing"}
        if k == "input" or not src.exists():
            return {"state": "installed"}
        srcsha = util.sha256_file(src)
        rec = state.get("files", str(dest))
        if rec == srcsha or (rec is None and util.sha256_file(dest) == srcsha):
            return {"state": "installed"}
        return {"state": "missing", "why": "updated"}
    return {"state": "missing"}


def comfy_version() -> str | None:
    p = COMFY_DIR / "comfyui_version.py"
    if p.exists():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)', p.read_text(errors="replace"))
        return m.group(1) if m else None
    return None


def base_installed() -> bool:
    return (COMFY_DIR / "main.py").exists() and Path(util.venv_python()).exists()


def public_item(it: dict, st: dict) -> dict:
    srcs = it.get("sources") or []
    return {
        "key": it["key"], "kind": it["kind"], "group": it["group"], "label": it["label"],
        "detail": it.get("detail", ""), "size": it.get("size"), "state": st["state"], "have": st.get("have", 0),
        "why": st.get("why"), "license": it.get("license"), "optional": it.get("optional", False),
        "needs_source": bool(it.get("needs_source")), "gated": it.get("gated", False), "note": it.get("note"),
        "source": mf.describe_source(srcs[0]) if srcs else (it.get("repo") and urlparse(it["repo"]).netloc) or None,
        "commit": (it.get("commit") or "")[:10] or None,
        "pinned": bool(it.get("commit")),
        "missing_file": bool(it.get("missing_file")),
    }


def make_plan(selection=None, everything=False) -> dict:
    items, bases, notices = mf.build_selection(selection, everything)
    base = mf.merged_base(bases)
    pub = []
    remaining = unknown = installed = 0
    for it in items:
        st = item_status(it)
        p = public_item(it, st)
        pub.append(p)
        if st["state"] == "installed":
            installed += 1
        elif it["kind"] in ("model", "prefetch") and not it.get("needs_source"):
            if it.get("size"):
                remaining += max(it["size"] - st.get("have", 0), 0)
            else:
                unknown += 1
    gpu = util.gpu_info()
    disk = util.disk_info()
    need = remaining + (2 * 10**9 if not base_installed() else 0)
    min_v = base.get("min_vram_gb") or 0
    checks = {
        "gpu": {"ok": (gpu["vram_gb"] >= min_v - 0.6) if gpu["present"] else False, "have": gpu["vram_gb"], "need": min_v,
                "name": gpu["short"], "note": base.get("vram_note")},
        "disk": {"ok": disk["free"] >= need + 1 * 10**9, "free": disk["free"], "need": need,
                 "recommended_gb": base.get("recommended_disk_gb"),
                 "total": disk["total"]},
    }
    return {
        "items": pub, "notices": notices, "base": base, "checks": checks,
        "totals": {"count": len(pub), "installed": installed, "remaining": remaining, "unknown_size": unknown,
                   "needs_source": sum(1 for p in pub if p["needs_source"] and p["state"] != "installed"),
                   "base_installed": base_installed()},
        "comfy_pinned": bool(base.get("commit")),
    }


def overview_workflows() -> list[dict]:
    out = []
    cache: dict[str, dict] = {}
    for wid, m in mf.load_all().items():
        profs = []
        for p in m.get("profiles", []):
            if p.get("hidden"):
                continue
            items = mf.select_items(m, p["id"])
            inst = remaining = 0
            for it in items:
                st = cache.get(it["key"]) or item_status(it)
                cache[it["key"]] = st
                if st["state"] == "installed":
                    inst += 1
                elif it["kind"] in ("model", "prefetch") and it.get("size") and not it.get("needs_source"):
                    remaining += max(it["size"] - st.get("have", 0), 0)
            profs.append({
                "id": p["id"], "title": p.get("title", p["id"]), "description": p.get("description", ""),
                "installed": inst, "total": len(items), "remaining": remaining,
                "ready": inst == len(items) and base_installed(), "badge": p.get("badge"),
            })
        cover = m.get("cover")
        out.append({"id": wid, "title": m.get("title", wid), "kind": m.get("kind", "photo"),
                    "description": m.get("description", ""), "profiles": profs, "order": m.get("order", 100),
                    "cover": f"/manifest-asset/{wid}/{cover}" if cover else None,
                    "cover_video": f"/manifest-asset/{wid}/{m['cover_video']}" if m.get("cover_video") else None, "hue": m.get("hue")})
    out.sort(key=lambda w: (w["order"], w["title"]))
    return out


# ================================================================ install steps

def ensure_base(job: Job, base: dict):
    key = "base:comfyui"
    job.set(key, state="running", msg="Checking ComfyUI...")
    job.phase = "ComfyUI"
    repo = base.get("repo") or util.COMFY_REPO_DEFAULT
    seed = Path(os.environ.get("COMFY_SEED", "/opt/comfy-seed"))
    if not (COMFY_DIR / "main.py").exists() and (seed / "main.py").exists() and not (COMFY_DIR / ".git").exists():
        job.set(key, msg="Copying ComfyUI from the image...")
        shutil.copytree(seed, COMFY_DIR, symlinks=True, dirs_exist_ok=True)
    head = git_sync(job, repo, COMFY_DIR, base.get("commit"), base.get("ref") or "master")
    state.set("commits", "comfyui", {"repo": repo, "commit": head, "pinned": bool(base.get("commit"))})
    if not base.get("commit"):
        job.log(f"NOTE: ComfyUI is not pinned in the manifest. Resolved to {head[:10]} (pin it for reproducible pods).")
    for d in ("models", "custom_nodes", "input", "output", "user/default/workflows"):
        (COMFY_DIR / d).mkdir(parents=True, exist_ok=True)
    py = util.venv_python()
    if not Path(py).exists():
        job.set(key, msg="Creating Python environment...")
        if run(job, [sys.executable, "-m", "venv", "--system-site-packages", str(util.VENV_DIR)]) != 0:
            raise StepError("Could not create the Python venv.")
    write_constraints(job)
    req = COMFY_DIR / "requirements.txt"
    h = util.sha256_text(req.read_text(errors="replace")) if req.exists() else "none"
    if state.get("base", "requirements") != h:
        if has_reqs(req):
            job.set(key, msg="Installing ComfyUI requirements...")
            if run(job, pip_cmd() + ["-r", str(req)], cwd=COMFY_DIR) != 0:
                raise StepError("pip install of ComfyUI requirements failed (see log).")
        state.set("base", "requirements", h)
    ver = comfy_version()
    job.log(f"ComfyUI {ver or '?'} @ {head[:10]}")
    mv = base.get("min_version")
    if mv and ver and _vtuple(ver) < _vtuple(mv):
        job.log(f"WARNING: ComfyUI {ver} is older than the {mv} this workflow needs. Pin a newer commit in the manifest.")
        job.set(key, state="warn", msg=f"v{ver} < required {mv}")
    else:
        job.set(key, state="done", msg=f"v{ver or '?'} · {head[:8]}")


def _vtuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def has_reqs(path: Path) -> bool:
    try:
        return any(ln.strip() and not ln.strip().startswith("#") for ln in path.read_text(errors="replace").splitlines())
    except OSError:
        return False


def pip_cmd() -> list[str]:
    return [util.venv_python(), "-m", "pip", "install", "--no-input", "-c", str(DATA_DIR / "constraints.txt")]


def write_constraints(job: Job):
    """Pin torch & friends to what the image ships so no node's requirements.txt can replace them."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([util.venv_python(), "-m", "pip", "freeze"], capture_output=True, text=True, timeout=120)
        keep = [ln for ln in r.stdout.splitlines()
                if re.match(r"^(torch|torchvision|torchaudio|triton|xformers)==", ln, re.I)]
    except (OSError, subprocess.TimeoutExpired):
        keep = []
    (DATA_DIR / "constraints.txt").write_text("\n".join(keep) + "\n")
    if keep:
        job.log("Pinned for pip: " + ", ".join(keep))


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(root.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            h.update(str(f.relative_to(root)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def install_bundled_node(job: Job, it: dict):
    """Copy a node pack that ships inside the manifest folder (no git needed)."""
    src, dest = Path(it["bundled_src"]), COMFY_DIR / "custom_nodes" / it["dir"]
    job.set(it["key"], msg="Copying bundled nodes...")
    if dest.exists() and (dest / ".git").exists():
        job.log(f"{dest.name} is a git checkout; leaving it as it is.")
    else:
        shutil.copytree(src, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        state.set("bundled", it["id"], _tree_hash(src))
    if it.get("requirements") and has_reqs(dest / "requirements.txt"):
        job.set(it["key"], msg="Installing Python requirements...")
        if run(job, pip_cmd() + ["-r", "requirements.txt"], cwd=dest) != 0:
            raise StepError("requirements.txt failed to install (see log).")
        state.set("nodereq", it["id"], _req_hash(dest))
    job.set(it["key"], msg="bundled")


def _extract_release(job: Job, it: dict, dest: Path, name: str):
    """Unpack a release zip that sits in the cloned repo into the node folder (flattening one top folder)."""
    import zipfile
    z = dest / name
    if not z.is_file():
        raise StepError(f"{name} is not in the repo ({dest.name}).")
    job.set(it["key"], msg="Unpacking release...")
    root = dest.resolve()
    with zipfile.ZipFile(z) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        tops = {n.split("/", 1)[0] for n in names if "/" in n}
        strip = tops.pop() + "/" if len(tops) == 1 and all(n.startswith(next(iter(tops), "") + "/") for n in names) else ""
        for n in names:
            rel = n[len(strip):] if strip and n.startswith(strip) else n
            out = (dest / rel).resolve()
            if root not in out.parents:
                raise StepError("Release zip has an unsafe path.")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(n))
    if it.get("provides") and not any(dest.glob(it["provides"])):
        raise StepError(f"The release does not contain {it['provides']} (wrong Python version?).")


def install_node(job: Job, it: dict):
    if it.get("bundled_src") and not it.get("repo"):
        return install_bundled_node(job, it)
    dest = COMFY_DIR / "custom_nodes" / it["dir"]
    repo = it.get("repo")
    if not repo and it.get("manager_id"):
        job.set(it["key"], msg="Looking up in ComfyUI-Manager...")
        repo = resolve_manager(it["manager_id"])
        job.log(f"{it['manager_id']} -> {repo}")
    if not repo:
        raise NeedsSource()
    if dest.exists() and not (dest / ".git").exists():
        job.log(f"{dest.name} exists but is not a git checkout; leaving files as they are.")
        head = ""
    else:
        job.set(it["key"], msg="Cloning..." if not dest.exists() else "Updating...")
        head = git_sync(job, repo, dest, it.get("commit"), it.get("ref"))
        state.set("commits", it["id"], {"repo": repo, "commit": head, "pinned": bool(it.get("commit"))})
        if not it.get("commit"):
            job.log(f"NOTE: {it['id']} is not pinned. Resolved to {head[:10]}.")
    if it.get("release_zip"):
        _extract_release(job, it, dest, it["release_zip"])
    if it.get("requirements") and has_reqs(dest / "requirements.txt"):
        job.set(it["key"], msg="Installing Python requirements...")
        if run(job, pip_cmd() + ["-r", "requirements.txt"], cwd=dest) != 0:
            raise StepError("requirements.txt failed to install (see log).")
        state.set("nodereq", it["id"], _req_hash(dest))
    job.set(it["key"], msg=(head[:8] if head else "present"))


def install_package(job: Job, it: dict):
    if not it["pip"]:
        return
    if run(job, pip_cmd() + it["pip"]) != 0:
        raise StepError("pip install failed (see log).")
    state.set("pkgs", it["id"], util.sha256_text(" ".join(sorted(it["pip"]))))


def install_model(job: Job, it: dict) -> str:
    if not it.get("sources"):
        raise NeedsSource()
    dest = _dest_for(it)
    sz = dest.stat().st_size if dest.exists() else 0
    if sz:
        job.log(f"{dest.name}: existing file is {util.human(sz)}, expected ~{util.human(it.get('size'))}; re-downloading.")
        dest.unlink()
    return fetch_model(job, it["key"], it["sources"], dest, it.get("size"), it.get("tolerance", 0.03), it.get("sha256"))


def install_prefetch(job: Job, it: dict):
    dest = COMFY_DIR / it["dest"]
    fetch_model(job, it["key"], it["sources"], dest, it.get("size"), 0.5)


def install_file(job: Job, it: dict):
    src = Path(it["src_dir"]) / it["file"]
    dest = COMFY_DIR / it["dest"]
    if not src.exists():
        raise StepError(f"{it['file']} is missing from the manifest folder ({it['src_dir']}).")
    dest.parent.mkdir(parents=True, exist_ok=True)
    new = util.sha256_file(src)
    if dest.exists() and util.sha256_file(dest) != new:
        if state.get("files", str(dest)) != util.sha256_file(dest):  # user edited it: keep a backup
            shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
            job.log(f"Backed up edited {dest.name} to {dest.name}.bak")
    shutil.copy2(src, dest)
    state.set("files", str(dest), new)


def run_install(job: Job, items: list[dict], base: dict):
    job.add_item("base:comfyui", "ComfyUI", "Base environment")
    for it in items:
        job.add_item(it["key"], it["label"], it["group"], total=it.get("size") or 0, optional=it.get("optional", False),
                     detail=it.get("detail", ""))
    job.add_item("run:comfyui", "Start ComfyUI", "Launch")

    job.log(f"Installing {len(items)} items.")
    try:
        ensure_base(job, base)
    except Cancelled:
        raise
    except Exception as e:  # noqa: BLE001
        job.set("base:comfyui", state="error", msg=str(e))
        job.state = "failed"
        job.phase = "Base install failed"
        job.log(f"FATAL (ComfyUI base): {e}")
        return

    problems = 0
    order = {"node": 0, "package": 1, "model": 2, "prefetch": 3, "workflow": 4, "input": 5}
    for it in sorted(items, key=lambda x: order.get(x["kind"], 9)):
        job.check_cancel()
        key = it["key"]
        job.phase = {"node": "Custom nodes", "package": "Python packages", "model": "Models",
                     "prefetch": "First-run downloads", "workflow": "Workflows", "input": "Workflows"}[it["kind"]]
        st = item_status(it)
        if st["state"] == "installed":
            total = it.get("size") or 0
            job.set(key, state="skip", msg="already installed", done=total)
            continue
        job.set(key, state="running", msg="", done=st.get("have", 0))
        try:
            warn = ""
            if it["kind"] == "node":
                install_node(job, it)
            elif it["kind"] == "package":
                install_package(job, it)
            elif it["kind"] == "model":
                warn = install_model(job, it)
            elif it["kind"] == "prefetch":
                install_prefetch(job, it)
            else:
                install_file(job, it)
            job.set(key, state="warn" if warn else "done", msg=warn or "")
        except Cancelled:
            raise
        except NeedsSource:
            job.set(key, state="needs_source", msg="Needs a download link")
            job.log(f"{it['label']}: no source yet. Add a link in the install sheet and run again.")
            if not it.get("optional"):
                problems += 1
        except Exception as e:  # noqa: BLE001
            optional = it.get("optional")
            job.set(key, state="warn" if optional else "error", msg=str(e))
            job.log(f"{'WARN' if optional else 'ERROR'} {it['label']}: {e}")
            if not optional:
                problems += 1

    job.phase = "Starting ComfyUI"
    job.set("run:comfyui", state="running", msg="Launching (first start can take a minute)...")
    try:
        comfy_start(job)
        job.set("run:comfyui", state="done", msg=f"port {COMFY_PORT}")
        job.open_comfy = True
    except Cancelled:
        raise
    except Exception as e:  # noqa: BLE001
        job.set("run:comfyui", state="error", msg=str(e))
        job.log(f"ComfyUI did not start: {e}")
        problems += 1
    job.state = "attention" if problems else "done"
    job.phase = "Done with issues" if problems else "Ready"
    job.log("Finished." if not problems else f"Finished with {problems} item(s) needing attention.")


def start_install(selection=None, everything=False) -> Job:
    items, bases, _ = mf.build_selection(selection, everything)
    base = mf.merged_base(bases)
    title = "Everything" if everything else ", ".join(f"{w}/{p}" for w, p in (selection or []))
    job = Job(f"Install {title}")
    return start_job(job, run_install, items, base)


# =============================================================== ComfyUI process

_proc: subprocess.Popen | None = None
_proc_lock = threading.Lock()


def comfy_running() -> bool:
    return util.port_open(COMFY_PORT)


def comfy_status() -> dict:
    alive = _proc is not None and _proc.poll() is None
    running = comfy_running()
    return {"installed": base_installed(), "running": running, "starting": alive and not running,
            "version": comfy_version(), "port": COMFY_PORT}


def comfy_start(job: Job | None = None, wait: float = 300):
    global _proc
    with _proc_lock:
        if comfy_running():
            return
        if not (COMFY_DIR / "main.py").exists():
            raise StepError("ComfyUI is not installed yet.")
        py = util.venv_python() if Path(util.venv_python()).exists() else sys.executable
        cmd = [py, "main.py", "--listen", "0.0.0.0", "--port", str(COMFY_PORT)] + shlex.split(os.environ.get("COMFY_ARGS", ""))
        (DATA_DIR / "logs").mkdir(parents=True, exist_ok=True)
        with open(DATA_DIR / "logs" / "comfyui.log", "ab") as lf:
            lf.write(f"\n--- start {time.ctime()} ---\n".encode())
        logf = open(DATA_DIR / "logs" / "comfyui.log", "ab")
        e = dict(os.environ)
        e.update({"PYTHONUNBUFFERED": "1"})
        _proc = subprocess.Popen(cmd, cwd=str(COMFY_DIR), stdout=logf, stderr=subprocess.STDOUT, env=e,
                                 start_new_session=True)
        logf.close()  # the child keeps its own handle
    t0 = time.time()
    while time.time() - t0 < wait:
        if job:
            job.check_cancel()
        if comfy_running():
            return
        if _proc.poll() is not None:
            tail = comfy_log_tail(15)
            raise StepError("ComfyUI exited while starting:\n" + tail)
        time.sleep(1)
    raise StepError("ComfyUI did not open its port in time (check the ComfyUI log).")


def comfy_stop():
    global _proc
    with _proc_lock:
        if _proc and _proc.poll() is None:
            try:
                os.killpg(os.getpgid(_proc.pid), signal.SIGTERM)
                _proc.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(os.getpgid(_proc.pid), signal.SIGKILL)
                except OSError:
                    pass
        _proc = None
    # a ComfyUI we did not start (e.g. after a Studio restart) is found by port
    if comfy_running():
        try:
            subprocess.run(["pkill", "-f", f"main.py --listen 0.0.0.0 --port {COMFY_PORT}"], timeout=10)
            time.sleep(1)
        except (OSError, subprocess.TimeoutExpired):
            pass


def comfy_log_tail(n: int = 200) -> str:
    p = DATA_DIR / "logs" / "comfyui.log"
    if not p.exists():
        return ""
    with open(p, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - 64 * 1024))
        data = f.read().decode("utf-8", "replace")
    return "\n".join(data.splitlines()[-n:])


# ============================================================== LoRAs (library)

LORA_DIR_REL = "models/loras"
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._()\- \[\]+,]+$")


def lora_dir() -> Path:
    d = COMFY_DIR / LORA_DIR_REL
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_lora_name(name: str) -> str:
    name = os.path.basename(name or "").strip()
    if not name.lower().endswith(".safetensors") or not _SAFE_NAME.match(name) or name.startswith("."):
        raise StepError("LoRA files must be .safetensors with a plain file name.")
    return name


def validate_safetensors(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            n = int.from_bytes(f.read(8), "little")
            if n <= 0 or n > 100 * 1024 * 1024:
                return False
            json.loads(f.read(n).decode("utf-8"))
        return True
    except (OSError, ValueError):
        return False


def managed_loras() -> set[str]:
    out = set()
    for m in mf.load_all().values():
        for mo in m.get("models", []):
            if mo["folder"].strip("/") == LORA_DIR_REL:
                out.add(mo["file"])
    return out


def list_loras() -> list[dict]:
    managed = managed_loras()
    out = []
    for p in sorted(lora_dir().glob("*.safetensors"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime, "managed": p.name in managed})
    for p in lora_dir().glob("*.part"):
        out.append({"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime, "partial": True, "managed": False})
    return out


def run_lora_link(job: Job, url: str):
    key = "lora"
    src = mf.source_from_url(url)
    job.add_item(key, "LoRA", "LoRA library")
    job.set(key, state="running", msg="Resolving link...")
    job.phase = "Downloading LoRA"
    try:
        if src["type"] == "civitai":
            r = civitai_resolve(src["url"])
            dl_url, fname = r["url"], r["filename"]
        elif src["type"] == "hf":
            dl_url, fname = hf_url(src), os.path.basename(src["file"])
        else:
            dl_url, fname = src["url"], None
        hdr = auth_headers(dl_url)
        if not fname:
            fname = probe(dl_url, hdr)["filename"] or "lora.safetensors"
        fname = safe_lora_name(fname)
        job.set(key, label=fname)
        dest = lora_dir() / fname
        if dest.exists() and dest.stat().st_size > 0:
            job.set(key, state="skip", msg="already in your library")
        else:
            download(job, key, dl_url, dest, hdr)
            if not validate_safetensors(dest):
                dest.unlink()
                raise StepError("That file isn't a valid .safetensors (maybe a login page was saved).")
            job.set(key, state="done", msg="")
        job.state = "done"
        job.phase = "Added"
    except Cancelled:
        raise
    except urllib.error.HTTPError as e:
        job.set(key, state="error", msg=http_hint(e, url))
        job.state = "failed"
        job.phase = "Failed"
    except Exception as e:  # noqa: BLE001
        job.set(key, state="error", msg=str(e))
        job.state = "failed"
        job.phase = "Failed"
        job.log(f"ERROR: {e}")


def start_lora_link(url: str) -> Job:
    return start_job(Job("Add LoRA", kind="lora"), run_lora_link, url.strip())


def lora_chunk(name: str, offset: int, total: int, stream, length: int) -> dict:
    """Receive one chunk of a (possibly >100 MB) upload. Chunks keep every request under proxy body limits."""
    name = safe_lora_name(name)
    final = lora_dir() / name
    part = final.with_name(name + ".part")
    cur = part.stat().st_size if part.exists() else 0
    if offset == 0 and cur:
        part.unlink()
        cur = 0
    if offset != cur:
        return {"ok": False, "have": cur, "error": "offset mismatch"}
    free = shutil.disk_usage(lora_dir()).free
    if offset == 0 and total + 300 * 10**6 > free:
        raise StepError("Not enough disk space for this file.")
    with open(part, "ab") as f:
        left = length
        while left > 0:
            buf = stream.read(min(1 << 20, left))
            if not buf:
                break
            f.write(buf)
            left -= len(buf)
    have = part.stat().st_size
    if left:
        return {"ok": False, "have": have, "error": "short read"}
    if have >= total:
        if not validate_safetensors(part):
            part.unlink()
            raise StepError("Upload finished but the file isn't a valid .safetensors.")
        os.replace(part, final)
        return {"ok": True, "done": True, "have": have}
    return {"ok": True, "done": False, "have": have}


def delete_lora(name: str):
    if name.endswith(".part"):
        p = lora_dir() / os.path.basename(name)
    else:
        p = lora_dir() / safe_lora_name(name)
    if p.name in managed_loras():
        raise StepError("This LoRA is installed by a workflow. Remove it from the workflow instead.")
    if p.exists():
        p.unlink()


# ==================================================================== gallery

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VID_EXT = {".mp4", ".webm", ".mov"}


def gallery(limit: int = 240) -> list[dict]:
    root = COMFY_DIR / "output"
    out = []
    if root.is_dir():
        for p in root.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMG_EXT | VID_EXT and "/.thumb" not in str(p):
                st = p.stat()
                out.append({"path": str(p.relative_to(root)), "mtime": st.st_mtime, "size": st.st_size,
                            "video": p.suffix.lower() in VID_EXT})
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out[:limit]


def safe_output_path(rel: str) -> Path | None:
    root = (COMFY_DIR / "output").resolve()
    p = (root / rel).resolve()
    if root in p.parents and p.is_file():
        return p
    return None


def lock_info() -> dict:
    return state.all().get("commits", {})
