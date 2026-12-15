# Synara Haloform

A ComfyUI frontend extension that restyles workflows that opt in, using the Haloform (green) design system: square corners, 1px borders, no shadows, Bebas Neue / Montserrat / Inter, and Fanvue green only for focus and highlights. It changes how a workflow looks and has no effect on generation. Workflows open and run normally without it.

## Install

```
cd ComfyUI/custom_nodes
git clone <this repo>
```

Restart ComfyUI and reload the browser tab. Nothing to pip install, no nodes are added. The fonts load from Google Fonts in the browser; offline, it falls back to system fonts.

## What it does

- **Canvas.** Near-black green background, square dot grid, muted silver-green wires with the image path in green.
- **Nodes.** Square cards with 1px borders, uppercase Montserrat titles, flat input fields with a green focus ring.
- **Hero nodes.** A green border for the main node of a workflow.
- **Guide note.** Chrome-gradient Bebas Neue heading.
- **Hint badges.** A small `?` badge, a tooltip, and a "Synara · Node Tip" item in the right-click menu.

## How a workflow opts in

Nodes with `synara_haloform: true` in their `properties` are styled. `synara_haloform_hero: true` adds the green border, `synara_haloform_guide: true` styles a Markdown note, and `synara_hint` sets the tooltip text. Node colors, square shape and groups are stored in the workflow itself, so they also show in the classic canvas.

## Status

Written from the Haloform tokens (`tokens.css`). It has not been loaded into a live ComfyUI, and ComfyUI changes its node markup between versions, so a selector may need adjusting for your version.

## License

MIT
