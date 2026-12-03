"""Camera processing and image output for the SYNARA workflows."""

from io import BytesIO
from pathlib import Path
from random import getrandbits

import folder_paths
from comfy import model_management
from kornia.filters import gaussian_blur2d
import numpy as np
from PIL import Image
from scipy.ndimage import shift, uniform_filter1d
import torch
from torch.nn import functional as F


def _rgb_bytes(frame):
    return frame[..., :3].detach().float().cpu().clamp(0, 1).mul(255).byte().numpy()


def _box_blend(pixels, width):
    lower = max(1, 2 * int((width - 1) // 2) + 1)
    mix = (width - lower) / 2
    narrow = uniform_filter1d(pixels, size=lower, axis=1, mode="mirror")
    if mix == 0:
        return narrow
    wide = uniform_filter1d(pixels, size=lower + 2, axis=1, mode="mirror")
    return (1 - mix) * narrow + mix * wide


def _camera_frame(frame, separation, noise, blur, quality):
    pixels = _rgb_bytes(frame).astype(np.float32)
    if noise > 0:
        rng = np.random.default_rng(getrandbits(31))
        strength = (noise / 5) ** 2
        shot = rng.poisson(pixels * (80 / 255)) * (255 / 80) - pixels
        pixels = np.clip(pixels + strength * shot, 0, 255)
        read = rng.normal(0, 4 * strength, size=pixels.shape)
        pixels = np.clip(pixels + read, 0, 255)
    if separation > 0:
        pixels = pixels.astype(np.uint8).astype(np.float32)
        offset = separation / 2
        for channel, delta in ((0, -offset), (2, offset)):
            pixels[..., channel] = shift(pixels[..., channel], (delta, delta), order=1, mode="mirror")
    if blur > 1:
        pixels = _box_blend(pixels.astype(np.uint8).astype(np.float32), blur)

    buffer = BytesIO()
    Image.fromarray(pixels.clip(0, 255).astype(np.uint8)).save(buffer, "JPEG", quality=quality)
    buffer.seek(0)
    with Image.open(buffer) as compressed:
        return torch.from_numpy(np.array(compressed, dtype=np.float32) / 255)


class CameraFinish:
    CATEGORY = "SYNARA/Image"
    DESCRIPTION = "Simulates sensor noise, color fringing, motion blur and JPEG compression."
    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    FUNCTION = "execute"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "image": ("IMAGE",),
            "enabled": ("BOOLEAN", {"default": True, "label_on": "Enabled", "label_off": "Bypassed"}),
            "demosaic_pixel_blur": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 5.0, "step": 0.05,
                                               "tooltip": "Diagonal red and blue channel offset. 0 turns it off."}),
            "noise_strength": ("FLOAT", {"default": 3.0, "min": 0.0, "max": 5.0, "step": 0.1}),
            "kernel_motion_blur": ("FLOAT", {"default": 1.0, "min": 1.0, "max": 51.0, "step": 0.1,
                                             "tooltip": "Horizontal blur width in pixels. 1 turns it off."}),
            "jpeg_compression": ("INT", {"default": 98, "min": 85, "max": 100}),
        }}

    def execute(self, image, enabled, demosaic_pixel_blur, noise_strength, kernel_motion_blur, jpeg_compression):
        if not enabled or len(image) == 0:
            return (image,)
        frames = [
            _camera_frame(frame, demosaic_pixel_blur, noise_strength, kernel_motion_blur, jpeg_compression)
            for frame in image
        ]
        return (torch.stack(frames).to(image.device),)


# Luminance and chroma amplitudes, Gaussian radii (sigma), and shadow threshold.
ISO_PRESETS = {
    "ISO 0 (Off)": (0.0, 0.0, 0.0, 0.0, 0.0),
    "ISO 50": (0.004, 0.002, 0.35, 1.2, 0.98),
    "ISO 100 (Clean)": (0.008, 0.005, 0.40, 1.5, 0.95),
    "ISO 200": (0.012, 0.008, 0.45, 1.8, 0.90),
    "ISO 400": (0.018, 0.012, 0.50, 2.0, 0.85),
    "ISO 800": (0.025, 0.016, 0.55, 2.5, 0.78),
    "ISO 1600": (0.035, 0.025, 0.65, 3.0, 0.70),
    "Night Mode": (0.025, 0.035, 1.20, 4.0, 0.50),
}


