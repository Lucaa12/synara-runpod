"""Synara Studio HTTP server (stdlib only). UI on :8080, ComfyUI on :8188."""
from __future__ import annotations

import base64
import hmac
import json
import mimetypes
import re
import os
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import engine, manifest as mf, util
from .util import settings

PASSWORD = os.environ.get("STUDIO_PASSWORD", "")


class Handler(BaseHTTPRequestHandler):
    server_version = "SynaraStudio/" + util.VERSION
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ plumbing
    def log_message(self, fmt, *args):  # quiet
        if os.environ.get("STUDIO_DEBUG"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _authorized(self) -> bool:
        if not PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                user_pass = base64.b64decode(h[6:]).decode()
                return hmac.compare_digest(user_pass.split(":", 1)[-1], PASSWORD)
            except Exception:  # noqa: BLE001
                return False
        return False

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, code: int = 200):
        self._send(code, json.dumps(data).encode(), "application/json")

    def error(self, code: int, msg: str):
        self.json({"error": msg}, code)

    def body_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        if n > 2_000_000:
            raise ValueError("body too large")
        try:
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except ValueError:
            raise ValueError("invalid JSON")

    def _dispatch(self, method: str):
        if not self._authorized():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Synara Studio"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        u = urlparse(self.path)
        path, q = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if path.startswith("/api/"):
                fn = ROUTES.get((method, path))
                if fn is None:
                    # delete /api/loras/<name>
                    if method == "DELETE" and path.startswith("/api/loras/"):
                        return self.api_lora_delete(unquote(path[len("/api/loras/"):]))
                    return self.error(404, "unknown endpoint")
                return fn(self, q)
            if method in ("GET", "HEAD"):
                return self.static(path)
            self.error(405, "method not allowed")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except engine.StepError as e:
            self.error(400, str(e))
        except ValueError as e:
            self.error(400, str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            try:
                self.error(500, f"internal error: {e}")
            except OSError:
                pass

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    # -------------------------------------------------------------- static
    def static(self, path: str):
        if path.startswith("/manifest-asset/"):
            parts = path.split("/", 3)
            if len(parts) == 4:
                m = mf.load_all().get(parts[2])
                if m:
                    base = Path(m["_dir"]).resolve()
                    p = (base / unquote(parts[3])).resolve()
                    if base in p.parents and p.is_file():
                        return self.file(p)
            return self.error(404, "not found")
        if path == "/":
            path = "/index.html"
        p = (util.UI_DIR / unquote(path.lstrip("/"))).resolve()
        if util.UI_DIR.resolve() in p.parents and p.is_file():
            return self.file(p)
        return self.error(404, "not found")

    def file(self, p: Path, cache: bool = False):
        ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
        size = p.stat().st_size
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip()) if rng else None
        if m and (m.group(1) or m.group(2)):          # video needs byte ranges (Safari)
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(size - int(m.group(2)), 0)
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        left = end - start + 1
        with open(p, "rb") as f:
            f.seek(start)
            while left > 0:
                b = f.read(min(1 << 20, left))
                if not b:
                    break
                self.wfile.write(b)
                left -= len(b)

    # ----------------------------------------------------------------- api
    def api_overview(self, q):
        job = engine.current_job()
        self.json({
            "brand": util.BRAND, "version": util.VERSION,
            "gpu": util.gpu_info(), "disk": util.disk_info(),
            "comfy": engine.comfy_status(),
            "settings": settings.public(),
            "workflows": engine.overview_workflows(),
            "job": {"id": job.id, "state": job.state, "pct": job.snapshot()["pct"], "title": job.title,
                    "kind": job.kind} if job else None,
            "protected": bool(PASSWORD),
        })

    def api_plan(self, q):
        wid, pid = q.get("workflow"), q.get("profile")
        if q.get("everything"):
            return self.json(engine.make_plan(everything=True))
        if not wid or not pid:
            return self.error(400, "workflow and profile required")
        self.json(engine.make_plan([(wid, pid)]))

    def api_install(self, q):
        b = self.body_json()
        ev = bool(b.get("everything"))
        sel = [(s["workflow"], s["profile"]) for s in b.get("selection", [])] if not ev else None
        if not ev and not sel:
            return self.error(400, "nothing selected")
        plan = engine.make_plan(sel, everything=ev)
        need = [n["id"] for n in plan["notices"] if n.get("ack")]
        missing = [n for n in need if n not in set(b.get("acks", []))]
        if missing:
            return self.error(400, "Please confirm the licence notes first.")
        if not plan["checks"]["disk"]["ok"] and plan["totals"]["remaining"]:
            return self.error(400, "Not enough free disk space for this install.")
        job = engine.start_install(sel, ev)
        self.json({"job": job.id})

    def api_job(self, q):
        job = engine.current_job()
        if not job:
            return self.json({"job": None})
        self.json({"job": job.snapshot(int(q.get("since", 0)))})

    def api_job_cancel(self, q):
        job = engine.current_job()
        if job and job.state == "running":
            job.cancel.set()
        self.json({"ok": True})

    def api_source(self, q):
        b = self.body_json()
        key, url = b.get("key", ""), (b.get("url") or "").strip()
        if not key.startswith(("model:", "node:")):
            return self.error(400, "bad key")
        if url and not url.lower().startswith("http"):
            return self.error(400, "Please paste a full https:// link.")
        util.overrides.set(key, url)
        self.json({"ok": True})

    def api_settings_get(self, q):
        self.json(settings.public())

    def api_settings_set(self, q):
        b = self.body_json()
        kw = {}
        for k in ("hf_token", "civitai_token", "github_token"):
            if k in b:
                kw[k] = str(b[k]).strip()
        if "auto_start" in b:
            kw["auto_start"] = bool(b["auto_start"])
        settings.update(**{k: v for k, v in kw.items()})
        self.json(settings.public())

    def api_comfy(self, q):
        act = self.body_json().get("action")
        if act == "start":
            threading.Thread(target=_safe(engine.comfy_start), daemon=True).start()
        elif act == "stop":
            engine.comfy_stop()
        elif act == "restart":
            def r():
                engine.comfy_stop()
                time.sleep(1)
                engine.comfy_start()
            threading.Thread(target=_safe(r), daemon=True).start()
        else:
            return self.error(400, "bad action")
        self.json(engine.comfy_status())

    def api_comfy_log(self, q):
        self._send(200, engine.comfy_log_tail(int(q.get("tail", 200))).encode(), "text/plain; charset=utf-8")

    def api_gallery(self, q):
        self.json({"items": engine.gallery()})

    def api_file(self, q):
        p = engine.safe_output_path(q.get("p", ""))
        if not p:
            return self.error(404, "not found")
        self.file(p, cache=True)

    def api_loras(self, q):
        self.json({"items": engine.list_loras(), "dir": str(engine.lora_dir())})

    def api_lora_link(self, q):
        url = (self.body_json().get("url") or "").strip()
        if not url.lower().startswith("http"):
            return self.error(400, "Paste a full https:// link.")
        job = engine.start_lora_link(url)
        self.json({"job": job.id})

    def api_lora_chunk(self, q):
        name = q.get("name", "")
        offset, total = int(q.get("offset", 0)), int(q.get("total", 0))
        length = int(self.headers.get("Content-Length") or 0)
        res = engine.lora_chunk(name, offset, total, self.rfile, length)
        self.json(res, 200 if res.get("ok") else 409)

    def api_lora_status(self, q):
        name = engine.safe_lora_name(q.get("name", ""))
        part = engine.lora_dir() / (name + ".part")
        self.json({"have": part.stat().st_size if part.exists() else 0})

    def api_lora_delete(self, name):
        engine.delete_lora(name)
        self.json({"ok": True})

    def api_lock(self, q):
        self.json(engine.lock_info())


