"""Phone-photo look: prompt wording and in-camera image processing."""

import numpy as np
from scipy.ndimage import gaussian_filter, zoom
import torch

ENDING = "Candid unedited iPhone photo, in focus, natural skin texture, light sensor noise."

SHOTS = {
    "As written": "",
    "Selfie · front camera": "Shot as a front-camera selfie with the arm extended, slight wide-angle distortion.",
    "Mirror selfie": "Shot as a mirror selfie, holding the phone in front of her, the phone visible in the reflection.",
    "Friend took it": "Shot by a friend on a phone, caught mid-moment, slightly off-center.",
    "Full-body photo": "Full-body photo shot on a phone from a few meters away.",
    "POV · her view": "Shot on a phone from her point of view.",
}

LIGHTS = {
    "As written": "",
    "Phone flash at night": "Phone flash at night.",
    "Flat fluorescent light": "Flat fluorescent light.",
    "Cold blue daylight": "Cold blue daylight.",
    "Warm evening light": "Warm evening light.",
    "Flat overcast light": "Flat overcast light.",
    "Window light": "Soft window light.",
}

IMPERFECTION = {
    "Light": "Slightly imperfect handheld framing.",
    "Medium": "Slightly imperfect handheld framing, a small tilt, subject a little off-center.",
    "High": "Casual spontaneous snapshot, imperfect handheld framing, a slight tilt, a partly cropped edge, mild motion softness.",
}


class PhonePrompt:
    CATEGORY = "SYNARA/Prompt"
    DESCRIPTION = "Adds candid phone-photo wording (shot, light, handheld imperfection) to your prompt."
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "build"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "prompt": ("STRING", {"forceInput": True}),
            "enabled": ("BOOLEAN", {"default": True, "label_on": "Phone look", "label_off": "Prompt as written"}),
            "shot": (list(SHOTS), {"default": "As written"}),
            "light": (list(LIGHTS), {"default": "As written"}),
            "imperfection": (list(IMPERFECTION), {"default": "Medium"}),
        }}

    def build(self, prompt, enabled, shot, light, imperfection):
        text = prompt.strip()
        if not enabled:
            return (text,)
        parts = [text, SHOTS[shot], LIGHTS[light], IMPERFECTION[imperfection]]
        if "candid unedited iphone photo" not in text.lower():
            parts.append(ENDING)
        return (" ".join(p for p in parts if p),)


# local contrast, shadow lift, S-curve, saturation, sharpen, vignette, warmth
PRESETS = {
    "Off": None,
    "iPhone · Natural": (0.35, 0.10, 0.05, 1.04, 0.35, 0.05, 0.00),
    "iPhone · Smart HDR": (0.60, 0.20, 0.10, 1.10, 0.50, 0.06, 0.01),
    "Indoor · Warm": (0.30, 0.15, 0.05, 1.05, 0.35, 0.07, 0.04),
    "Flash · Night": (0.20, 0.00, 0.18, 1.06, 0.45, 0.14, -0.01),
    "Cool Overcast": (0.30, 0.12, 0.04, 0.97, 0.35, 0.05, -0.03),
}


def _luma(rgb):
    return rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)


def _blur_luma(y, sigma):
    """Wide blur computed at 1/8 size to stay fast on large frames."""
    h, w = y.shape
    f = 8
    hh, ww = h // f * f, w // f * f
    small = y[:hh, :ww].reshape(hh // f, f, ww // f, f).mean(axis=(1, 3))
    small = gaussian_filter(small, sigma / f, mode="nearest")
    big = zoom(small, (h / small.shape[0], w / small.shape[1]), order=1)
    return big[:h, :w]


def phone_process(rgb, params, strength=1.0):
    """rgb: float32 HxWx3 in 0..1. Returns the processed frame."""
    lc, lift, curve, sat, sharpen, vignette, warmth = params
    h, w = rgb.shape[:2]
    longest = max(h, w)
    y = _luma(rgb)

    detail = y - _blur_luma(y, 0.02 * longest)
    y2 = y + lc * detail
    y2 = y2 + lift * 2 * y2 * (1 - y2) ** 2
    smooth = y2 * y2 * (3 - 2 * y2)
    y2 = np.clip(y2 + curve * (smooth - y2), 0, 1)
    out = np.clip(rgb * (y2 / np.maximum(y, 1e-4))[..., None], 0, 1)

    luma = _luma(out)[..., None]
    out = luma + (out - luma) * sat
    out[..., 0] *= 1 + warmth
    out[..., 2] *= 1 - warmth

    if sharpen > 0:
        sigma = max(0.8, 0.0009 * longest)
        out = out + sharpen * (out - gaussian_filter(out, (sigma, sigma, 0), mode="nearest"))

    if vignette > 0:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / np.sqrt(2)
        out = out * (1 - vignette * r ** 2)[..., None]

    out = np.clip(out, 0, 1)
    return rgb + strength * (out - rgb)


class PhoneProcessing:
    CATEGORY = "SYNARA/Image"
    DESCRIPTION = "Phone-camera processing: smart-HDR tone, mild oversharpening, saturation and lens vignette."
    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    FUNCTION = "execute"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "image": ("IMAGE",),
            "preset": (list(PRESETS), {"default": "iPhone · Natural"}),
            "strength": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.5, "step": 0.05,
                                   "tooltip": "0 leaves the image untouched. Above 1 exaggerates the preset."}),
        }}

    def execute(self, image, preset, strength):
        params = PRESETS[preset]
        if params is None or strength == 0 or len(image) == 0:
            return (image,)
        frames = []
        for frame in image:
            rgb = frame[..., :3].detach().float().cpu().numpy()
            done = phone_process(rgb, params, strength).astype(np.float32)
            if frame.shape[-1] > 3:
                done = np.concatenate([done, frame[..., 3:].cpu().numpy()], axis=-1)
            frames.append(torch.from_numpy(done))
        return (torch.stack(frames).to(device=image.device, dtype=image.dtype),)
