"""SYNARA compatibility nodes. H3 sampler: T8 contributors, GPL-3.0-or-later."""
from .h3_sampler.sampling import setup_dual_clock_sampling, SAMPLER_OPTIONS, SCHEDULER_OPTIONS

class AnyType(str):
    def __ne__(self, other):
        return False
ANY = AnyType("*")

class LazySwitch:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"switch": ("BOOLEAN",), "on_false": (ANY, {"lazy": True}), "on_true": (ANY, {"lazy": True})}}
    RETURN_TYPES = (ANY,)
    FUNCTION = "select"
    CATEGORY = "SYNARA/Logic"
    def check_lazy_status(self, switch, on_false=None, on_true=None):
        branch = "on_true" if switch else "on_false"
        if (on_true if switch else on_false) is None:
            return [branch]
    def select(self, switch, on_false=None, on_true=None):
        return (on_true if switch else on_false,)

class Seed:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"seed": ("INT", {"default": 0, "min": 0, "max": 0xffffffffffffffff})}}
    RETURN_TYPES = ("SEED", "NUMBER", "FLOAT", "INT")
    RETURN_NAMES = ("seed", "number", "float", "int")
    FUNCTION = "value"
    CATEGORY = "SYNARA/Utility"
    def value(self, seed):
        return ({"seed": seed}, seed, float(seed), int(seed))

class Integer:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"int": ("INT", {"default": 0, "min": 0, "max": 0xffffffffffffffff})}}
    RETURN_TYPES = ("INT", "FLOAT", "STRING")
    RETURN_NAMES = ("int", "float", "text")
    FUNCTION = "convert"
    CATEGORY = "SYNARA/Utility"
    def convert(self, int):
        return (int, float(int), str(int))

class DualClockSampler:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"model": ("MODEL",), "av_latent": ("LATENT",),
            "steps": ("INT", {"default": 4, "min": 1, "max": 1000}),
            "shift_video": ("FLOAT", {"default": 12.0, "min": 0.01, "max": 100.0, "step": 0.01}),
            "shift_audio": ("FLOAT", {"default": 3.0, "min": 0.01, "max": 100.0, "step": 0.01})},
            "optional": {"sampler_name": (SAMPLER_OPTIONS, {"default": "dual_clock_euler"}),
                         "scheduler": (SCHEDULER_OPTIONS, {"default": "native_flow"})}}
    RETURN_TYPES = ("MODEL", "SAMPLER", "SIGMAS")
    RETURN_NAMES = ("model", "sampler", "sigmas")
    FUNCTION = "setup"
    CATEGORY = "SYNARA/Video"
    def setup(self, model, av_latent, steps, shift_video, shift_audio, sampler_name="dual_clock_euler", scheduler="native_flow"):
        return setup_dual_clock_sampling(model, av_latent, steps, shift_video, shift_audio, sampler_name, scheduler)
