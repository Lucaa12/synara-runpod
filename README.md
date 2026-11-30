# Synara Studio: one-click ComfyUI template for RunPod

A small RunPod template (Docker image + web UI) that installs everything a ComfyUI workflow needs
(ComfyUI itself, custom nodes, Python packages, models, LoRAs, the workflow files) with one button,
then starts ComfyUI and gives you an **Open ComfyUI** button.

Each workflow is described by a **manifest**. Adding a workflow means adding a manifest folder, not changing code.

```
pod :8080  Synara Studio  (install UI, gallery, LoRA library)   <- stdlib Python, no dependencies
pod :8188  ComfyUI        (started by Studio after the install, and again on every pod restart)
/workspace (persistent volume)
  ComfyUI/ (models, custom_nodes, input, output, user/default/workflows)
  venv/    (ComfyUI's own Python env; node requirements install here)
  studio/  (settings + tokens (chmod 600), state.json, logs, optional extra manifests)
```

## Deploy

1. Build and push the image (`.github/workflows/docker.yml` does this to GHCR on push, after running the tests):
   `docker build -t ghcr.io/<org>/synara-studio:latest . && docker push ghcr.io/<org>/synara-studio:latest`
2. Create a RunPod template from `runpod-template.json` (image, ports `8080/http, 8188/http`, volume 60 GB at `/workspace`).
   Put `HF_TOKEN` / `CIVITAI_TOKEN` / `GITHUB_TOKEN` in RunPod secrets if you want them pre-filled; they can also be pasted in the Studio menu.
3. Deploy on a **24 GB+ GPU** with the volume attached, open port **8080**, pick **Lumen Basic** or **Lumen Full**, press Install.

Set `STUDIO_PASSWORD` in the template env to put HTTP basic auth in front of Studio (RunPod proxy URLs are unguessable but public).
ComfyUI on :8188 has no auth, as on any RunPod ComfyUI template.

## What the installer does

For the selected profile, in order. Every step is idempotent: re-running skips what is installed.