def _safe(fn):
    def w():
        try:
            fn()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    return w


ROUTES = {
    ("GET", "/api/overview"): Handler.api_overview,
    ("GET", "/api/plan"): Handler.api_plan,
    ("POST", "/api/install"): Handler.api_install,
    ("GET", "/api/job"): Handler.api_job,
    ("POST", "/api/job/cancel"): Handler.api_job_cancel,
    ("POST", "/api/source"): Handler.api_source,
    ("GET", "/api/settings"): Handler.api_settings_get,
    ("POST", "/api/settings"): Handler.api_settings_set,
    ("POST", "/api/comfy"): Handler.api_comfy,
    ("GET", "/api/comfy/log"): Handler.api_comfy_log,
    ("GET", "/api/gallery"): Handler.api_gallery,
    ("GET", "/api/file"): Handler.api_file,
    ("GET", "/api/loras"): Handler.api_loras,
    ("POST", "/api/loras/link"): Handler.api_lora_link,
    ("POST", "/api/loras/chunk"): Handler.api_lora_chunk,
    ("GET", "/api/loras/status"): Handler.api_lora_status,
    ("GET", "/api/lock"): Handler.api_lock,
}


def autostart():
    time.sleep(2)
    if settings.public()["auto_start"] and engine.base_installed() and not engine.comfy_running():
        try:
            engine.comfy_start(wait=600)
        except Exception:  # noqa: BLE001
            traceback.print_exc()


def main():
    util.DATA_DIR.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("0.0.0.0", util.STUDIO_PORT), Handler)
    srv.daemon_threads = True
    print(f"Synara Studio {util.VERSION} on :{util.STUDIO_PORT} (workspace {util.WORKSPACE})", flush=True)
    threading.Thread(target=autostart, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