def _grain(generator, channels, height, width, size, sigma):
    shape = (max(1, round(height / size)), max(1, round(width / size)))
    noise = torch.randn((1, channels, *shape), generator=generator, device=generator.device)
    if shape != (height, width):
        mode = "nearest" if size > 1 else "area"
        noise = F.interpolate(noise, size=(height, width), mode=mode)

    radius = int(np.ceil(3 * sigma))
    border = "reflect" if min(height, width) > radius else "replicate"
    kernel = 2 * radius + 1
    return gaussian_blur2d(noise, (kernel, kernel), (sigma, sigma), border_type=border)


class SensorGrain:
    CATEGORY = "SYNARA/Image"
    DESCRIPTION = "Adds seeded luminance grain and softer color noise according to an ISO preset."
    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    FUNCTION = "apply_grain"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "image": ("IMAGE",),
            "seed": ("INT", {"default": 0, "min": 0, "max": 2**64 - 1, "control_after_generate": "randomize"}),
            "iso_preset": (list(ISO_PRESETS), {"default": "ISO 400"}),
            "grain_size": ("FLOAT", {"default": 1.0, "min": 0.1, "max": 8.0, "step": 0.1,
                                     "tooltip": "Sets the size of the grain. The ISO preset controls intensity."}),
        }}

    def apply_grain(self, image, seed, iso_preset, grain_size):
        if iso_preset == "ISO 0 (Off)" or len(image) == 0:
            return (image,)
        luma, chroma, luma_sigma, chroma_sigma, shadow = ISO_PRESETS[iso_preset]
        device = model_management.get_torch_device()
        generator = torch.Generator(device=device).manual_seed(seed)
        height, width = image.shape[1:3]
        rgb = image[..., :3].movedim(-1, 1).to(device=device, dtype=torch.float32)
        luma_weights = rgb.new_tensor([0.299, 0.587, 0.114]).view(1, 3, 1, 1)
        finished = []
        for frame in rgb.split(1):
            brightness = (frame * luma_weights).sum(dim=1, keepdim=True)
            mask = ((1 - brightness) / (1 - shadow)).clamp(0, 1)
            light_noise = _grain(generator, 1, height, width, grain_size, luma_sigma)
            color_noise = _grain(generator, 3, height, width, grain_size, chroma_sigma)
            finished.append((frame + mask * (luma * light_noise + chroma * color_noise)).clamp(0, 1))
        result = torch.cat(finished).movedim(1, -1).to(device=image.device, dtype=image.dtype)
        if image.shape[-1] > 3:
            result = torch.cat((result, image[..., 3:]), dim=-1)
        return (result,)


class SaveWithoutMetadata:
    CATEGORY = "SYNARA/Image"
    DESCRIPTION = "Saves PNG or JPEG files without embedding the workflow, prompt or EXIF."
    RETURN_TYPES = ()
    FUNCTION = "save_images"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "images": ("IMAGE",),
            "filename_prefix": ("STRING", {"default": "SYNARA"}),
            "format": (["PNG", "JPEG"], {"default": "PNG"}),
            "quality": ("INT", {"default": 95, "min": 1, "max": 100}),
        }}

    def save_images(self, images, filename_prefix, format, quality):
        height, width = images.shape[1:3]
        folder, name, index, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix, folder_paths.get_output_directory(), width, height
        )
        if format == "JPEG":
            suffix, options = "jpg", {"quality": quality, "optimize": True}
        else:
            suffix, options = "png", {"compress_level": 4}

        saved = []
        for frame in images:
            picture = Image.fromarray(_rgb_bytes(frame))
            with BytesIO() as buffer:
                picture.save(buffer, format, **options)
                data = buffer.getvalue()
            while True:
                filename = f"{name}_{index:05}_.{suffix}"
                index += 1
                path = Path(folder, filename)
                try:
                    output = path.open("xb")
                except FileExistsError:
                    continue
                try:
                    with output:
                        output.write(data)
                except OSError:
                    path.unlink(missing_ok=True)
                    raise
                break
            saved.append({"filename": filename, "subfolder": subfolder, "type": "output"})
        return {"ui": {"images": saved}}