| Step | Detail |
|---|---|
| ComfyUI | `git init/fetch/checkout` into `/workspace/ComfyUI` at `base.commit` (or latest `master` if unpinned, with a warning). Creates `/workspace/venv` (`--system-site-packages`, reuses the image's torch). torch/torchvision/torchaudio are **pinned via a pip constraints file** so no node's `requirements.txt` can replace them. |
| Custom nodes | `git` clone at the pinned `commit` into `custom_nodes/<dir>`, then `pip install -r requirements.txt` if `requirements: true` (re-run only when the file or commit changes). Private repos work with a GitHub token. |
| Python packages | `pip install` the manifest's `packages` into ComfyUI's venv. |
| Models | Resumable download (`.part` + HTTP Range), retries with backoff, free-disk check, then size verification (below). Hugging Face token used only for HF hosts; **never forwarded across redirects** to CDNs. |
| First-run downloads | DWPose detectors are prefetched so the first pose run doesn't stall (best effort, warnings only). |
| Workflows / inputs | `workflows/*.json` copied to `user/default/workflows/`, reference images to `input/`. An edited workflow is backed up to `.bak` before an updated version replaces it. |
| Start | Launches ComfyUI on `:8188`, waits for the port, enables **Open ComfyUI**. |

**Size verification**: the server's Content-Length must match what arrived exactly (truncated downloads retry/resume).
Against the manifest size (`size_tolerance`, default 3 %): *smaller* than expected is an error and the file is removed (wrong variant or truncated source);
*larger* is only a warning. Sizes are decimal GB, as Hugging Face shows them. A bad or unreachable item never blocks ComfyUI from starting;
the job ends as "needs attention" and finished items are skipped on retry.

Items with no download link yet (`"sources": []`) show a **Needs link** field in the install sheet. Paste a CivitAI, Hugging Face or direct link
and it is stored on the volume (`studio/overrides.json`), no rebuild needed. Put it in the manifest once you know it.

## Manifest reference (`manifests/<id>/manifest.json`)

```jsonc
{
  "id": "lumen", "title": "Lumen", "kind": "photo",          // kind: photo | video (the Photo/Video toggle)
  "base": { "repo": "...ComfyUI.git", "commit": null,        // pin this for reproducible pods
            "min_version": "0.25.0", "min_vram_gb": 24, "recommended_disk_gb": 50 },
  "profiles": [ { "id": "basic", "title": "Lumen Basic" },
                { "id": "full", "extends": "basic", "title": "Lumen Full" } ],  // full = basic + its own items
  "everything": "full",                                       // profile used by "Install everything"
  "notices": [ { "id": "..", "level": "warn", "ack": true, "title": "..", "text": ".." } ],  // ack = must tick before install
  "nodes":    [ { "id", "repo", "commit", "dir", "requirements": true, "manager_id", "license", "optional", "profiles": ["basic"] } ],
  "packages": [ { "id", "pip": ["kornia", "scipy"], "profiles": [..] } ],
  "models":   [ { "file", "folder", "size": "13.14 GB", "profiles": [..], "sha256", "gated", "license",
                  "sources": [ {"type":"hf","repo":"org/name","file":"path/in/repo.safetensors"},   // tried in order
                               {"type":"civitai","url":"https://civitai.com/models/..."},
                               {"type":"url","url":"https://..."} ] } ],
  "prefetch": [ { "id", "repo", "file", "dest", "profiles": [..] } ],   // best-effort extra downloads
  "workflows": [ { "file": "Lumen.json", "profiles": [..] } ],          // from manifests/<id>/workflows/
  "inputs": "*"                                                         // images in manifests/<id>/input/
}
```

An item with no `profiles` is in every profile; `extends` makes `full` include everything tagged `basic`.
A node with `manager_id` and no `repo` is resolved through ComfyUI-Manager's node list. If a Hugging Face path 404s, the repo tree is searched for the same file name.
Manifests are loaded from `manifests/` in the image and `/workspace/studio/manifests/` on the volume (the volume one wins), so you can try a manifest without rebuilding.

### Adding a workflow
1. `mkdir manifests/<id>`, drop the workflow `.json` files in `manifests/<id>/workflows/` and reference images in `input/`.
2. `python3 tools/scan_workflow.py manifests/<id>/workflows/*.json --manifest manifests/<id>/manifest.json`
   lists the node packs (with pinned commits where the workflow recorded a git hash) and model files it references, and diffs them against your manifest.
3. Write `manifest.json`. It appears as a card in Studio. Run `python3 -m unittest discover -s tests` before pushing.

### Pinning
After an install, `GET /api/lock` (or `/workspace/studio/state.json`) shows the exact commit resolved for ComfyUI and every node. Paste those into the manifest as `commit`.

## Still open for Lumen (what the manifest needs from you)

| Item | Status |
|---|---|
| `Lumen.json`, `Lumen-basic.json` | Not in the repo yet. Drop them into `manifests/lumen/workflows/`. Until then the install sheet shows "File missing". |
| ComfyUI commit | Unpinned (latest master, which must be >= 0.25.0 for native Krea 2). Pin once you know a good one. |
| Synara nodes, Synara Graphite repos | URLs TBD. Paste in the sheet or set `repo`/`commit`. |
| CRT nodes | Set to `github.com/PGCRT/CRT-Nodes` (found via ComfyUI Manager listings). **Please confirm** it is the pack your workflow uses. Its README asks for `pip install -r requirements.txt`, so that is enabled. |
| skindetails_krea2_loraholic, RealisticSnapshotKrea2V2, SYNARA-UNPOSED v1.0 | No source yet (likely CivitAI / our own hosting). Paste links in the sheet. |
| Krea 2 fp8, Qwen3-VL 4B fp8, Qwen image VAE | Sources found: `Comfy-Org/Krea-2` (+ `Comfy-Org/Qwen3-VL` as fallback) and `Comfy-Org/Qwen-Image_ComfyUI`. Whether the Krea 2 Community License gates them for your account is untested, so a HF token field is in the sheet. |
| Pose ControlNet LoRA | `thedeoxen/Krea-2-pose-controlnet` (file name confirmed, Apache-2.0). Size unknown, so only the server's Content-Length is checked. |
| DWPose prefetch paths | Destination under `custom_nodes/comfyui_controlnet_aux/ckpts/<repo>/` follows controlnet_aux's cache layout from memory; it is best-effort and worth confirming on the first Full run. |

## Notes
* **Upload limit**: RunPod's proxy caps request bodies (~100 MB), so LoRA uploads are sent in 32 MB resumable chunks.
* **Licences**: the Krea 2 Community License is custom, not OSI open source; Studio makes you tick an acknowledgement before installing. Node licences are shown per item.
* **Tests**: `python3 -m unittest discover -s tests -v` runs the engine end to end against local fake sources (resume, truncation, redirects, size policy, idempotence, uploads); no internet or GPU needed.
