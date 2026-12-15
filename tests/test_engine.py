"""End-to-end engine tests against local fake sources (no internet needed).

Run:  python3 -m unittest discover -s tests -v
"""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="studio-test-"))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


COMFY_PORT = free_port()
os.environ.update({
    "STUDIO_WORKSPACE": str(TMP / "ws"),
    "STUDIO_MANIFEST_DIRS": str(TMP / "manifests"),
    "COMFY_PORT": str(COMFY_PORT),
    "HF_TOKEN": "",
})
sys.path.insert(0, str(ROOT))
from studio import engine, util, manifest as mf  # noqa: E402

(TMP / "ws").mkdir(parents=True)

# ---------------------------------------------------------------- fake HTTP origin
FILES = {}
SEEN = {"ranges": [], "auth": {}}


def safetensors(n_payload: int) -> bytes:
    hdr = json.dumps({"w": {"dtype": "F16", "shape": [1], "data_offsets": [0, 2]}}).encode()
    return len(hdr).to_bytes(8, "little") + hdr + os.urandom(n_payload)


class Origin(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        SEEN["auth"][path] = self.headers.get("Authorization")
        if path.startswith("/redirect/"):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{OTHER_PORT}{path[len('/redirect'):]}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/gated":
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = FILES.get(path)
        if data is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        rng = self.headers.get("Range")
        start, end, code = 0, len(data) - 1, 200
        if rng:
            SEEN["ranges"].append((path, rng))
            a = rng.split("=")[1].split("-")
            start = int(a[0])
            if start >= len(data):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if a[1]:
                end = int(a[1])
            code = 206
        body = data[start:end + 1]
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.end_headers()
        if path.startswith("/trunc") and not rng:
            self.wfile.write(body[: len(body) // 2])   # connection drops mid-file -> client must resume
            self.wfile.flush()
            self.close_connection = True
            return
        self.wfile.write(body)


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Origin)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


ORIGIN = serve()
OTHER = serve()
PORT = ORIGIN.server_address[1]
OTHER_PORT = OTHER.server_address[1]


def sh(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


def make_repo(path: Path, files: dict) -> str:
    path.mkdir(parents=True)
    for n, c in files.items():
        (path / n).write_text(c)
    sh(["git", "init", "-q", "-b", "main"], path)
    sh(["git", "add", "-A"], path)
    sh(["git", "commit", "-qm", "init"], path)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True).stdout.strip()


def write_manifest(models, **extra):
    d = TMP / "manifests" / "t"
    if d.exists():
        shutil.rmtree(d)
    (d / "workflows").mkdir(parents=True)
    (d / "input").mkdir()
    (d / "workflows" / "T.json").write_text('{"nodes": []}')
    (d / "input" / "ref.png").write_bytes(b"\x89PNG fake")
    m = {
        "id": "t", "title": "Test", "kind": "photo",
        "base": {"repo": COMFY_REPO, "commit": COMFY_SHA, "min_version": "0.1.0", "min_vram_gb": 0},
        "profiles": [{"id": "basic", "title": "Basic"}, {"id": "full", "extends": "basic", "title": "Full"}],
        "nodes": [{"id": "node-a", "repo": NODE_REPO, "commit": NODE_SHA, "requirements": True, "profiles": ["basic"]}],
        "packages": [{"id": "noop", "pip": ["pip"], "profiles": ["basic"]}],
        "models": models, "workflows": [{"file": "T.json", "profiles": ["basic"]}], "inputs": "*",
    }
    m.update(extra)
    (d / "manifest.json").write_text(json.dumps(m))


def wait(job, timeout=120):
    t0 = time.time()
    while job.finished is None and time.time() - t0 < timeout:
        time.sleep(0.2)
    assert job.finished, "job timed out:\n" + "\n".join(job.lines[-30:])


def states(job):
    return {i["key"]: i["state"] for i in job.items}


COMFY_REPO = str(TMP / "repos" / "comfy")
COMFY_SHA = make_repo(Path(COMFY_REPO), {
    "main.py": ("import sys, http.server\n"
                "port = int(sys.argv[sys.argv.index('--port') + 1])\n"
                "http.server.HTTPServer(('0.0.0.0', port), http.server.SimpleHTTPRequestHandler).serve_forever()\n"),
    "requirements.txt": "# nothing\n", "comfyui_version.py": '__version__ = "0.25.1"\n'})
NODE_REPO = str(TMP / "repos" / "node-a")
NODE_SHA = make_repo(Path(NODE_REPO), {"__init__.py": "", "requirements.txt": "pip\n"})

MODEL = safetensors(3_000_000)
LORA = safetensors(200_000)
FILES["/m/model.safetensors"] = MODEL
FILES["/m/lora.safetensors"] = LORA
FILES["/trunc/model.safetensors"] = MODEL

MODELS = [
    {"file": "model.safetensors", "folder": "models/diffusion_models", "size": len(MODEL), "profiles": ["basic"],
     "sources": [{"type": "url", "url": f"http://127.0.0.1:{PORT}/m/model.safetensors"}]},
    {"file": "lora.safetensors", "folder": "models/loras", "size": len(LORA), "profiles": ["basic"],
     "sources": [{"type": "url", "url": f"http://127.0.0.1:{PORT}/redirect/m/lora.safetensors"}]},
]


class EngineTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        engine.comfy_stop()

    def install(self, sel=(("t", "basic"),)):
        job = engine.start_install(list(sel))
        wait(job)
        return job

    # ordered by name -> test_1.. run sequentially on shared workspace
    def test_1_full_install(self):
        write_manifest(MODELS)
        job = self.install()
        st = states(job)
        self.assertEqual(job.state, "done", "\n".join(job.lines[-40:]))
        self.assertEqual(st["model:model.safetensors"], "done")
        self.assertEqual(st["model:lora.safetensors"], "done")
        self.assertEqual(st["node:node-a"], "done")
        self.assertEqual(st["workflow:T.json"], "done")
        self.assertEqual(st["input:ref.png"], "done")
        self.assertTrue(engine.comfy_running())
        c = util.COMFY_DIR
        self.assertEqual((c / "models/diffusion_models/model.safetensors").read_bytes(), MODEL)
        self.assertTrue((c / "user/default/workflows/T.json").exists())
        self.assertTrue((c / "input/ref.png").exists())
        self.assertTrue((c / "custom_nodes/node-a/.git").exists())
        self.assertEqual(engine.git_head(c / "custom_nodes/node-a"), NODE_SHA)
        self.assertFalse(list(c.rglob("*.part")))

    def test_2_idempotent(self):
        job = self.install()
        st = states(job)
        self.assertEqual(job.state, "done")
        for k in ("model:model.safetensors", "model:lora.safetensors", "node:node-a", "package:noop",
                  "workflow:T.json", "input:ref.png"):
            self.assertEqual(st[k], "skip", f"{k}: {st[k]}")
        plan = engine.make_plan([("t", "basic")])
        self.assertEqual(plan["totals"]["installed"], plan["totals"]["count"])
        self.assertEqual(plan["totals"]["remaining"], 0)

    def test_3_resume_partial(self):
        f = util.COMFY_DIR / "models/diffusion_models/model.safetensors"
        f.unlink()
        part = f.with_name(f.name + ".part")
        part.write_bytes(MODEL[:1_000_000])
        self.assertEqual(engine.item_status(mf.select_items(mf.load_all()["t"], "basic")[2])["state"], "partial")
        SEEN["ranges"].clear()
        job = self.install()
        self.assertEqual(job.state, "done", "\n".join(job.lines[-30:]))
        self.assertIn(("/m/model.safetensors", "bytes=1000000-"), SEEN["ranges"])
        self.assertEqual(f.read_bytes(), MODEL)

    def test_4_cross_host_redirect_drops_auth(self):
        SEEN["auth"].clear()
        r = engine.http_open(f"http://127.0.0.1:{PORT}/redirect/m/lora.safetensors", {"Authorization": "Bearer SECRET"})
        r.read()
        self.assertEqual(SEEN["auth"].get("/redirect/m/lora.safetensors"), "Bearer SECRET")
        self.assertIsNone(SEEN["auth"].get("/m/lora.safetensors"))

    def test_5_truncated_connection_resumes(self):
        m = [dict(MODELS[0], file="trunc.safetensors",
                  sources=[{"type": "url", "url": f"http://127.0.0.1:{PORT}/trunc/model.safetensors"}])]
        write_manifest(m)
        job = self.install()
        self.assertEqual(job.state, "done", "\n".join(job.lines[-30:]))
        self.assertEqual((util.COMFY_DIR / "models/diffusion_models/trunc.safetensors").read_bytes(), MODEL)

    def test_6_wrong_size_rejected(self):
        m = [dict(MODELS[0], file="big.safetensors", size=len(MODEL) * 2)]
        write_manifest(m)
        job = self.install()
        self.assertEqual(job.state, "attention")
        self.assertEqual(states(job)["model:big.safetensors"], "error")
        self.assertFalse((util.COMFY_DIR / "models/diffusion_models/big.safetensors").exists())
        self.assertTrue(engine.comfy_running())  # one bad file doesn't block ComfyUI

    def test_7_bigger_than_expected_warns(self):
        m = [dict(MODELS[0], file="small.safetensors", size=int(len(MODEL) * 0.8))]
        write_manifest(m)
        job = self.install()
        self.assertEqual(states(job)["model:small.safetensors"], "warn")
        self.assertTrue((util.COMFY_DIR / "models/diffusion_models/small.safetensors").exists())

    def test_8_needs_source_then_override(self):
        m = [dict(MODELS[0], file="later.safetensors", sources=[])]
        write_manifest(m)
        job = self.install()
        self.assertEqual(states(job)["model:later.safetensors"], "needs_source")
        self.assertEqual(job.state, "attention")
        util.overrides.set("model:later.safetensors", f"http://127.0.0.1:{PORT}/m/model.safetensors")
        job = self.install()
        self.assertEqual(states(job)["model:later.safetensors"], "done", "\n".join(job.lines[-20:]))
        self.assertEqual(job.state, "done")

    def test_9_gated_message(self):
        m = [dict(MODELS[0], file="gated.safetensors", sources=[{"type": "url", "url": f"http://127.0.0.1:{PORT}/gated"}])]
        write_manifest(m)
        job = self.install()
        it = next(i for i in job.items if i["key"] == "model:gated.safetensors")
        self.assertEqual(it["state"], "error")
        self.assertIn("denied", it["msg"].lower())

    def test_a_lora_chunk_upload(self):
        data = safetensors(2_500_000)
        name, total, step = "up.safetensors", len(data), 1_000_000
        off = 0
        while off < total:
            chunk = data[off:off + step]
            res = engine.lora_chunk(name, off, total, io.BytesIO(chunk), len(chunk))
            self.assertTrue(res["ok"])
            off += len(chunk)
        self.assertTrue(res["done"])
        self.assertEqual((engine.lora_dir() / name).read_bytes(), data)
        # resuming at a wrong offset is reported (client re-syncs), never silently applied
        engine.lora_chunk("half.safetensors", 0, 10_000_000, io.BytesIO(b"x" * 10), 10)
        bad = engine.lora_chunk("half.safetensors", 5, 10_000_000, io.BytesIO(b"x"), 1)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["have"], 10)
        for evil in ("evil.txt", "../x.safetensors", "/etc/passwd", ".hidden.safetensors"):
            with self.assertRaises(engine.StepError):
                engine.lora_chunk(evil, 0, 1, io.BytesIO(b"x"), 1)
        engine.delete_lora("half.safetensors.part")

    def test_b_lora_link_job(self):
        job = engine.start_lora_link(f"http://127.0.0.1:{PORT}/m/lora.safetensors")
        wait(job)
        self.assertIn(job.state, ("done",), "\n".join(job.lines))
        self.assertTrue(any(l["name"] == "lora.safetensors" for l in engine.list_loras()))

    def test_c_parse_size_and_hf_url(self):
        self.assertEqual(util.parse_size("13.14 GB"), 13_140_000_000)
        self.assertEqual(util.parse_size("254 MB"), 254_000_000)
        self.assertIsNone(util.parse_size("unknown"))
        self.assertEqual(mf.source_from_url("https://huggingface.co/a/b/blob/main/x/y.safetensors"),
                         {"type": "hf", "repo": "a/b", "revision": "main", "file": "x/y.safetensors"})
        self.assertEqual(mf.source_from_url("https://civitai.com/models/12?modelVersionId=3")["type"], "civitai")



class BundledNodeTest(unittest.TestCase):
    def test_bundled_node_copies_and_tracks_changes(self):
        src = TMP / "bundle-src" / "mynodes"
        src.mkdir(parents=True)
        (src / "__init__.py").write_text("NODE_CLASS_MAPPINGS = {}\n")

        class J:
            def set(self, *a, **k): pass
            def log(self, *a, **k): pass

        it = {"id": "mynodes", "key": "node:mynodes", "kind": "node", "dir": "mynodes",
              "bundled_src": str(src), "requirements": False}
        self.assertEqual(engine.item_status(it)["state"], "missing")
        engine.install_node(J(), it)
        self.assertTrue((engine.COMFY_DIR / "custom_nodes" / "mynodes" / "__init__.py").exists())
        self.assertEqual(engine.item_status(it)["state"], "installed")
        (src / "extra.py").write_text("x = 1\n")
        self.assertEqual(engine.item_status(it)["state"], "missing")
        engine.install_node(J(), it)
        self.assertEqual(engine.item_status(it)["state"], "installed")

if __name__ == "__main__":
    unittest.main(verbosity=2)


class MetamorphManifestTest(unittest.TestCase):
    def test_total_matches_spec(self):
        from studio import manifest as mf
        m = mf.load_all()["metamorph"]
        sizes = [mo["size"] for mo in m["models"]]
        self.assertEqual(sum(sizes), 57689902429)
        self.assertEqual(len(sizes), 8)

    def test_bundled_pack_copies_identical(self):
        import filecmp
        a = "manifests/lumen/nodes/comfyui-synara-nodes"
        b = "manifests/metamorph/nodes/comfyui-synara-nodes"
        cmp = filecmp.dircmp(a, b)
        def same(c):
            return not (c.left_only or c.right_only or c.diff_files) and all(same(s) for s in c.subdirs.values())
        self.assertTrue(same(cmp))


class ReleaseZipTest(unittest.TestCase):
    def test_extract_flattens_top_folder_and_checks_provides(self):
        import tempfile, zipfile, pathlib
        from studio import engine

        class J:
            def set(self, *a, **k): pass
            def log(self, *a): pass

        d = pathlib.Path(tempfile.mkdtemp())
        with zipfile.ZipFile(d / "r.zip", "w") as z:
            z.writestr("pkg/__init__.py", "x")
            z.writestr("pkg/core.cpython-311-x86_64-linux-gnu.so", "bin")
        it = {"key": "k", "provides": "core.cpython-311-*.so"}
        engine._extract_release(J(), it, d, "r.zip")
        self.assertTrue((d / "__init__.py").exists())
        with self.assertRaises(engine.StepError):
            engine._extract_release(J(), {"key": "k", "provides": "core.cpython-312-*.so"}, d, "r.zip")
