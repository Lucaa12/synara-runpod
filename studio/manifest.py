"""Manifest loading and plan building.

A manifest (manifests/<id>/manifest.json) is the ONLY thing you add to support a new workflow.
See manifests/lumen/manifest.json for the full schema in use and the README for field docs.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from . import util


class ManifestError(Exception):
    pass


# --------------------------------------------------------------------- loading

def load_all() -> dict[str, dict]:
    found: dict[str, dict] = {}
    for root in util.manifest_dirs():
        if not root.is_dir():
            continue
        for mf in sorted(root.glob("*/manifest.json")):
            data = util.read_json(mf)
            if not isinstance(data, dict):
                continue
            wid = data.get("id") or mf.parent.name
            data["id"] = wid
            data["_dir"] = str(mf.parent)
            found[wid] = data  # later dirs (user volume) override built-ins
    return found


def effective_profiles(m: dict, pid: str) -> list[str]:
    """Profile ids that contribute items to `pid` (follows `extends`)."""
    profs = {p["id"]: p for p in m.get("profiles", [])}
    if pid not in profs:
        raise ManifestError(f"{m['id']}: unknown profile '{pid}'")
    out, seen, cur = [], set(), pid
    while cur and cur not in seen:
        seen.add(cur)
        out.append(cur)
        ext = profs.get(cur, {}).get("extends")
        cur = ext
    return out


def everything_profile(m: dict) -> str:
    return m.get("everything") or m["profiles"][-1]["id"]


# ------------------------------------------------------------------- sources

def source_from_url(url: str) -> dict:
    """Classify a pasted link (CivitAI page, HF file, direct URL)."""
    u = urlparse(url.strip())
    host = (u.netloc or "").lower()
    path = u.path
    if host.endswith(("civitai.com", "civitai.red")):
        return {"type": "civitai", "url": url.strip()}
    if host.endswith("huggingface.co") or host == "hf.co":
        m = re.match(r"^/([^/]+/[^/]+)/(?:blob|resolve)/([^/]+)/(.+)$", path)
        if m:
            return {"type": "hf", "repo": m.group(1), "revision": m.group(2), "file": m.group(3).split("?")[0]}
    return {"type": "url", "url": url.strip()}


def _norm_sources(raw, override: dict | None) -> list[dict]:
    if override and override.get("url"):
        return [source_from_url(override["url"])]
    if not raw:
        return []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    out = []
    for s in raw:
        if isinstance(s, str):
            s = source_from_url(s)
        if isinstance(s, dict) and s.get("type"):
            out.append(s)
    return out


def describe_source(src: dict) -> str:
    t = src.get("type")
    if t == "hf":
        return f"{src['repo']} · Hugging Face"
    if t == "civitai":
        return "CivitAI"
    if t == "url":
        return urlparse(src["url"]).netloc or "direct link"
    return t or "?"


# --------------------------------------------------------------------- items

def _in_profile(item: dict, eff: list[str], everything: bool) -> bool:
    if everything:
        return True
    profs = item.get("profiles")
    if not profs:
        return True
    return any(p in eff for p in profs)


def select_items(m: dict, pid: str, everything: bool = False) -> list[dict]:
    """Flatten a manifest profile into ordered, normalised install items."""
    eff = effective_profiles(m, pid)
    ov = util.overrides.all()
    wid = m["id"]
    items: list[dict] = []

    def add(kind, ident, label, **kw):
        key = f"{kind}:{ident}"
        d = {"key": key, "wf": wid, "kind": kind, "id": ident, "label": label}
        d.update(kw)
        items.append(d)

    for n in m.get("nodes", []):
        if not _in_profile(n, eff, everything):
            continue
        key = f"node:{n['id']}"
        repo = n.get("repo")
        ovr = ov.get(key)
        if ovr and ovr.get("url"):
            repo = ovr["url"]
        bsrc = None
        if n.get("bundled"):
            cand = Path(m["_dir"]) / n["bundled"]
            if cand.is_dir():
                bsrc = str(cand)
        add(
            "node", n["id"], n.get("name", n["id"]),
            dir=n.get("dir") or (Path(urlparse(repo).path).stem if repo else n["id"]),
            repo=repo, commit=n.get("commit"), ref=n.get("ref"), manager_id=n.get("manager_id"),
            requirements=bool(n.get("requirements", False)), license=n.get("license"),
            optional=bool(n.get("optional", False)), note=n.get("note"),
            bundled_src=bsrc, release_zip=n.get("release_zip"), provides=n.get("provides"),
            group="Custom nodes", needs_source=not (repo or n.get("manager_id") or bsrc),
        )

    for p in m.get("packages", []):
        if not _in_profile(p, eff, everything):
            continue
        add("package", p["id"], p.get("name", p["id"]), pip=list(p.get("pip", [])),
            group="Python packages", detail=" ".join(p.get("pip", [])), optional=bool(p.get("optional", False)))

    for mo in m.get("models", []):
        if not _in_profile(mo, eff, everything):
            continue
        key = f"model:{mo['file']}"
        sources = _norm_sources(mo.get("sources", mo.get("source")), ov.get(key))
        add(
            "model", mo["file"], mo.get("name", mo["file"]),
            file=mo["file"], folder=mo["folder"].strip("/"), size=util.parse_size(mo.get("size")),
            sources=sources, license=mo.get("license"), optional=bool(mo.get("optional", False)),
            gated=bool(mo.get("gated", False)), note=mo.get("note"), sha256=mo.get("sha256"),
            tolerance=float(mo.get("size_tolerance", m.get("size_tolerance", 0.03))),
            group="Models", needs_source=not sources,
            detail=mo["folder"].strip("/") + "/",
        )

    for pf in m.get("prefetch", []):
        if not _in_profile(pf, eff, everything):
            continue
        add(
            "prefetch", pf["id"], pf.get("name", pf["id"]), file=pf["file"], repo=pf["repo"],
            revision=pf.get("revision", "main"), dest=pf["dest"], size=util.parse_size(pf.get("size")),
            optional=True, group="First-run downloads", detail=pf["dest"],
            sources=[{"type": "hf", "repo": pf["repo"], "file": pf["file"], "revision": pf.get("revision", "main")}],
        )

    for wf in m.get("workflows", []):
        if not _in_profile(wf, eff, everything):
            continue
        src = Path(m["_dir"]) / "workflows" / wf["file"]
        add("workflow", wf["file"], wf.get("name", wf["file"]), file=wf["file"], src_dir=str(src.parent),
            dest=f"user/default/workflows/{wf['file']}", group="Workflows & files", optional=False,
            detail="user/default/workflows/", missing_file=not src.exists(),
            note=None if src.exists() else f"Not found in manifests/{wid}/workflows/. Add the file and rebuild the image.")

    inp = m.get("inputs", "*")
    idir = Path(m["_dir"]) / "input"
    if inp and idir.is_dir():
        ok = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov", ".json", ".txt"} - {".txt"}
        names = sorted(p.name for p in idir.iterdir()
                       if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in ok) if inp == "*" else list(inp)
        for name in names:
            add("input", name, name, file=name, src_dir=str(idir), dest=f"input/{name}", group="Workflows & files",
                optional=True, detail="input/")
    return items


def build_selection(selection: list[tuple[str, str]] | None = None, everything: bool = False):
    """Returns (items, bases, notices). Items are de-duplicated across workflows by key."""
    mans = load_all()
    items: list[dict] = []
    notices: list[dict] = []
    bases: list[dict] = []
    seen: set[str] = set()
    seen_notice: set[str] = set()
    todo: list[tuple[str, str, bool]] = []
    if everything:
        todo = [(wid, everything_profile(m), True) for wid, m in mans.items()]
    else:
        todo = [(w, p, False) for w, p in (selection or [])]
    for wid, pid, ev in todo:
        m = mans.get(wid)
        if not m:
            raise ManifestError(f"unknown workflow '{wid}'")
        eff = effective_profiles(m, pid)
        bases.append({"wf": wid, **(m.get("base", {}))})
        for it in select_items(m, pid, everything=ev):
            if it["key"] in seen:
                continue
            seen.add(it["key"])
            items.append(it)
        for nt in m.get("notices", []):
            if nt["id"] in seen_notice:
                continue
            if _in_profile(nt, eff, ev):
                seen_notice.add(nt["id"])
                notices.append(nt)
    return items, bases, notices


def merged_base(bases: list[dict]) -> dict:
    """Combine base requirements of several workflows (strictest wins; first pinned commit wins)."""
    out: dict = {"min_vram_gb": 0, "recommended_disk_gb": 0}
    for b in bases:
        for k in ("min_vram_gb", "recommended_disk_gb"):
            out[k] = max(out.get(k, 0), b.get(k, 0) or 0)
        for k in ("repo", "commit", "ref", "min_version", "vram_note"):
            if b.get(k) and not out.get(k):
                out[k] = b[k]
    return out
