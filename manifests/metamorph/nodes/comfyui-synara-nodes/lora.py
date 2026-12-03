from nodes import LoraLoader


class OptionalLoRALoader(LoraLoader):
    NONE = "(None)"
    CATEGORY = "SYNARA/Models"
    DESCRIPTION = "Applies a selected LoRA, or passes the model and CLIP through when set to (None)."

    @classmethod
    def INPUT_TYPES(cls):
        inputs = super().INPUT_TYPES()
        filenames, options = inputs["required"]["lora_name"]
        inputs["required"]["lora_name"] = ([cls.NONE, *filenames], options)
        return inputs

    def load_lora(self, model, clip, lora_name, strength_model, strength_clip):
        if lora_name == self.NONE:
            return model, clip
        return super().load_lora(model, clip, lora_name, strength_model, strength_clip)
