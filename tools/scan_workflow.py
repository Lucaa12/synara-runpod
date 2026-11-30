#!/usr/bin/env python3
"""Scan ComfyUI workflow JSON(s) and print what a manifest needs.

    python3 tools/scan_workflow.py Lumen.json Lumen-basic.json
    python3 tools/scan_workflow.py Lumen.json --manifest manifests/lumen/manifest.json

Reads node `properties` (cnr_id / aux_id / ver / models) and model-looking widget values, including
nodes inside subgraph definitions. With --manifest it diffs against an existing manifest.
"""
import argparse
import json
import re
import sys
from pathlib import Path

MODEL_EXT = (".safetensors", ".ckpt", ".pt", ".pth", ".onnx", ".gguf", ".bin")
HEX = re.compile(r"^[0-9a-f]{7,40}$")


def walk_nodes(wf):
    for n in wf.get("nodes", []):
        yield n
    for sg in (wf.get("definitions", {}) or {}).get("subgraphs", []) or []:
        for n in sg.get("nodes", []):
            yield n


def scan(path):
    wf = json.loads(Path(path).read_text())
    packs, models = {}, {}
    for n in walk_nodes(wf):
        props = n.get("properties", {}) or {}
        cnr, aux, ver = props.get("cnr_id"), props.get("aux_id"), props.get("ver")
        if cnr and cnr != "comfy-core" or aux:
            key = cnr or aux
            e = packs.setdefault(key, {"cnr_id": cnr, "aux_id": aux, "vers": set(), "types": set()})
            if ver:
                e["vers"].add(ver)
            e["types"].add(n.get("type"))
        for m in props.get("models", []) or []:
            models.setdefault(m.get("name"), {}).update({"url": m.get("url"), "directory": m.get("directory")})
        for v in n.get("widgets_values", []) or []:
            if isinstance(v, str) and v.lower().endswith(MODEL_EXT):
                models.setdefault(v.replace("\\", "/").split("/")[-1], {}).setdefault("node", n.get("type"))
    return packs, models


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workflows", nargs="+")
    ap.add_argument("--manifest")
    a = ap.parse_args()
    packs, models = {}, {}
    for w in a.workflows:
        p, m = scan(w)
        for k, v in p.items():
            e = packs.setdefault(k, {"cnr_id": v["cnr_id"], "aux_id": v["aux_id"], "vers": set(), "types": set()})
            e["vers"] |= v["vers"]
            e["types"] |= v["types"]
        for k, v in m.items():
            models.setdefault(k, {}).update(v)

    print("# Custom node packs (pin `commit` when ver is a git hash)")
    for k, v in sorted(packs.items()):
        vers = sorted(v["vers"])
        pin = [x for x in vers if HEX.match(x)]
        print(f"- {k}" + (f"  aux_id={v['aux_id']}" if v["aux_id"] else "") +
              (f"  commit={pin[0]}" if pin else f"  version={','.join(vers) or '?'}") +
              (f"  (mixed versions: {vers})" if len(vers) > 1 else ""))
    print("\n# Model files referenced")
    for k, v in sorted(models.items()):
        print(f"- {k}  folder={v.get('directory') or '?'}  url={v.get('url') or 'TBD'}")

    if a.manifest:
        man = json.loads(Path(a.manifest).read_text())
        have = {m["file"] for m in man.get("models", [])} | {p["file"] for p in man.get("prefetch", [])}
        want = set(models)
        print("\n# Diff vs manifest")
        for f in sorted(want - have):
            print(f"  + workflow uses, manifest lacks: {f}")
        for f in sorted(have - want):
            print(f"  - manifest has, workflow never references: {f}")
        ids = {n["id"].lower() for n in man.get("nodes", [])} | {n.get("dir", "").lower() for n in man.get("nodes", [])}
        for k in sorted(packs):
            if k.lower() not in ids and k.split("/")[-1].lower() not in ids:
                print(f"  + node pack in workflow, not in manifest: {k}")


if __name__ == "__main__":
    sys.exit(main())
