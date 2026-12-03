"""Dataset queues backed by files in the ComfyUI input directory."""

from itertools import islice
import json
from pathlib import Path

import av
from comfy_extras.nodes_audio import load as load_audio
import folder_paths
import numpy as np
from PIL import Image, ImageOps
from server import PromptServer
import torch
from torch.nn import functional as F


UPLOAD_FOLDER = "SYNARA_Dataset"
LEGACY_FOLDER = "Aiorbust_ImagePool"
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".mpg", ".mpeg", ".wmv", ".flv"}


def _entries(value):
    try:
        data = json.loads(value)
        images, order = data["images"], data["order"]
        by_id = {item["id"]: item for item in images if isinstance(item.get("filename"), str)}
        return [by_id[item_id] for item_id in order if item_id in by_id]
    except (TypeError, ValueError, KeyError, AttributeError):
        return []


def _source(entry):
    filename = entry["filename"]
    subfolder = entry.get("subfolder", LEGACY_FOLDER)
    if "/" in filename or "\\" in filename or subfolder not in {UPLOAD_FOLDER, LEGACY_FOLDER}:
        raise ValueError("Dataset Input accepts files uploaded to its input folder.")
    root = Path(folder_paths.get_input_directory()).resolve()
    file = (root / subfolder / filename).resolve()
    if not file.is_relative_to(root) or not file.is_file():
        name = entry.get("original_name", filename)
        raise FileNotFoundError(f"Dataset Input cannot find '{name}'. Upload the reference in Dataset Input.")
    return file


def _resize(frames, method, width, height):
    if method == "none" or not (width or height):
        return frames
    source_height, source_width = frames.shape[1:3]
    width = width or max(1, round(height * source_width / source_height))
    height = height or max(1, round(width * source_height / source_width))
    size = (height, width)
    if method in {"pad", "crop", "maintain aspect ratio"}:
        ratios = (width / source_width, height / source_height)
        ratio = max(ratios) if method == "crop" else min(ratios)
        size = (max(1, round(source_height * ratio)), max(1, round(source_width * ratio)))
    resized = F.interpolate(frames.movedim(-1, 1), size=size, mode="bilinear", align_corners=False)
    top, left = abs(height - size[0]) // 2, abs(width - size[1]) // 2
    if method == "crop":
        resized = resized[:, :, top:top + height, left:left + width]
    elif method == "pad":
        resized = F.pad(resized, (left, width - size[1] - left, top, height - size[0] - top))
    return resized.movedim(1, -1)


def _read_video(path, max_side, trim_mode, trim_start, trim_end, resize_method, width, height, force_fps):
    with av.open(str(path)) as container:
        stream = next(iter(container.streams.video), None)
        if stream is None:
            raise ValueError(f"Dataset Input found no video stream in {path.name}.")
        fps = float(stream.average_rate or stream.guessed_rate or 24)
        multiplier = fps if trim_mode == "seconds" else 1
        start = round(trim_start * multiplier)
        end = round(trim_end * multiplier) if trim_end else None
        if end is not None:
            end = max(start + 1, end)
        cap = max(max_side, width, height) if max_side and resize_method != "none" else max_side
        decoded = []
        for frame in islice(container.decode(stream), start, end):
            scale = min(1, cap / max(frame.width, frame.height)) if cap else 1
            rgb = frame.to_ndarray(
                format="rgb24", width=max(1, round(frame.width * scale)),
                height=max(1, round(frame.height * scale))
            )
            decoded.append(torch.from_numpy(rgb))
        has_audio = bool(container.streams.audio)
    if not decoded:
        raise ValueError(f"Dataset Input found no frames in the selected range of {path.name}.")
    frames = torch.stack(decoded).float().div_(255)
    frames = _resize(frames, resize_method, width, height)
    duration = len(frames) / fps
    audio = None
    if has_audio:
        waveform, sample_rate = load_audio(str(path))
        first_sample = round(start * sample_rate / fps)
        last_sample = first_sample + round(duration * sample_rate)
        audio = {"waveform": waveform[:, first_sample:last_sample].unsqueeze(0), "sample_rate": sample_rate}
    if force_fps and abs(force_fps - fps) > 1e-6:
        count = max(1, round(duration * force_fps))
        indices = torch.linspace(0, len(frames) - 1, count).round().long()
        frames, fps = frames[indices], float(force_fps)
    return frames, fps, len(frames) / fps, len(frames), audio


class DatasetInput:
    CATEGORY = "SYNARA/Media"
    DESCRIPTION = "Loads the next image or video from the saved reference queue."
    RETURN_TYPES = ("IMAGE", "IMAGE", "FLOAT", "FLOAT", "INT", "AUDIO", "STRING")
    RETURN_NAMES = ("image", "video", "video_fps", "duration", "frame_count", "audio", "path")
    FUNCTION = "load_next"
    _positions = {}

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "batch_data": ("STRING", {"default": "{}"}),
            "video_max_side": ("INT", {"default": 1024, "min": 0, "max": 4096, "step": 64}),
            "trim_mode": (["seconds", "frames"], {"default": "seconds"}),
            "trim_start": ("FLOAT", {"default": 0.0, "min": 0, "max": 100000, "step": 0.01}),
            "trim_end": ("FLOAT", {"default": 0.0, "min": 0, "max": 100000, "step": 0.01}),
            "resize_method": (["none", "maintain aspect ratio", "stretch to fit", "pad", "crop"],),
            "custom_width": ("INT", {"default": 0, "min": 0, "max": 8192, "step": 8}),
            "custom_height": ("INT", {"default": 0, "min": 0, "max": 8192, "step": 8}),
            "force_fps": ("FLOAT", {"default": 0.0, "min": 0, "max": 240, "step": 0.01}),
            "consume_on_load": ("BOOLEAN", {"default": False}),
            "queue_batch_size": ("INT", {"default": 50, "min": 1, "max": 50}),
        }, "hidden": {"unique_id": "UNIQUE_ID"}}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def load_next(self, batch_data="{}", video_max_side=1024, trim_mode="seconds",
                  trim_start=0, trim_end=0, resize_method="none", custom_width=0,
                  custom_height=0, force_fps=0, consume_on_load=False, queue_batch_size=50,
                  unique_id=None):
        queue = _entries(batch_data)
        if not queue:
            raise ValueError("Dataset Input has an empty reference queue. Add images or videos first.")

        server = PromptServer.instance
        client = getattr(server, "client_id", None)
        key = (client, unique_id)
        signature = tuple((item["id"], item["filename"], item.get("subfolder")) for item in queue)
        previous, index = self._positions.get(key, (None, 0))
        if previous != signature:
            index = 0
        item = queue[index]
        path = _source(item)
        empty = torch.zeros((1, 64, 64, 3))
        if path.suffix.lower() in VIDEO_SUFFIXES:
            frames, fps, duration, count, audio = _read_video(
                path, video_max_side, trim_mode, trim_start, trim_end, resize_method,
                custom_width, custom_height, force_fps,
            )
            result = (empty, frames, fps, duration, count, audio, str(path))
        else:
            with Image.open(path) as image:
                pixels = np.array(ImageOps.exif_transpose(image).convert("RGB"), dtype=np.float32)
            result = (torch.from_numpy(pixels / 255).unsqueeze(0), empty, 0.0, 0.0, 0, None, str(path))

        self._positions[key] = (signature, (index + 1) % len(queue))
        if client:
            server.send_sync("synara.dataset.loaded", {
                "node": str(unique_id), "id": item["id"], "consume": consume_on_load,
            }, client)
        return result
