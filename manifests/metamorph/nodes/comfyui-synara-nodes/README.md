# ComfyUI Synara Nodes

Custom nodes and UI theme used by the Synara workflows, including [Lumen](../lumen-krea2-workflow).

## Install

```
cd ComfyUI/custom_nodes
git clone <this repo>
pip install -r comfyui-synara-nodes/requirements.txt
```

Restart ComfyUI.

## Nodes

| Node | Purpose |
|---|---|
| SYNARA · Optional LoRA Loader | Applies a LoRA, or passes model and CLIP through when set to `(None)` |
| SYNARA · Camera Finish | Sensor noise, red/blue fringing, horizontal motion blur, JPEG compression |
| SYNARA · Sensor Grain | Seeded luminance and chroma grain from ISO presets |
| SYNARA · Phone Prompt | Adds candid phone-photo wording (shot, light, handheld imperfection) to a prompt |
| SYNARA · Phone Processing | Smart-HDR tone, mild oversharpening, saturation and vignette presets |
| SYNARA · Save Without Metadata | Saves PNG or JPEG without the workflow, prompt or EXIF |
| SYNARA · Dataset Input | Queue of reference images and videos with a built-in uploader |
| SYNARA · Lazy Switch | Boolean switch that only evaluates the chosen branch |
| SYNARA · Seed / Integer | Seed and integer converters |
| SYNARA · H3 Dual-Clock Sampler | Sampler setup for MiniMax H3 audio/video latents |

The pack also registers a `beta57` scheduler (beta scheduler, alpha 0.5, beta 0.7) so KSampler settings that use it work with only this pack installed. The Graphite canvas theme used by Synara workflows is a separate, optional extension: [synara-graphite](../synara-graphite).

## License

This project is licensed under **GPL-3.0-or-later** (see [LICENSE](LICENSE)), because it includes GPL-covered code. Third-party attributions are in [SOURCES.txt](SOURCES.txt):

- H3 sampler: GPL-3.0-or-later, from T8mars/comfyui-minimax-h3-audio-T8 ([h3_sampler/LICENSE-T8.txt](h3_sampler/LICENSE-T8.txt)).
- Integer node: follows TinyTerra/ComfyUI_tinyterraNodes, GPL-3.0 ([LICENSE-TINYTERRA.txt](LICENSE-TINYTERRA.txt)).
- Seed node: follows WAS Node Suite, MIT ([LICENSE-WAS.txt](LICENSE-WAS.txt)).
- Lazy Switch: compatible with the ComfyUI lazy-evaluation behaviour from BadCafeCode/execution-inversion-demo-comfyui, which has no stated license; none of its source is included.
