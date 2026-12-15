"""SYNARA nodes and frontend."""

from functools import partial

from comfy import samplers

from .compatibility import LazySwitch, Seed, Integer, DualClockSampler
from .dataset import DatasetInput
from .finish import CameraFinish, SaveWithoutMetadata, SensorGrain
from .lora import OptionalLoRALoader
from .phone import PhonePrompt, PhoneProcessing

NODE_CLASS_MAPPINGS = {
    "SYNARA_LazySwitch": LazySwitch,
    "SYNARA_Seed": Seed,
    "SYNARA_Integer": Integer,
    "SYNARA_DualClockSampler": DualClockSampler,
    "SYNARA_CameraFinish": CameraFinish,
    "SYNARA_SensorGrain": SensorGrain,
    "SYNARA_SaveWithoutMetadata": SaveWithoutMetadata,
    "SYNARA_DatasetInput": DatasetInput,
    "SYNARA_OptionalLoRALoader": OptionalLoRALoader,
    "SYNARA_PhonePrompt": PhonePrompt,
    "SYNARA_PhoneProcessing": PhoneProcessing,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "SYNARA_LazySwitch": "SYNARA · Lazy Switch",
    "SYNARA_Seed": "SYNARA · Seed",
    "SYNARA_Integer": "SYNARA · Integer",
    "SYNARA_DualClockSampler": "SYNARA · H3 Dual-Clock Sampler",
    "SYNARA_CameraFinish": "SYNARA · Camera Finish",
    "SYNARA_SensorGrain": "SYNARA · Sensor Grain",
    "SYNARA_SaveWithoutMetadata": "SYNARA · Save Without Metadata",
    "SYNARA_DatasetInput": "SYNARA · Dataset Input",
    "SYNARA_OptionalLoRALoader": "SYNARA · Optional LoRA Loader",
    "SYNARA_PhonePrompt": "SYNARA · Phone Prompt",
    "SYNARA_PhoneProcessing": "SYNARA · Phone Processing",
}
WEB_DIRECTORY = "./web"

# Keep existing KSampler settings usable with just this extension installed.
if "beta57" not in samplers.SCHEDULER_HANDLERS:
    samplers.SCHEDULER_HANDLERS["beta57"] = samplers.SchedulerHandler(
        partial(samplers.beta_scheduler, alpha=0.5, beta=0.7)
    )
if "beta57" not in samplers.SCHEDULER_NAMES:
    samplers.SCHEDULER_NAMES.append("beta57")
